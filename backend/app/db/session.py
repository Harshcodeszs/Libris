from collections.abc import Iterator
from functools import lru_cache

from sqlalchemy import create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import Session, sessionmaker

from app.core.config import Settings, get_settings


def create_db_engine(settings: Settings) -> Engine:
    """Construct a PostgreSQL engine; no connection is opened until first use."""
    return create_engine(settings.database_url, pool_pre_ping=True)


@lru_cache
def get_engine() -> Engine:
    return create_db_engine(get_settings())


def get_db() -> Iterator[Session]:
    session_factory = sessionmaker(bind=get_engine(), autoflush=False)
    with session_factory() as session:
        yield session
