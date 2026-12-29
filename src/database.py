"""Database configuration and session management.

The database is far from the server, so every message to it costs time. Two things keep them few: a connection is
only tested when it has been idle for a while, and read_session() leaves out the messages that open and close a transaction.
"""
import time

from sqlalchemy import event, exc
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
from sqlalchemy.orm import declarative_base
from src.config import settings

# Create async engine
engine = create_async_engine(
    settings.database_url,
    echo=False,
    pool_size=5,
    max_overflow=10
)

CHECK_AFTER = 30  # seconds without use after which a connection may have been closed by the other side


@event.listens_for(engine.sync_engine, "checkin")
def _used(connection, record):
    record.info["used"] = time.monotonic()


@event.listens_for(engine.sync_engine, "checkout")
def _still_open(connection, record, proxy):
    """Like pool_pre_ping, which sends three messages every time, but only when there is reason for doubt"""
    if connection.driver_connection.is_closed():
        raise exc.DisconnectionError()  # the pool opens a new one
    if time.monotonic() - record.info.get("used", time.monotonic()) > CHECK_AFTER:
        try:
            connection.run_async(lambda c: c.execute("SELECT 1"))  # a single message; do_ping sends three
        except Exception as e:
            raise exc.DisconnectionError() from e


# Session factory
async_session = async_sessionmaker(
    engine,
    class_=AsyncSession,
    expire_on_commit=False
)

# For looking things up only: each query is a single message. Several changes that belong together need async_session
read_session = async_sessionmaker(
    engine.execution_options(isolation_level="AUTOCOMMIT"),
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False
)

# Base class for models
Base = declarative_base()


async def get_db() -> AsyncSession:
    """Dependency for getting database session"""
    async with async_session() as session:
        try:
            yield session
        finally:
            await session.close()


async def init_db():
    """Initialize database tables"""
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
