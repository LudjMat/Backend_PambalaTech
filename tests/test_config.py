"""Tests for application configuration (pydantic-settings)."""

from app.core.config import Settings, get_settings


def test_settings_loads_with_defaults():
    settings = Settings(_env_file=None)
    assert settings.APP_NAME == "pambalatech-api"
    assert settings.API_V1_PREFIX == "/api/v1"
    assert settings.DATABASE_URL == ""


def test_database_url_comes_from_environment(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql+psycopg://u:p@h:5432/db")
    settings = Settings(_env_file=None)
    assert settings.database_url == "postgresql+psycopg://u:p@h:5432/db"


def test_get_settings_is_cached():
    assert get_settings() is get_settings()
