"""SQLAlchemy engine, session factory and declarative base.

Synchronous SQLAlchemy 2.x setup. The engine is created lazily so the
application can still start (and report degraded health) when the database
is unreachable.
"""

from collections.abc import Generator

from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import settings


class Base(DeclarativeBase):
    """Declarative base for all ORM models.

    NOTE: models for the existing `pambalatech` schema are intentionally NOT
    mapped yet. Before enabling Alembic autogenerate, map the real schema
    (see migrations/env.py notes) so autogenerate does not propose dropping
    existing tables.
    """


_engine: Engine | None = None
_SessionLocal: sessionmaker[Session] | None = None


def get_engine() -> Engine:
    global _engine
    if _engine is None:
        if not settings.DATABASE_URL:
            raise RuntimeError("DATABASE_URL is not configured")
        _engine = create_engine(
            settings.DATABASE_URL,
            pool_pre_ping=True,
            pool_size=5,
            max_overflow=10,
        )
    return _engine


def get_session_local() -> sessionmaker[Session]:
    global _SessionLocal
    if _SessionLocal is None:
        _SessionLocal = sessionmaker(
            bind=get_engine(), autoflush=False, expire_on_commit=False
        )
    return _SessionLocal


def get_db() -> Generator[Session, None, None]:
    """FastAPI dependency yielding a database session."""
    session = get_session_local()()
    try:
        yield session
    finally:
        session.close()


def check_database_connection() -> bool:
    """Return True if the database accepts a trivial read-only query."""
    try:
        engine = get_engine()
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return True
    except Exception:
        return False
