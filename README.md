# gin_orm

Мини-CRUD-библиотека репозиториев для SQLAlchemy. Добавляет готовые методы `create / all / get / filter / update / delete` в твой класс-репозиторий через наследование от миксинов — как для синхронного `Session`, так и для `AsyncSession`.

Плюс опциональная валидация (`email`, `password`, проверка на мат) через миксины `SyncValidatorMixin` / `AsyncValidatorMixin`.

Плюс встроенные `AsyncLogger` и `TemplateEngine` / `AsyncTemplateEngine`.

## Содержание

- [Установка](#установка)
- [Логгер](#логгер)
- [Шаблоны](#шаблоны)
- [Быстрый старт (async)](#быстрый-старт-async)
- [Быстрый старт (sync)](#быстрый-старт-sync)
- [API — методы репозитория](#api--методы-репозитория)
  - [create](#create)
  - [all](#all)
  - [get](#get)
  - [filter](#filter)
  - [update](#update)
  - [delete](#delete)
- [Валидация](#валидация)
- [Исключения](#исключения)
- [Утилиты подключения](#утилиты-подключения)
- [Кастомные методы в репозитории](#кастомные-методы-в-репозитории)
- [Рецепты](#рецепты)
- [Важные нюансы](#важные-нюансы)
- [Требования](#требования)
- [Лицензия](#лицензия)

## Установка

### Из GitHub (рекомендуется)

pip install git+https://github.com/noyemkaren-ship-it/gin_orm.git

С фиксацией на тег (стабильная версия):
```bash
pip install git+https://github.com/noyemkaren-ship-it/gin_orm.git@v0.1.0
````
### Из wheel-файла

Скачай `gin_orm-0.1.0-py3-none-any.whl` из [Releases](https://github.com/noyemkaren-ship-it/gin_orm/releases) и установи:

pip install gin_orm-0.1.0-py3-none-any.whl

> ⚠️ Имя пакета — `gin_orm`, а импорт — `from gin import ...`. Это нормально, как у `python-telegram-bot` → `import telegram`.

## logger
пример кода с logger 
```python
from gin_orm import (
    logg, AsyncLogger
)

@logg('localhost', 8000)
async def test(logger: AsyncLogger):
    await logger.echo("Test успешен")
```

## Логгер

Для использования логгера импортируй `AsyncLogger`:
```python

async def main():
    async with AsyncLogger("127.0.0.1", 8080, file_path="logs/app.log") as logger:
        await logger.echo("server started")
        await logger.warning("low memory")
        await logger.error("connection lost")

if __name__ == "__main__":
    asyncio.run(main())
```
## Шаблоны
```python
import asyncio
from gin import TemplateEngine, AsyncTemplateEngine

# синхронно
engine = TemplateEngine("templates", autoreload=True)
html = engine.render(
    "page.html",
    user={"name": "<b>Иван</b>", "tags": ["a", "b"]},
    items=[{"title": "one"}, {"title": "two"}],
)

# асинхронно
async def main():
    aengine = AsyncTemplateEngine("templates", autoreload=True)
    html = await aengine.arender(
        "page.html",
        user={"name": "<b>Иван</b>", "tags": ["a", "b"]},
        items=[{"title": "one"}, {"title": "two"}],
    )
    # из строки
    s = await aengine.arender_string(
        "{% for t in tags %}<li>{{ t | upper }}</li>{% endfor %}",
        tags=["a", "b"],
    )
    print(s)  # <li>A</li><li>B</li>

asyncio.run(main())
```
## Быстрый старт (async)
```python
import asyncio
from datetime import datetime

from sqlalchemy import String, DateTime, func
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from gin_orm import AsyncRepositoryMixin, get_async_link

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


class UserRepository(AsyncRepositoryMixin[User]):
    def __init__(self, session: async_sessionmaker):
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
from gin_orm import SyncRepositoryMixin

engine = create_engine("sqlite:///./test.db")
SessionLocal = sessionmaker(engine, expire_on_commit=False)


class UserRepository(SyncRepositoryMixin[User]):
    def __init__(self, session: sessionmaker):
        self.session = session


repo = UserRepository(SessionLocal)
user = repo.create(User(name="Bob", email="bob@example.com"))
print(repo.all(User))
```
## API — методы репозитория

Все методы ниже появляются у класса через наследование от `AsyncRepositoryMixin[Model]` / `SyncRepositoryMixin[Model]`. Синтаксис одинаковый, разница только в `await` для async-версии.

> Методы **не перетирают** уже существующие в классе — можно смело переопределять их в своём репозитории.

---

### create

Создаёт запись в БД: `INSERT` + `commit` + `refresh`.

**Сигнатура:** `create(model)`

| Параметр | Тип | Описание |
|---|---|---|
| `model` | экземпляр ORM-модели | Объект, который нужно сохранить |

**Возвращает:** тот же объект, но после `refresh` — с заполненными `id`, `created_at` и другими `server_default`-полями.

**Бросает:** `GinCannotCreate` — если БД отклонила вставку (unique, NULL, FK и т.п.).

Пример 1 — простое создание:
```python
user = await repo.create(User(name="Alice", email="alice@example.com"))
print(user.id)          # заполнен после refresh
print(user.created_at)  # server_default тоже подтянулся
```
Пример 2 — ловим unique-конфликт:
```python
try:
    await repo.create(User(name="Alice2", email="alice@example.com"))
except GinCannotCreate as e:
    print(f"не создалось: {e}")
```
Пример 3 — создать несколько подряд:
```python
for i in range(5):
    await repo.create(User(name=f"User{i}", email=f"u{i}@example.com"))
```
---

### all

Возвращает все записи модели.

**Сигнатура:** `all(model, *, raise_if_empty=False)`

| Параметр | Тип | По умолчанию | Описание |
|---|---|---|---|
| `model` | класс ORM-модели | — | Какую таблицу читать |
| `raise_if_empty` | `bool` | `False` | Если `True` и список пуст — бросить `GinListIsEmpty` |

**Возвращает:** `list[Model]` — список объектов (пустой, если записей нет и `raise_if_empty=False`).

**Бросает:** `GinListIsEmpty` — только если `raise_if_empty=True` и записей нет; `GinInternalServerError` — при ошибке БД.

Пример 1 — просто получить всё:

users = await repo.all(User)
print([u.name for u in users])  # [] если пусто

Пример 2 — гарантированно непустой список:

try:
    users = await repo.all(User, raise_if_empty=True)
except GinListIsEmpty as e:
    print(f"таблица пуста: {e}")

Пример 3 — посчитать количество:

users = await repo.all(User)
print(f"всего пользователей: {len(users)}")

---

### get

Ищет **одну** запись по фильтрам. Оборачивает `SELECT ... WHERE ... LIMIT 1`.

**Сигнатура:** `get(model, *, raise_if_missing=True, **filters)`

| Параметр | Тип | По умолчанию | Описание |
|---|---|---|---|
| `model` | класс ORM-модели | — | Какую таблицу читать |
| `raise_if_missing` | `bool` | `True` | Если `True` и запись не найдена — бросить `GinNotFound` |
| `**filters` | `kwargs` | — | Условия `column=value` (точное `==`) |

**Возвращает:** объект модели или `None` (если `raise_if_missing=False` и не найдено).

**Бросает:** `GinNotFound` — если `raise_if_missing=True` и запись не найдена; `GinInternalServerError` — при ошибке БД.

Пример 1 — найдено:

user = await repo.get(User, id=1)
print(user.name)

Пример 2 — не найдено, ловим исключение:

try:
    await repo.get(User, id=9999)
except GinNotFound as e:
    print(f"нет такого: {e}")  # User not found (id=9999)

Пример 3 — не найдено, без исключения:
```python
user = await repo.get(User, raise_if_missing=False, id=9999)
print(user)  # None
```
Пример 4 — несколько фильтров (AND):
```python
user = await repo.get(User, name="Alice", is_active=True)
```
Пример 5 — поиск по email (частый кейс):
```python
user = await repo.get(User, raise_if_missing=False, email="alice@example.com")
if user is None:
    print("пользователь не зарегистрирован")
```
> ⚠️ `get` использует `filter_by`, то есть только `==`. Для `>`, `<`, `LIKE`, `IN` — пиши кастомный метод с `select(...).where(...)`.


### filter

Возвращает **список** записей по фильтрам. Оборачивает `SELECT ... WHERE ...`.

**Сигнатура:** `filter(model, *, raise_if_empty=False, **filters)`

| Параметр | Тип | По умолчанию | Описание |
|---|---|---|---|
| `model` | класс ORM-модели | — | Какую таблицу читать |
| `raise_if_empty` | `bool` | `False` | Если `True` и список пуст — бросить `GinListIsEmpty` |
| `**filters` | `kwargs` | — | Условия `column=value` (точное `==`) |

**Возвращает:** `list[Model]` — список подходящих объектов.

**Бросает:** `GinListIsEmpty` — только если `raise_if_empty=True` и ничего не найдено; `GinInternalServerError` — при ошибке БД.

Пример 1 — все активные:

active = await repo.filter(User, is_active=True)
print([u.name for u in active])

Пример 2 — несколько фильтров (AND):

found = await repo.filter(User, is_active=True, name="Alice")

Пример 3 — пусто без исключения:

empty = await repo.filter(User, is_active=False)
print(empty)  # []

Пример 4 — пусто с исключением:

try:
    await repo.filter(User, raise_if_empty=True, is_active=False)
except GinListIsEmpty as e:
    print(f"ничего не нашли: {e}")

Пример 5 — фильтр по внешнему ключу:

posts = await repo.filter(Post, author_id=1)

---

### update

Обновляет поля объекта и сохраняет в БД: `setattr` + `add` + `commit` + `refresh`.

**Сигнатура:** `update(model, **kwargs)`

| Параметр | Тип | Описание |
|---|---|---|
| `model` | экземпляр ORM-модели | Объект, который нужно обновить |
| `**kwargs` | `kwargs` | Поля и новые значения: `column=new_value` |

**Возвращает:** тот же объект после `refresh` — с актуальными значениями из БД.

**Бросает:** `GinInternalServerError` — при ошибке БД (включая нарушение unique).

Пример 1 — обновить несколько полей:
```python
user = await repo.get(User, id=1)
updated = await repo.update(user, name="Alice Cooper", is_active=False)
print(updated.name)        # Alice Cooper
print(updated.is_active)   # False
```
Пример 2 — обновить одно поле:

await repo.update(user, email="new@example.com")

Пример 3 — «мягкое удаление» через флаг:

await repo.update(user, is_active=False)

Пример 4 — обновление по цепочке (get → update):
```python
user = await repo.get(User, email="alice@example.com")
user = await repo.update(user, name="Alice C.")
print(user.name)  # Alice C.
```
> 💡 `update` не проверяет, существует ли объект в БД. Если передать detached-объект с несуществующим `id` — SQLAlchemy кинет ошибку, которую `gin` обернёт в `GinInternalServerError`.

---

### delete

Удаляет запись из БД: `DELETE` + `commit`.

**Сигнатура:** `delete(model)`

| Параметр | Тип | Описание |
|---|---|---|
| `model` | экземпляр ORM-модели | Объект, который нужно удалить |

**Возвращает:** `None`.

**Бросает:** `GinInternalServerError` — при ошибке БД (например, FK constraint).

Пример 1 — удалить по id:
```python
user = await repo.get(User, id=1)
await repo.delete(user)
```
Пример 2 — проверить, что удалилось:
```python
print(await repo.get(User, raise_if_missing=False, id=1))  # None
```
Пример 3 — удалить всех неактивных (циклом):
```python
inactive = await repo.filter(User, is_active=False)
for u in inactive:
    await repo.delete(u)
```
> ⚠️ После `delete` объект остаётся в памяти, но в БД его уже нет. Не пытайся делать `update` на нём — получишь ошибку.

---

## Валидация

Миксины `SyncValidatorMixin` и `AsyncValidatorMixin` дают три метода:

- `email_validate(email) -> bool`
- `password_validate(password) -> bool`
- `have_profanity_checker(text) -> bool`

Плюс async-версия добавляет `validate_user_payload(email, password, bio_text="") -> dict`, который запускает все проверки параллельно через `asyncio.gather`.

Синхронный вариант — для синхронных репозиториев, async — для асинхронных.

### Правила проверок

**Email:**

- один `@`, есть точка в домене;
- локальная часть ≥ 2 символа, домен ≥ 4;
- не одноразовый домен (`mailinator.com` и т.п.);
- без `..`.

**Пароль:**

- длина 8–128;
- без пробелов;
- есть заглавная, строчная, цифра и спецсимвол;
- не начинается с `qwerty`, `12345`, `password`, `admin`, `letmein`, `welcome`.

**Мат:**

- приводит к нижнему регистру;
- заменяет leet-обманки (`хyй`, `6лять`, `cука` → кириллица);
- схлопывает повторяющиеся буквы (`сууука` → `сука`);
- проверяет и по словам, и по склеенному тексту (обход через `с.у.к.а`).

### Пример (sync)

from gin import SyncValidatorMixin, SyncRepositoryMixin
from sqlalchemy.orm import sessionmaker


class UserSyncRepository(SyncValidatorMixin, SyncRepositoryMixin[User]):
    def __init__(self, session: sessionmaker):
        self.session = session

    def register(self, name: str, email: str, password: str):
        if not self.email_validate(email):
            return "Email is not good"
        if not self.password_validate(password):
            return "Password not good"
        if self.have_profanity_checker(name):
            return "Name contains bad words"

        new_user = User(name=name, email=email, password=password)
        return self.create(new_user)

Пример использования:

repo = UserSyncRepository(SessionLocal)

print(repo.register("Alice", "alice@example.com", "Str0ng!Pass"))  # объект User
print(repo.register("Bob", "bob@example", "12345"))                # "Email is not good"
print(repo.register("Bad", "bad@example.com", "qwerty"))           # "Password not good"
print(repo.register("с.у.к.а", "s@example.com", "Str0ng!Pass"))    # "Name contains bad words"

### Пример (async)

from gin import AsyncValidatorMixin, AsyncRepositoryMixin
from sqlalchemy.ext.asyncio import async_sessionmaker


class UserAsyncRepository(AsyncValidatorMixin, AsyncRepositoryMixin[User]):
    def __init__(self, session: async_sessionmaker):
        self.session = session

    async def register(self, name: str, email: str, password: str):
        result = await self.validate_user_payload(
            email=email,
            password=password,
            bio_text=name,
        )
        if not result["is_valid"]:
            return result  # словарь с причинами

        new_user = User(name=name, email=email, password=password)
        return await self.create(new_user)

Пример использования:

repo = UserAsyncRepository(SessionLocal)

print(await repo.register("Alice", "alice@example.com", "Str0ng!Pass"))
# {'is_valid': True, 'email_valid': True, 'password_valid': True, 'clean_text': True} → объект User

print(await repo.register("Bob", "bob@example", "12345"))
# {'is_valid': False, 'email_valid': False, 'password_valid': False, 'clean_text': True}

## Исключения

Все исключения наследуются от `GinError` и импортируются из `gin`:

from gin import (
    GinError,
    GinNotFound,
    GinCannotCreate,
    GinListIsEmpty,
    GinInternalServerError,
)

| Исключение | Когда бросается | Атрибуты |
|---|---|---|
| `GinError` | Базовое, само по себе не бросается | — |
| `GinNotFound` | `get(..., raise_if_missing=True)` не нашёл запись | `.model`, `.filters` |
| `GinCannotCreate` | `create` упал (unique, NULL, FK) | `.reason` |
| `GinListIsEmpty` | `all`/`filter` с `raise_if_empty=True`, но пусто | `.reason` |
| `GinInternalServerError` | любая другая ошибка БД / сессии / транзакции | `.reason` |

Пример 1 — конкретные исключения:

from gin import GinError, GinNotFound, GinListIsEmpty

try:
    user = await repo.get(User, id=9999)
except GinNotFound as e:
    print(f"не найден: model={e.model}, filters={e.filters}")

try:
    users = await repo.filter(User, raise_if_empty=True, is_active=False)
except GinListIsEmpty as e:
    print(f"пусто: {e.reason}")

Пример 2 — ловить всё сразу:

try:
    ...
except GinError as e:
    print(f"что-то пошло не так: {e}")

Пример 3 — обработка в FastAPI:

from fastapi import HTTPException
from gin import GinNotFound

@app.get("/users/{user_id}")
async def get_user(user_id: int):
    try:
        return await repo.get(User, id=user_id)
    except GinNotFound:
        raise HTTPException(status_code=404, detail="User not found")

## Утилиты подключения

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

## Кастомные методы в репозитории

Миксин даёт базу, а доменную специфику добавляй в самом классе:
```python
class UserRepository(AsyncRepositoryMixin[User]):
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
Пример использования:
```python
repo = UserRepository(SessionLocal)

user = await repo.get_by_email("alice@example.com")
if user:
    user = await repo.activate(user)

print("активных:", await repo.count_active())
```
## Рецепты

### Регистрация пользователя с валидацией (async)

class AuthRepository(AsyncValidatorMixin, AsyncRepositoryMixin[User]):
    def __init__(self, session: async_sessionmaker):
        self.session = session

    async def register(self, email: str, password: str, name: str):
        check = await self.validate_user_payload(email, password, name)
        if not check["is_valid"]:
            return {"ok": False, "errors": check}

        if await self.get(User, raise_if_missing=False, email=email):
            return {"ok": False, "errors": {"email": "already taken"}}

        user = await self.create(User(email=email, password=password, name=name))
        return {"ok": True, "user_id": user.id}

### Пагинация (кастомный метод)

async def paginate(self, model, page: int = 1, size: int = 20):
    offset = (page - 1) * size
    async with self.session() as session:
        stmt = select(model).offset(offset).limit(size)
        return (await session.execute(stmt)).scalars().all()

### Поиск по подстроке (LIKE)

async def search_by_name(self, query: str):
    async with self.session() as session:
        stmt = select(User).where(User.name.ilike(f"%{query}%"))
        return (await session.execute(stmt)).scalars().all()

### Загрузка связей через selectinload (против MissingGreenlet)

from sqlalchemy.orm import selectinload

async def get_with_posts(self, user_id: int) -> User | None:
    async with self.session() as session:
        stmt = (
            select(User)
            .options(selectinload(User.posts))
            .filter_by(id=user_id)
        )
        return (await session.execute(stmt)).scalar_one_or_none()

### Массовое создание в одной транзакции
```python
async def create_many(self, models: list) -> list:
    async with self.session() as session:
        session.add_all(models)
        await session.commit()
        for m in models:
            await session.refresh(m)
    return models
```
## Важные нюансы

1. **`expire_on_commit=False`** в `async_sessionmaker`/`sessionmaker` — обязателен. Иначе после выхода из `async with` объект «протухнет» и обращение к `user.id` упадёт с `DetachedInstanceError`.
2. **`self.session` — это фабрика** (`async_sessionmaker`), а не открытая сессия. Каждый метод сам делает `async with self.session() as session:`.
3. **`filter_by` — только `==`.** Для `>`, `<`, `LIKE`, `IN`, `OR` пиши кастомный метод с `select(...).where(...)`.
4. **Lazy-связи в async опасны.** После `await repo.all(User)` обращение к `user.posts` без `selectinload` даст `MissingGreenlet`. Загружай связи явно в кастомных методах.
5. **Миксины вместо декораторов.** Наследование `AsyncRepositoryMixin[User]` / `SyncRepositoryMixin[User]` / `AsyncValidatorMixin` / `SyncValidatorMixin` даёт полное автодополнение в PyCharm. Декораторы `@async_repository` / `@sync_repository` / `@async_validate` / `@sync_validate` больше не используются.
6. **Порядок наследования:** валидатор — **перед** репозиторием: `class X(AsyncValidatorMixin, AsyncRepositoryMixin[User])`.

### Еще немного кода
Недавно добавился новый пакет gin_orm.another SyncToken и AsyncToken
Пример SyncToken
```python
from gin_orm.another import SyncTokenOperation

with SyncTokenOperation(json_file_path='secret_key.json') as token:
    token_result = SyncTokenOperation.jwt_token_create(payload={'user_id': '1'})
```

## Требования

- Python ≥ 3.10
- SQLAlchemy ≥ 2.0 (`sqlalchemy[asyncio]`)
- aiosqlite ≥ 0.19 (для async SQLite; для Postgres используй `asyncpg`)

## Новое обновлени виде миграции

## Быстрый старт

Подключение к базе:

```python
from gin_orm import get_async_link
from gin_orm.orm import (
    Column, Integer, String, DeclarativeBase,
    create_async_engine, async_sessionmaker, AsyncSession,
)

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True)
    name = Column(String, nullable=False)

engine = create_async_engine(get_async_link("app.db"))
async_session = async_sessionmaker(engine, expire_on_commit=False, class_=AsyncSession)
```

Репозиторий:

```python
from gin_orm import AsyncRepositoryMixin

class UserRepository(AsyncRepositoryMixin):
    def __init__(self, session_factory):
        self.session = session_factory

repo = UserRepository(async_session)
```

Использование:

```python
user = await repo.create(User(name="karen"))
users = await repo.all(User)
one = await repo.get(User, name="karen")
many = await repo.filter(User, name="karen")
first = await repo.first(User, name="karen")
total = await repo.count(User)
exists = await repo.exists(User, name="karen")
```

Для синхронного кода используйте `SyncRepositoryMixin` с `create_engine` и `sessionmaker`. Методы те же, только без `await`.

## Миграции

Синхронно:

```python
from gin_orm.migration import migration_add_new_column

User.engine = engine
migration_add_new_column(User, "email", str, default_type="has not email")
```

Асинхронно:

```python
from gin_orm.migration import async_migration_add_new_column

User.engine = engine
await async_migration_add_new_column(User, "email", str, default_type="has not email")
```

Доступные функции:

- `add_new_column` — добавить колонку
- `drop_column` — удалить колонку
- `rename_column` — переименовать колонку
- `change_column_type` — сменить тип колонки (на SQLite пересоздаёт таблицу)
- `create_table` — создать таблицу
- `drop_table` — удалить таблицу

Асинхронные версии называются с префиксом `async_`. Все функции идемпотентны: возвращают `True`, если изменение применено, и `False`, если уже было. `engine` можно передать явно параметром `engine=`.

## Логгер

```python
from gin_orm import logg, AsyncLogger

@logg(host="localhost", port=8000)
async def index_service(logger: AsyncLogger):
    await logger.echo("index")
    return {"hello": "world"}
```

Логгер внедряется через аргумент функции. Удобно использовать в FastAPI-эндпоинтах: `return await index_service()`.

## JWT

```python
from gin_orm import SyncTokenOperation, AsyncTokenOperation

op = SyncTokenOperation("config.json")
token = op.jwt_token_create({"sub": "user_123"})
data = op.jwt_token_decode(token)
ok = op.jwt_token_verify(token)
```

Асинхронная версия:

```python
op = await AsyncTokenOperation.create("config.json")
token = await op.jwt_token_create({"sub": "user_123"})
```

`config.json` должен содержать `key` и опционально `algorithm` и `expires_in`.

## Валидаторы

```python
from gin_orm import SyncValidatorMixin, AsyncValidatorMixin

class Validator(AsyncValidatorMixin):
    pass

v = Validator()
await v.email_validate("user@example.com")
await v.password_validate("Secret123!")
await v.have_profanity_checker("some text")
```

Проверяет email (формат и одноразовые домены), пароль (длина, регистр, цифры, спецсимволы, слабые паттерны) и нецензурную лексику (с учётом leet-замен).

### Пример нового класса GinService
```python
from fastapi import FastAPI
from egin.api import GinController, get, post  # Импортируйте из вашего файла


class HelloService(GinController):
    def __init__(self, app: FastAPI):
        super().__init__(app)
        self.counter = 0

    @get("/")
    async def hello(self):
        return {"message": "Привет, мир!"}

    @post("/click")
    async def add_click(self):
        self.counter += 1
        return {"clicks": self.counter}


app = FastAPI()

service = HelloService(app)
service.initial_app()

```

### Также все импорты теперь через egin

## Лицензия

MIT
