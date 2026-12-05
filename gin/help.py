from typing import AsyncIterator
from sqlalchemy import Engine
from sqlalchemy.orm import DeclarativeBase
from sqlalchemy.ext.asyncio import (
    AsyncSession, async_sessionmaker
)

def get_async_link(
        db_name: str
) -> str:
    return f"sqlite+aiosqlite:///./{db_name}"

async def get_session(
        ses: async_sessionmaker
) -> AsyncIterator[AsyncSession]:
    async with ses() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise


def get_readme_link():
    return 'https://github.com/noyemkaren-ship-it/gin_orm/blob/main/README.md'


def create_all_tables(
        base: DeclarativeBase,
        engin: Engine
) -> None:
    try:
        base.metadata.create_all(engin)
    except Exception as e:
        print(f'Error {e}')