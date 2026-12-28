"""Password hashing with Argon2id.

Parameters (argon2-cffi defaults, aligned with RFC 9106 recommendations):
- algorithm: Argon2id
- time_cost (iterations): 3
- memory_cost: 65536 KiB (64 MiB)
- parallelism: 4 lanes
- hash_len: 32 bytes, salt_len: 16 bytes

Rules:
- Never store plaintext passwords.
- Never log passwords, hashes or secrets.
- NO plaintext fallback: hashes that are not valid Argon2id PHC strings
  (e.g. the legacy accounts) simply fail verification.
"""

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError, VerifyMismatchError

_hasher = PasswordHasher(
    time_cost=3,
    memory_cost=65536,
    parallelism=4,
    hash_len=32,
    salt_len=16,
)


def hash_password(password: str) -> str:
    """Return an Argon2id PHC string for `password`."""
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    """Constant-time Argon2id verification.

    Returns False for wrong passwords AND for non-Argon2id hashes
    (legacy accounts stay locked until a secure reset flow).
    """
    try:
        return _hasher.verify(password_hash, password)
    except (VerifyMismatchError, VerificationError, ValueError):
        return False


def needs_rehash(password_hash: str) -> bool:
    """True when the hash was produced with outdated parameters."""
    try:
        return _hasher.check_needs_rehash(password_hash)
    except (VerificationError, ValueError):
        return False
