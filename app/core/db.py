from collections.abc import AsyncGenerator

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings

engine = create_async_engine(
    url=settings.POSTGRES_DSN,
    echo=settings.ECHO_SQL,
    pool_size=10,
    max_overflow=20,
    pool_pre_ping=True,
)

_celery_engine = create_async_engine(
    url=settings.POSTGRES_DSN,
    echo=settings.ECHO_SQL,
    poolclass=NullPool,
)

SessionLocal = async_sessionmaker(
    bind=engine,
    autoflush=False,
    expire_on_commit=False,
    autocommit=False,
)

CelerySessionLocal = async_sessionmaker(
    bind=_celery_engine,
    autoflush=False,
    expire_on_commit=False,
    autocommit=False,
)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    session = SessionLocal()
    try:
        yield session
    except Exception:
        await session.rollback()
        raise
    finally:
        await session.close()


async def close_db() -> None:
    await engine.dispose()
    await _celery_engine.dispose()
