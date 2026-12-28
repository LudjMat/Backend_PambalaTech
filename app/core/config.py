"""Application configuration loaded from environment variables / .env file.

Uses pydantic-settings. Secrets must never be committed; see .env.example.
"""

import ipaddress
from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    # Application
    APP_NAME: str = "pambalatech-api"
    APP_ENV: str = "development"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"

    # Database - must be provided via environment (never hardcode credentials)
    DATABASE_URL: str = ""

    # JWT (access tokens)
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    JWT_ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    JWT_ISSUER: str = "pambalatech-api"
    JWT_AUDIENCE: str = "pambalatech-app"

    # Code hashing (separate from JWT secret for low-entropy codes)
    CODE_HASH_SECRET_KEY: str = ""

    # Refresh tokens (opaque, rotating, stored hashed)
    REFRESH_TOKEN_EXPIRE_DAYS: int = 30
    REFRESH_COOKIE_NAME: str = "pt_refresh"
    REFRESH_COOKIE_SAMESITE: str = "lax"  # lax | strict | none

    # CSRF / trusted origins (comma-separated, exact scheme://host[:port])
    AUTH_TRUSTED_ORIGINS: str = ""

    # Trusted reverse proxies (comma-separated IPs/CIDRs). X-Forwarded-For
    # is only honoured when the direct peer belongs to this list.
    TRUSTED_PROXIES: str = ""

    # Rate limiting (persistent PostgreSQL backend; "memory" for dev/tests)
    RATE_LIMIT_ENABLED: bool = True
    RATE_LIMIT_BACKEND: str = "postgres"  # postgres | memory
    RATE_LIMIT_LOGIN_IP_LIMIT: int = 10
    RATE_LIMIT_LOGIN_IP_WINDOW_SECONDS: int = 60
    RATE_LIMIT_LOGIN_ID_LIMIT: int = 5
    RATE_LIMIT_LOGIN_ID_WINDOW_SECONDS: int = 300
    RATE_LIMIT_REGISTER_IP_LIMIT: int = 5
    RATE_LIMIT_REGISTER_IP_WINDOW_SECONDS: int = 3600
    RATE_LIMIT_REFRESH_IP_LIMIT: int = 30
    RATE_LIMIT_REFRESH_IP_WINDOW_SECONDS: int = 60

    @model_validator(mode="after")
    def _no_wildcard_origins_in_production(self):
        if self.is_production:
            bad = {"*", "null"} & set(self.trusted_origins)
            if bad:
                raise ValueError(
                    "AUTH_TRUSTED_ORIGINS cannot contain wildcards "
                    "in production"
                )
        return self

    @property
    def trusted_origins(self) -> list[str]:
        return [
            o.strip().rstrip("/")
            for o in self.AUTH_TRUSTED_ORIGINS.split(",")
            if o.strip()
        ]

    @model_validator(mode="after")
    def _validate_trusted_proxies(self):
        for part in self.TRUSTED_PROXIES.split(","):
            part = part.strip()
            if part:
                try:
                    ipaddress.ip_network(part, strict=False)
                except ValueError as exc:
                    raise ValueError(
                        f"TRUSTED_PROXIES contains invalid entry: {part!r}"
                    ) from exc
        return self

    @property
    def trusted_proxy_networks(self) -> list[ipaddress.IPv4Network | ipaddress.IPv6Network]:
        return [
            ipaddress.ip_network(part.strip(), strict=False)
            for part in self.TRUSTED_PROXIES.split(",")
            if part.strip()
        ]

    @property
    def database_url(self) -> str:
        return self.DATABASE_URL

    @property
    def is_production(self) -> bool:
        return self.APP_ENV.lower() == "production"

    @property
    def refresh_cookie_secure(self) -> bool:
        # Secure cookies only make sense over HTTPS (production).
        return self.is_production


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
