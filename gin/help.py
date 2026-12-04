from typing import AsyncIterator
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

def get_async_link(db_name: str) -> str:
    return f"sqlite+aiosqlite:///./{db_name}"


async def get_session(ses: async_sessionmaker) -> AsyncIterator[AsyncSession]:
    async with ses() as session:
        try:
            yield session
        except Exception:
            await session.rollback()
            raise