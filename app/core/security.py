"""Security helpers.

Phase 1 foundation only: settings placeholders and password hashing helpers.
Authentication/authorization will be implemented in a later phase.
"""

import hashlib
import hmac
import secrets

from app.core.config import settings

# Password hashing will move to argon2/bcrypt when auth is implemented.
# For now we only expose constant-time helpers used by tests/utils.


def hash_password(password: str) -> str:
    """Deterministic SHA-256 hash - TEMPORARY placeholder.

    TODO(phase-2): replace with argon2 or bcrypt before any real auth work.
    """
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def verify_password(password: str, hashed: str) -> bool:
    return hmac.compare_digest(hash_password(password), hashed)


def generate_token() -> str:
    return secrets.token_urlsafe(32)


def secret_key_configured() -> bool:
    return bool(settings.SECRET_KEY) and settings.SECRET_KEY != "change-me"
