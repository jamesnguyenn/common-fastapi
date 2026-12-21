from collections.abc import AsyncGenerator
from functools import lru_cache
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlmodel.ext.asyncio.session import AsyncSession

from core.settings import get_settings


class Database:
    def __init__(
        self,
        db_url: str,
        *,
        pool_size: int = 10,
        max_overflow: int = 20,
        echo: bool = False,
    ):
        self.engine = create_async_engine(
            db_url,
            echo=echo,
            pool_pre_ping=True,  # Check a connection is alive before using it
            pool_size=pool_size,  # Connections kept ready in the pool
            max_overflow=max_overflow,  # Extra connections allowed under high load
        )
        self.session_factory = async_sessionmaker(
            bind=self.engine,
            class_=AsyncSession,
            expire_on_commit=False,  # Avoid attribute-access errors after commit
        )

    async def get_session(self) -> AsyncGenerator[AsyncSession, None]:
        """One session/transaction per request: commit on success, roll back on error."""
        async with self.session_factory() as session:
            try:
                yield session
                await session.commit()
            except BaseException:
                await session.rollback()
                raise


@lru_cache
def get_database() -> Database:
    s = get_settings()
    return Database(
        db_url=s.database_url,
        pool_size=s.db_pool_size,
        max_overflow=s.db_max_overflow,
        echo=s.db_echo,
    )


async def get_session() -> AsyncGenerator[AsyncSession, None]:
    async for session in get_database().get_session():
        yield session


# scope="function": the commit runs BEFORE the response is sent, so clients always
# see committed data and a failed commit yields a 500 instead of "200, then data lost".
AsyncSessionDep = Annotated[
    AsyncSession, Depends(get_session, use_cache=True, scope="function")
]
