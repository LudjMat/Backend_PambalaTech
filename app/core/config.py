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

    # Verification codes (EMAIL_VERIFICATION / PASSWORD_RESET / PHONE_VERIFICATION)
    CODE_ENTROPY_BYTES: int = 32  # bytes of entropy -> secrets.token_urlsafe
    CODE_VERIFICATION_EMAIL_TTL_SECONDS: int = 900    # 15 min
    CODE_PASSWORD_RESET_TTL_SECONDS: int = 1800       # 30 min
    CODE_PHONE_VERIFICATION_TTL_SECONDS: int = 900    # 15 min (future SMS)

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
    # HMAC key for rate-limit subjects (emails are enumerable -> plain
    # SHA-256 would be reversible). Empty = plain SHA-256 (dev only).
    RATE_LIMIT_SUBJECT_SECRET_KEY: str = ""
    RATE_LIMIT_LOGIN_IP_LIMIT: int = 10
    RATE_LIMIT_LOGIN_IP_WINDOW_SECONDS: int = 60
    RATE_LIMIT_LOGIN_ID_LIMIT: int = 5
    RATE_LIMIT_LOGIN_ID_WINDOW_SECONDS: int = 300
    RATE_LIMIT_REGISTER_IP_LIMIT: int = 5
    RATE_LIMIT_REGISTER_IP_WINDOW_SECONDS: int = 3600
    RATE_LIMIT_REFRESH_IP_LIMIT: int = 30
    RATE_LIMIT_REFRESH_IP_WINDOW_SECONDS: int = 60

    # Rate limiting - verification/recovery codes (per IP and per
    # normalized+hashed identifier; emails/codes are never stored raw)
    RATE_LIMIT_CODE_EMAIL_REQ_IP_LIMIT: int = 5
    RATE_LIMIT_CODE_EMAIL_REQ_IP_WINDOW_SECONDS: int = 3600
    RATE_LIMIT_CODE_EMAIL_REQ_ID_LIMIT: int = 3
    RATE_LIMIT_CODE_EMAIL_REQ_ID_WINDOW_SECONDS: int = 3600
    RATE_LIMIT_CODE_EMAIL_CFM_IP_LIMIT: int = 10
    RATE_LIMIT_CODE_EMAIL_CFM_IP_WINDOW_SECONDS: int = 300
    RATE_LIMIT_CODE_EMAIL_CFM_ID_LIMIT: int = 10
    RATE_LIMIT_CODE_EMAIL_CFM_ID_WINDOW_SECONDS: int = 300
    RATE_LIMIT_CODE_RESET_REQ_IP_LIMIT: int = 5
    RATE_LIMIT_CODE_RESET_REQ_IP_WINDOW_SECONDS: int = 3600
    RATE_LIMIT_CODE_RESET_REQ_ID_LIMIT: int = 3
    RATE_LIMIT_CODE_RESET_REQ_ID_WINDOW_SECONDS: int = 3600
    RATE_LIMIT_CODE_RESET_CFM_IP_LIMIT: int = 10
    RATE_LIMIT_CODE_RESET_CFM_IP_WINDOW_SECONDS: int = 300
    RATE_LIMIT_CODE_RESET_CFM_ID_LIMIT: int = 10
    RATE_LIMIT_CODE_RESET_CFM_ID_WINDOW_SECONDS: int = 300

    # Transactional email via Resend (verification + password recovery only)
    RESEND_API_KEY: str = ""
    RESEND_FROM_EMAIL: str = ""
    RESEND_FROM_NAME: str = "PambalaTech"
    RESEND_API_TIMEOUT_SECONDS: float = 10.0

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
    def _rate_limit_secret_required_in_production(self):
        if self.is_production and not self.RATE_LIMIT_SUBJECT_SECRET_KEY:
            raise ValueError(
                "RATE_LIMIT_SUBJECT_SECRET_KEY must be set in production "
                "(HMAC key for rate-limit subjects; SHA-256 fallback is "
                "dev-only)"
            )
        return self

    @model_validator(mode="after")
    def _resend_required_in_production(self):
        if self.is_production and (
            not self.RESEND_API_KEY or not self.RESEND_FROM_EMAIL
        ):
            raise ValueError(
                "RESEND_API_KEY and RESEND_FROM_EMAIL must be set in "
                "production (transactional email delivery)"
            )
        return self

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
