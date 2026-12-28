"""Shared helpers for DB-backed test fixtures."""

def stamp_alembic_head(test_url: str) -> None:
    """Record `head` in alembic_version for a fixture-built test schema.

    Module fixtures rebuild pambalatech_test via DROP SCHEMA + create_all
    (the 13 legacy tables predate Alembic's empty baseline, so they cannot
    be produced by `alembic upgrade`). Stamping head keeps alembic_version
    present and truthful — create_all == head metadata is continuously
    enforced by `alembic check` and tests/test_models.py.

    env.py injects settings.DATABASE_URL, so it is temporarily pointed at
    the test database for the duration of the stamp.
    """
    from alembic import command
    from alembic.config import Config

    from app.core.config import settings

    old_url = settings.DATABASE_URL
    settings.DATABASE_URL = test_url
    try:
        cfg = Config()
        cfg.set_main_option("script_location", "migrations")
        command.stamp(cfg, "head")
    finally:
        settings.DATABASE_URL = old_url
