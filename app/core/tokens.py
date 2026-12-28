"""JWT access-token helpers (PyJWT).

- Algorithm is fixed from settings (never taken from the token).
- issuer and audience are always validated on decode.
- Minimal claims: sub (usuario.id), iss, aud, iat, exp, jti.
"""

import uuid
from datetime import datetime, timedelta, timezone

import jwt

from app.core.config import settings


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(usuario_id: uuid.UUID) -> str:
    now = _utcnow()
    payload = {
        "sub": str(usuario_id),
        "iss": settings.JWT_ISSUER,
        "aud": settings.JWT_AUDIENCE,
        "iat": now,
        "exp": now
        + timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES),
        "jti": uuid.uuid4().hex,
    }
    return jwt.encode(
        payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
    )


def decode_access_token(token: str) -> dict:
    """Decode and validate a JWT. Raises jwt.PyJWTError on any failure."""
    return jwt.decode(
        token,
        settings.JWT_SECRET_KEY,
        algorithms=[settings.JWT_ALGORITHM],  # fixed list - no alg from token
        issuer=settings.JWT_ISSUER,
        audience=settings.JWT_AUDIENCE,
    )


def access_token_expires_in_seconds() -> int:
    return settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60
