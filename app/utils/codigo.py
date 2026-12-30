"""Hashing for low-entropy verification codes (codigo.codigo_hash).

Numeric/alphanumeric codes have low entropy, so plain SHA-256 is
vulnerable to brute-force given DB access. HMAC-SHA256 with a dedicated
secret (CODE_HASH_SECRET_KEY, independent of JWT_SECRET_KEY) keyed-hashes
the code; the key lives only in the environment, never in the database.

Rules:
- Never store plaintext codes.
- Lookup is always scoped by (usuario_id, proposito); rows with
  proposito=NULL are legacy and must be rejected by callers.
- A code is usable only when estado=true, usado_em IS NULL and
  data_expiracao > now().
"""

import hashlib
import hmac

from app.core.config import settings


def _key() -> bytes:
    secret = settings.CODE_HASH_SECRET_KEY
    if not secret:
        raise RuntimeError(
            "CODE_HASH_SECRET_KEY is not configured; cannot hash codes"
        )
    return secret.encode("utf-8")


def hash_codigo(code: str) -> str:
    """Return the HMAC-SHA256 hex digest of a plaintext verification code."""
    return hmac.new(_key(), code.encode("utf-8"), hashlib.sha256).hexdigest()


def verify_codigo(code: str, codigo_hash: str) -> bool:
    """Constant-time verification of a plaintext code against its digest."""
    return hmac.compare_digest(hash_codigo(code), codigo_hash)
