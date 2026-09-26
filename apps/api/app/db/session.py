"""Async database engine and session."""

from collections.abc import AsyncGenerator

from app.core.config import get_settings
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

settings = get_settings()
database_url = settings.database_url.replace("postgresql://", "postgresql+asyncpg://")

if database_url.startswith("sqlite+"):
    engine = create_async_engine(database_url, echo=settings.debug)
else:
    engine = create_async_engine(
        database_url,
        echo=settings.debug,
        pool_size=10,
        max_overflow=20,
    )

async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    async with async_session() as session:
        try:
            yield session
            await session.commit()
        except Exception:
            await session.rollback()
            raise
