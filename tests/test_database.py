"""Database connectivity tests - read-only, safe to run against any env.

These tests NEVER write to the database. They are skipped automatically
when DATABASE_URL is not configured or the server is unreachable.
"""

import pytest
from sqlalchemy import text

from app.core.config import settings
from app.core.database import get_engine


def test_database_url_configured():
    """Documents whether a DATABASE_URL is present (informational)."""
    assert isinstance(settings.DATABASE_URL, str)


@pytest.mark.skipif(not settings.DATABASE_URL, reason="DATABASE_URL not set")
def test_database_accepts_select_1():
    engine = get_engine()
    with engine.connect() as conn:
        result = conn.execute(text("SELECT 1"))
        assert result.scalar() == 1


@pytest.mark.skipif(not settings.DATABASE_URL, reason="DATABASE_URL not set")
def test_database_reports_version(db_available):
    """Read-only sanity check that a real query executes."""
    if not db_available:
        pytest.skip("database unreachable")
    engine = get_engine()
    with engine.connect() as conn:
        version = conn.execute(text("SELECT version()")).scalar()
        assert "PostgreSQL" in version
