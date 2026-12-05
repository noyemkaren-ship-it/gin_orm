# gin_orm/migration.py
from __future__ import annotations

from typing import Any, Iterable

from sqlalchemy import (
    Column,
    MetaData,
    Table,
    inspect,
    text,
    select,
)
from sqlalchemy.engine import Engine
from sqlalchemy.ext.asyncio import AsyncEngine


# ============================================================
#  Утилиты
# ============================================================

def _table_name(model: type) -> str:
    """Возвращает имя таблицы модели (__tablename__ или __table__.name)."""
    name = getattr(model, "__tablename__", None)
    if name is None:
        table = getattr(model, "__table__", None)
        if table is None:
            raise ValueError(f"{model!r} не является ORM-моделью (нет __tablename__/__table__)")
        name = table.name
    return name


def _column_type_sql(col_type: Any) -> str:
    """Преобразует тип SQLAlchemy/Python в SQL-строку для DDL."""
    if isinstance(col_type, str):
        return col_type
    if isinstance(col_type, type) and issubclass(col_type, (int, str, float, bool, bytes)):
        py2sql = {int: "INTEGER", str: "VARCHAR", float: "REAL", bool: "BOOLEAN", bytes: "BLOB"}
        return py2sql.get(col_type, "VARCHAR")
    # SQLAlchemy-тип (String, Integer, ...)
    try:
        from sqlalchemy.dialects import sqlite
        return col_type().compile(dialect=sqlite.dialect())
    except Exception:
        return "VARCHAR"


def _quote(value: Any) -> str:
    """Экранирует значение для DEFAULT в DDL."""
    if value is None:
        return "NULL"
    if isinstance(value, bool):
        return "1" if value else "0"
    if isinstance(value, (int, float)):
        return str(value)
    return "'" + str(value).replace("'", "''") + "'"


# ============================================================
#  Синхронные миграции
# ============================================================

def migration_add_new_column(
    model: type,
    column_name: str,
    column_type: Any,
    *,
    default_type: Any = None,
    engine: Engine | None = None,
    nullable: bool = True,
) -> bool:
    """
    Добавляет новую колонку в таблицу модели.

    Пример:
        migration_add_new_column(User, "email", str, default_type="has not email")
    """
    engine = engine or _resolve_engine(model)
    table = _table_name(model)

    # если колонка уже есть — ничего не делаем
    insp = inspect(engine)
    if column_name in {c["name"] for c in insp.get_columns(table)}:
        return False

    sql_type = _column_type_sql(column_type)
    ddl = f'ALTER TABLE "{table}" ADD COLUMN "{column_name}" {sql_type}'
    if default_type is not None:
        ddl += f" DEFAULT {_quote(default_type)}"
    if not nullable:
        ddl += " NOT NULL"

    with engine.begin() as conn:
        conn.execute(text(ddl))
    return True


def migration_drop_column(
    model: type,
    column_name: str,
    *,
    engine: Engine | None = None,
) -> bool:
    """Удаляет колонку. SQLite 3.35+ поддерживает DROP COLUMN."""
    engine = engine or _resolve_engine(model)
    table = _table_name(model)

    insp = inspect(engine)
    if column_name not in {c["name"] for c in insp.get_columns(table)}:
        return False

    with engine.begin() as conn:
        conn.execute(text(f'ALTER TABLE "{table}" DROP COLUMN "{column_name}"'))
    return True


def migration_rename_column(
    model: type,
    old_name: str,
    new_name: str,
    *,
    engine: Engine | None = None,
) -> bool:
    """Переименовывает колонку."""
    engine = engine or _resolve_engine(model)
    table = _table_name(model)

    insp = inspect(engine)
    cols = {c["name"] for c in insp.get_columns(table)}
    if old_name not in cols or new_name in cols:
        return False

    with engine.begin() as conn:
        conn.execute(
            text(f'ALTER TABLE "{table}" RENAME COLUMN "{old_name}" TO "{new_name}"')
        )
    return True


def migration_change_column_type(
    model: type,
    column_name: str,
    new_type: Any,
    *,
    engine: Engine | None = None,
) -> bool:
    """
    Меняет тип колонки. В SQLite — через пересоздание таблицы
    (SQLite не поддерживает ALTER COLUMN TYPE). Для других БД — обычный ALTER.
    """
    engine = engine or _resolve_engine(model)
    table = _table_name(model)
    sql_type = _column_type_sql(new_type)

    insp = inspect(engine)
    if column_name not in {c["name"] for c in insp.get_columns(table)}:
        return False

    dialect = engine.dialect.name
    with engine.begin() as conn:
        if dialect == "sqlite":
            # SQLite: пересоздаём таблицу
            cols = insp.get_columns(table)
            col_defs = []
            for c in cols:
                ctype = c["type"].compile(dialect=engine.dialect)
                if c["name"] == column_name:
                    ctype = sql_type
                d = f'"{c["name"]}" {ctype}'
                if not c.get("nullable", True):
                    d += " NOT NULL"
                col_defs.append(d)
            tmp = f"{table}__migration_tmp"
            conn.execute(text(f'CREATE TABLE "{tmp}" ({", ".join(col_defs)})'))
            conn.execute(text(f'INSERT INTO "{tmp}" SELECT * FROM "{table}"'))
            conn.execute(text(f'DROP TABLE "{table}"'))
            conn.execute(text(f'ALTER TABLE "{tmp}" RENAME TO "{table}"'))
        else:
            conn.execute(
                text(f'ALTER TABLE "{table}" ALTER COLUMN "{column_name}" TYPE {sql_type}')
            )
    return True


def migration_create_table(model: type, *, engine: Engine | None = None) -> bool:
    """Создаёт таблицу модели, если её ещё нет."""
    engine = engine or _resolve_engine(model)
    table = getattr(model, "__table__", None)
    if table is None:
        raise ValueError(f"{model!r} не является ORM-моделью")
    insp = inspect(engine)
    if insp.has_table(table.name):
        return False
    table.create(bind=engine, checkfirst=True)
    return True


def migration_drop_table(model: type, *, engine: Engine | None = None) -> bool:
    """Удаляет таблицу модели, если она есть."""
    engine = engine or _resolve_engine(model)
    table = getattr(model, "__table__", None)
    if table is None:
        raise ValueError(f"{model!r} не является ORM-моделью")
    insp = inspect(engine)
    if not insp.has_table(table.name):
        return False
    table.drop(bind=engine, checkfirst=True)
    return True


def _resolve_engine(model: type) -> Engine:
    """
    Пытается найти engine у модели: model.engine / model.__engine__ / metadata.bind.
    Если не нашёл — кидает понятную ошибку.
    """
    eng = getattr(model, "engine", None) or getattr(model, "__engine__", None)
    if eng is None:
        meta = getattr(model, "metadata", None)
        eng = getattr(meta, "bind", None) if meta is not None else None
    if eng is None:
        raise RuntimeError(
            "engine не найден. Передай engine=... явно: "
            "migration_add_new_column(User, 'email', str, engine=engine)"
        )
    return eng


# ============================================================
#  Асинхронные миграции
# ============================================================

async def async_migration_add_new_column(
    model: type,
    column_name: str,
    column_type: Any,
    *,
    default_type: Any = None,
    engine: AsyncEngine | None = None,
    nullable: bool = True,
) -> bool:
    """
    Асинхронная версия добавления колонки.

    Пример:
        await async_migration_add_new_column(User, "email", str, default_type="has not email")
    """
    engine = engine or _resolve_async_engine(model)
    table = _table_name(model)
    sql_type = _column_type_sql(column_type)

    async with engine.begin() as conn:
        insp = await conn.run_sync(lambda sync_conn: inspect(sync_conn).get_columns(table))
        if column_name in {c["name"] for c in insp}:
            return False

        ddl = f'ALTER TABLE "{table}" ADD COLUMN "{column_name}" {sql_type}'
        if default_type is not None:
            ddl += f" DEFAULT {_quote(default_type)}"
        if not nullable:
            ddl += " NOT NULL"
        await conn.execute(text(ddl))
    return True


async def async_migration_drop_column(
    model: type,
    column_name: str,
    *,
    engine: AsyncEngine | None = None,
) -> bool:
    engine = engine or _resolve_async_engine(model)
    table = _table_name(model)
    async with engine.begin() as conn:
        cols = await conn.run_sync(lambda c: inspect(c).get_columns(table))
        if column_name not in {c["name"] for c in cols}:
            return False
        await conn.execute(text(f'ALTER TABLE "{table}" DROP COLUMN "{column_name}"'))
    return True


async def async_migration_rename_column(
    model: type,
    old_name: str,
    new_name: str,
    *,
    engine: AsyncEngine | None = None,
) -> bool:
    engine = engine or _resolve_async_engine(model)
    table = _table_name(model)
    async with engine.begin() as conn:
        cols = {c["name"] for c in await conn.run_sync(lambda c: inspect(c).get_columns(table))}
        if old_name not in cols or new_name in cols:
            return False
        await conn.execute(
            text(f'ALTER TABLE "{table}" RENAME COLUMN "{old_name}" TO "{new_name}"')
        )
    return True


async def async_migration_change_column_type(
    model: type,
    column_name: str,
    new_type: Any,
    *,
    engine: AsyncEngine | None = None,
) -> bool:
    engine = engine or _resolve_async_engine(model)
    table = _table_name(model)
    sql_type = _column_type_sql(new_type)
    dialect = engine.dialect.name

    async with engine.begin() as conn:
        cols = await conn.run_sync(lambda c: inspect(c).get_columns(table))
        if column_name not in {c["name"] for c in cols}:
            return False

        if dialect == "sqlite":
            col_defs = []
            for c in cols:
                ctype = c["type"].compile(dialect=engine.sync_engine.dialect)
                if c["name"] == column_name:
                    ctype = sql_type
                d = f'"{c["name"]}" {ctype}'
                if not c.get("nullable", True):
                    d += " NOT NULL"
                col_defs.append(d)
            tmp = f"{table}__migration_tmp"
            await conn.execute(text(f'CREATE TABLE "{tmp}" ({", ".join(col_defs)})'))
            await conn.execute(text(f'INSERT INTO "{tmp}" SELECT * FROM "{table}"'))
            await conn.execute(text(f'DROP TABLE "{table}"'))
            await conn.execute(text(f'ALTER TABLE "{tmp}" RENAME TO "{table}"'))
        else:
            await conn.execute(
                text(f'ALTER TABLE "{table}" ALTER COLUMN "{column_name}" TYPE {sql_type}')
            )
    return True


async def async_migration_create_table(model: type, *, engine: AsyncEngine | None = None) -> bool:
    engine = engine or _resolve_async_engine(model)
    table = getattr(model, "__table__", None)
    if table is None:
        raise ValueError(f"{model!r} не является ORM-моделью")
    async with engine.begin() as conn:
        exists = await conn.run_sync(lambda c: inspect(c).has_table(table.name))
        if exists:
            return False
        await conn.run_sync(table.create)
    return True


async def async_migration_drop_table(model: type, *, engine: AsyncEngine | None = None) -> bool:
    engine = engine or _resolve_async_engine(model)
    table = getattr(model, "__table__", None)
    if table is None:
        raise ValueError(f"{model!r} не является ORM-моделью")
    async with engine.begin() as conn:
        exists = await conn.run_sync(lambda c: inspect(c).has_table(table.name))
        if not exists:
            return False
        await conn.run_sync(table.drop)
    return True


def _resolve_async_engine(model: type) -> AsyncEngine:
    eng = getattr(model, "engine", None) or getattr(model, "__engine__", None)
    if eng is None or not isinstance(eng, AsyncEngine):
        raise RuntimeError(
            "AsyncEngine не найден. Передай engine=... явно: "
            "await async_migration_add_new_column(User, 'email', str, engine=engine)"
        )
    return eng