from requests import sessionfrom gin import sync_repository

# gin_orm

Мини-CRUD-библиотека репозиториев для SQLAlchemy. Добавляет готовые методы `create / all / get / filter / update / delete` в твой класс-репозиторий одним декоратором — как для синхронного `Session`, так и для `AsyncSession`.

## Содержание

- [Установка](#установка)
- [Быстрый старт (async)](#быстрый-старт-async)
- [Быстрый старт (sync)](#быстрый-старт-sync)
- [API — методы репозитория](#api--методы-репозитория)
  - [create](#create)
  - [all](#all)
  - [get](#get)
  - [filter](#filter)
  - [update](#update)
  - [delete](#delete)
- [Исключения](#исключения)
- [Утилиты подключения](#утилиты-подключения)
- [Требования](#требования)
- [Лицензия](#лицензия)

## Установка

### Из GitHub (рекомендуется)

```bash
pip install git+https://github.com/noyemkaren-ship-it/gin_orm.git
```

С фиксацией на тег (стабильная версия):

```bash
pip install git+https://github.com/noyemkaren-ship-it/gin_orm.git@v0.1.0
```

### Из wheel-файла

Скачай `gin_orm-0.1.0-py3-none-any.whl` из [Releases](https://github.com/noyemkaren-ship-it/gin_orm/releases) и установи:

```bash
pip install gin_orm-0.1.0-py3-none-any.whl
```

> ⚠️ Имя пакета — `gin_orm`, а импорт — `from gin import ...`. Это нормально, как у `python-telegram-bot` → `import telegram`.

## Быстрый старт (async)

```python
import asyncio
from datetime import datetime

from sqlalchemy import String, DateTime, func
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from gin import async_repository, get_async_link

engine = create_async_engine(get_async_link("test.db"), echo=False)
SessionLocal = async_sessionmaker(engine, expire_on_commit=False)  # важно!


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100))
    email: Mapped[str] = mapped_column(String(255), unique=True)
    is_active: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


@async_repository
class UserRepository:
    def __init__(self, session: async_sessionmaker):
        # передаём ФАБРИКУ сессий, а не открытую сессию
        self.session = session


async def main():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    repo = UserRepository(SessionLocal)

    alice = await repo.create(User(name="Alice", email="alice@example.com"))
    print(f"created: id={alice.id}, name={alice.name}")

    print("all:", [u.name for u in await repo.all(User)])
    print("get:", (await repo.get(User, id=alice.id)).name)
    print("filter:", [u.name for u in await repo.filter(User, is_active=True)])

    updated = await repo.update(alice, name="Alice Cooper")
    print("updated:", updated.name)

    await repo.delete(updated)
    print("after delete:", await repo.all(User))

    await engine.dispose()


if __name__ == "__main__":
    asyncio.run(main())
```

## Быстрый старт (sync)

```python
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from gin import sync_repository

engine = create_engine("sqlite:///./test.db")
SessionLocal = sessionmaker(engine, expire_on_commit=False)


@sync_repository
class UserRepository:
    def __init__(self, session: sessionmaker):
        self.session = session


repo = UserRepository(SessionLocal)
user = repo.create(User(name="Bob", email="bob@example.com"))
print(repo.all(User))
```

## API — методы репозитория

Все методы ниже автоматически добавляются декоратором `async_repository` / `sync_repository`. Синтаксис одинаковый, разница только в `await` для async-версии.

> Методы **не перетирают** уже существующие в классе — можно смело переопределять их в своём репозитории.

---

### create

Создаёт запись в БД: `INSERT` + `commit` + `refresh`.

**Сигнатура:**

```python
create(model)
```

**Параметры:**

| Параметр | Тип | Описание |
|---|---|---|
| `model` | экземпляр ORM-модели | Объект, который нужно сохранить |

**Возвращает:** тот же объект, но после `refresh` — с заполненными `id`, `created_at` и другими `server_default`-полями.

**Бросает:**

- `GinCannotCreate` — если БД отклонила вставку (unique, NULL, FK и т.п.).

**Пример:**

```python
user = await repo.create(User(name="Alice", email="alice@example.com"))
print(user.id)          # заполнен после refresh
print(user.created_at)  # server_default тоже подтянулся

# Ошибка unique email:
try:
    await repo.create(User(name="Alice2", email="alice@example.com"))
except GinCannotCreate as e:
    print(f"не создалось: {e}")
```

---

### all

Возвращает все записи модели.

**Сигнатура:**

```python
all(model, *, raise_if_empty=False)
```

**Параметры:**

| Параметр | Тип | По умолчанию | Описание |
|---|---|---|---|
| `model` | класс ORM-модели | — | Какую таблицу читать |
| `raise_if_empty` | `bool` | `False` | Если `True` и список пуст — бросить `GinListIsEmpty` |

**Возвращает:** `list[Model]` — список объектов (пустой, если записей нет и `raise_if_empty=False`).

**Бросает:**

- `GinListIsEmpty` — только если `raise_if_empty=True` и записей нет.
- `GinInternalServerError` — при ошибке БД.

**Пример:**

```python
users = await repo.all(User)
print([u.name for u in users])  # [] если пусто

# Хочу гарантированно непустой список:
try:
    users = await repo.all(User, raise_if_empty=True)
except GinListIsEmpty as e:
    print(f"таблица пуста: {e}")
```

---

### get

Ищет **одну** запись по фильтрам. Оборачивает `SELECT ... WHERE ... LIMIT 1`.

**Сигнатура:**

```python
get(model, *, raise_if_missing=True, **filters)
```

**Параметры:**

| Параметр | Тип | По умолчанию | Описание |
|---|---|---|---|
| `model` | класс ORM-модели | — | Какую таблицу читать |
| `raise_if_missing` | `bool` | `True` | Если `True` и запись не найдена — бросить `GinNotFound` |
| `**filters` | `kwargs` | — | Условия `column=value` (точное `==`) |

**Возвращает:** объект модели или `None` (если `raise_if_missing=False` и не найдено).

**Бросает:**

- `GinNotFound` — если `raise_if_missing=True` и запись не найдена.
- `GinInternalServerError` — при ошибке БД.

**Пример:**

```python
# Найдено:
user = await repo.get(User, id=1)
print(user.name)

# Не найдено → GinNotFound:
try:
    await repo.get(User, id=9999)
except GinNotFound as e:
    print(f"нет такого: {e}")  # User not found (id=9999)

# Не найдено, но без исключения:
user = await repo.get(User, raise_if_missing=False, id=9999)
print(user)  # None

# Несколько фильтров (AND):
user = await repo.get(User, name="Alice", is_active=True)
```

> ⚠️ `get` использует `filter_by`, то есть только `==`. Для `>`, `<`, `LIKE`, `IN` — пиши кастомный метод с `select(...).where(...)`.

---

### filter

Возвращает **список** записей по фильтрам. Оборачивает `SELECT ... WHERE ...`.

**Сигнатура:**

```python
filter(model, *, raise_if_empty=False, **filters)
```

**Параметры:**

| Параметр | Тип | По умолчанию | Описание |
|---|---|---|---|
| `model` | класс ORM-модели | — | Какую таблицу читать |
| `raise_if_empty` | `bool` | `False` | Если `True` и список пуст — бросить `GinListIsEmpty` |
| `**filters` | `kwargs` | — | Условия `column=value` (точное `==`) |

**Возвращает:** `list[Model]` — список подходящих объектов.

**Бросает:**

- `GinListIsEmpty` — только если `raise_if_empty=True` и ничего не найдено.
- `GinInternalServerError` — при ошибке БД.

**Пример:**

```python
# Все активные:
active = await repo.filter(User, is_active=True)
print([u.name for u in active])

# Несколько фильтров (AND):
found = await repo.filter(User, is_active=True, name="Alice")

# Пусто → без исключения:
empty = await repo.filter(User, is_active=False)
print(empty)  # []

# Пусто → с исключением:
try:
    await repo.filter(User, raise_if_empty=True, is_active=False)
except GinListIsEmpty as e:
    print(f"ничего не нашли: {e}")
```

---

### update

Обновляет поля объекта и сохраняет в БД: `setattr` + `add` + `commit` + `refresh`.

**Сигнатура:**

```python
update(model, **kwargs)
```

**Параметры:**

| Параметр | Тип | Описание |
|---|---|---|
| `model` | экземпляр ORM-модели | Объект, который нужно обновить |
| `**kwargs` | `kwargs` | Поля и новые значения: `column=new_value` |

**Возвращает:** тот же объект после `refresh` — с актуальными значениями из БД.

**Бросает:**

- `GinInternalServerError` — при ошибке БД (включая нарушение unique).

**Пример:**

```python
user = await repo.get(User, id=1)
updated = await repo.update(user, name="Alice Cooper", is_active=False)
print(updated.name)        # Alice Cooper
print(updated.is_active)   # False

# Обновить одно поле:
await repo.update(user, email="new@example.com")
```

> 💡 `update` не проверяет, существует ли объект в БД. Если передать detached-объект с несуществующим `id` — SQLAlchemy кинет ошибку, которую `gin` обернёт в `GinInternalServerError`.

---

### delete

Удаляет запись из БД: `DELETE` + `commit`.

**Сигнатура:**

```python
delete(model)
```

**Параметры:**

| Параметр | Тип | Описание |
|---|---|---|
| `model` | экземпляр ORM-модели | Объект, который нужно удалить |

**Возвращает:** `None`.

**Бросает:**

- `GinInternalServerError` — при ошибке БД (например, FK constraint).

**Пример:**

```python
user = await repo.get(User, id=1)
await repo.delete(user)

# Теперь его нет:
print(await repo.get(User, raise_if_missing=False, id=1))  # None
```

> ⚠️ После `delete` объект остаётся в памяти, но в БД его уже нет. Не пытайся делать `update` на нём — получишь ошибку.

---

## Исключения

Все исключения наследуются от `GinError` и импортируются из `gin`:

```python
from gin import (
    GinError,
    GinNotFound,
    GinCannotCreate,
    GinListIsEmpty,
    GinInternalServerError,
)
```

| Исключение | Когда бросается | Атрибуты |
|---|---|---|
| `GinError` | Базовое, само по себе не бросается | — |
| `GinNotFound` | `get(..., raise_if_missing=True)` не нашёл запись | `.model`, `.filters` |
| `GinCannotCreate` | `create` упал (unique, NULL, FK) | `.reason` |
| `GinListIsEmpty` | `all`/`filter` с `raise_if_empty=True`, но пусто | `.reason` |
| `GinInternalServerError` | любая другая ошибка БД / сессии / транзакции | `.reason` |

Пример обработки:

```python
from gin import GinError, GinNotFound, GinListIsEmpty

try:
    user = await repo.get(User, id=9999)
except GinNotFound as e:
    print(f"не найден: model={e.model}, filters={e.filters}")

try:
    users = await repo.filter(User, raise_if_empty=True, is_active=False)
except GinListIsEmpty as e:
    print(f"пусто: {e.reason}")

# Ловить всё сразу:
try:
    ...
except GinError as e:
    print(f"что-то пошло не так: {e}")
```

## Утилиты подключения

```python
from gin import get_async_link, get_session

# DSN для async SQLite:
get_async_link("test.db")
# → "sqlite+aiosqlite:///./test.db"

# FastAPI-совместимая зависимость (откатывает при ошибке):
async for session in get_session(SessionLocal):
    ...

# Или через Depends:
from fastapi import Depends

def get_db():
    return get_session(SessionLocal)

@app.get("/users")
async def list_users(session = Depends(get_db)):
    ...
```

## Кастомные методы в репозитории

Декоратор даёт базу, а доменную специфику добавляй в самом классе:

```python
@async_repository
class UserRepository:
    def __init__(self, session: async_sessionmaker):
        self.session = session

    async def get_by_email(self, email: str) -> User | None:
        return await self.get(User, raise_if_missing=False, email=email)

    async def activate(self, user: User) -> User:
        return await self.update(user, is_active=True)

    async def count_active(self) -> int:
        users = await self.filter(User, is_active=True)
        return len(users)
```

# Дополнительные возможности
## Валидация
для добавления валидируемых функции 
такие как:
`email_validate`, `password_validate`
,`have_profanity_checker`

Есть два вида 
async и sync 
Сихронный вариант для сихрнных репозитории
А ассихронный вариант для ассихронных репозитории
### Добавления в класс этих функции
Чтобы появлись методы выше в сихронном варианте
импортируете из gin sync_validate а для ассихронного async_validate

### Пример кода
```python
@sync_validate
@sync_repository
class UserSyncRepositry:
    def __init__(self):
        self.session = session
    
    def login(self, name: str, password: str):
        if not self.password_validate(password):
            return 'Password not good'
        elif not self.email_validate:
            return 'Email is not good'
        new_user = User(name=name, password=password)
        return self.create(new_user)
```
## Важные нюансы

1. **`expire_on_commit=False`** в `async_sessionmaker`/`sessionmaker` — обязателен. Иначе после выхода из `async with` объект «протухнет» и обращение к `user.id` упадёт с `DetachedInstanceError`.
2. **`self.session` — это фабрика** (`async_sessionmaker`), а не открытая сессия. Каждый метод сам делает `async with self.session() as session:`.
3. **`filter_by` — только `==`.** Для `>`, `<`, `LIKE`, `IN`, `OR` пиши кастомный метод с `select(...).where(...)`.
4. **Lazy-связи в async опасны.** После `await repo.all(User)` обращение к `user.posts` без `selectinload` даст `MissingGreenlet`. Загружай связи явно в кастомных методах.

## Требования

- Python ≥ 3.10
- SQLAlchemy ≥ 2.0 (`sqlalchemy[asyncio]`)
- aiosqlite ≥ 0.19 (для async SQLite; для Postgres используй `asyncpg`)

## Лицензия

MIT