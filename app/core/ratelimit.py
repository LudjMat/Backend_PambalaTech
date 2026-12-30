"""Persistent fixed-window rate limiter backed by PostgreSQL.

Why PostgreSQL and not Redis/in-memory:
- No Redis infrastructure exists in this project; adding a paid/external
  service is out of scope.
- In-memory counters are per-worker and lost on restart — unacceptable for
  protecting auth endpoints in production.
- The `rate_limit` table (migration 0003) gives atomic upserts via
  INSERT ... ON CONFLICT, works across any number of uvicorn workers and
  survives restarts, at zero extra cost.

Subjects are stored as SHA-256 hashes — never raw IPs beyond what the
caller chooses to hash, never passwords or tokens.
"""

import hashlib
import hmac
import ipaddress
import logging
import random
import threading
import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import settings

logger = logging.getLogger(__name__)


class RateLimitExceeded(Exception):
    def __init__(self, retry_after: int):
        self.retry_after = retry_after
        super().__init__("rate limit exceeded")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def hash_subject(subject: str) -> str:
    """Hash of a rate-limit subject (IP or normalized identifier).

    HMAC-SHA256 keyed by RATE_LIMIT_SUBJECT_SECRET_KEY when configured —
    identifiers like emails are dictionary-attackable under plain
    SHA-256, and the keyed MAC prevents offline reversal of stored
    subjects. Falls back to plain SHA-256 only when no key is configured
    (local dev); production must set the variable.
    """
    key = settings.RATE_LIMIT_SUBJECT_SECRET_KEY
    if key:
        return hmac.new(
            key.encode("utf-8"), subject.encode("utf-8"), hashlib.sha256
        ).hexdigest()
    return hashlib.sha256(subject.encode("utf-8")).hexdigest()


def _ip_in_networks(ip_str: str, networks) -> bool:
    try:
        addr = ipaddress.ip_address(ip_str.strip())
    except ValueError:
        return False
    return any(addr in net for net in networks)


def client_ip(request) -> str:
    """Best-effort client IP.

    X-Forwarded-For is honoured ONLY when the direct peer
    (request.client.host) belongs to TRUSTED_PROXIES. The chain is walked
    right-to-left, skipping trusted proxies; the first untrusted hop is the
    client. When the peer is not a trusted proxy — or no proxies are
    configured — X-Forwarded-For is ignored entirely and the peer address
    is used, so clients cannot spoof their rate-limit identity.
    """
    peer = request.client.host if request.client else "unknown"
    networks = settings.trusted_proxy_networks
    if not networks or not _ip_in_networks(peer, networks):
        return peer

    xff = request.headers.get("x-forwarded-for", "")
    hops = [h.strip() for h in xff.split(",") if h.strip()]
    if not hops:
        return peer
    for hop in reversed(hops):
        if not _ip_in_networks(hop, networks):
            return hop
    # Every hop is a trusted proxy: leftmost is the claimed original client.
    return hops[0]


# ------------------------------------------------------------- backends

# Advisory-lock key (arbitrary int64) serialising cleanup across workers.
_CLEANUP_LOCK_KEY = 424242
_CLEANUP_PROBABILITY = 0.01   # ~1% of hits attempt cleanup
_CLEANUP_BATCH = 500          # max rows deleted per cleanup run


def _cleanup_expired(db: Session, now: datetime, batch: int = _CLEANUP_BATCH) -> int:
    """Delete up to `batch` expired rate_limit rows.

    Guarded by a PostgreSQL advisory xact lock so only one worker cleans at
    a time; pg_try_ means contenders never wait. The lock is released when
    the surrounding transaction ends. Returns rows deleted (0 when another
    worker holds the lock or nothing expired).
    """
    got = db.execute(
        text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": _CLEANUP_LOCK_KEY}
    ).scalar()
    if not got:
        return 0
    res = db.execute(
        text(
            "DELETE FROM rate_limit WHERE key IN ("
            "  SELECT key FROM rate_limit"
            "  WHERE expires_at < :now"
            "  ORDER BY expires_at"
            "  LIMIT :n)"
        ),
        {"now": now, "n": batch},
    )
    return res.rowcount or 0


def _postgres_hit(
    db: Session, scope: str, subject_hash: str, limit: int, window: int
) -> int:
    """Increment the fixed-window counter; return the hit count."""
    now = _utcnow()
    window_start = datetime.fromtimestamp(
        int(now.timestamp()) // window * window, tz=timezone.utc
    ).replace(tzinfo=None)
    expires = window_start + timedelta(seconds=window * 2)
    key = f"{scope}:{subject_hash}"

    row = db.execute(
        text(
            """
            INSERT INTO rate_limit (key, window_start, hits, expires_at)
            VALUES (:key, :ws, 1, :exp)
            ON CONFLICT (key) DO UPDATE SET
                hits = CASE
                    WHEN rate_limit.window_start = :ws
                    THEN rate_limit.hits + 1 ELSE 1 END,
                window_start = CASE
                    WHEN rate_limit.window_start = :ws
                    THEN rate_limit.window_start ELSE :ws END,
                expires_at = :exp,
                atualizado_em = now()
            RETURNING hits
            """
        ),
        {"key": key, "ws": window_start, "exp": expires},
    ).scalar_one()

    # Opportunistic, bounded, single-worker cleanup (~1% of hits).
    if random.random() < _CLEANUP_PROBABILITY:
        deleted = _cleanup_expired(db, now)
        if deleted:
            logger.debug("rate_limit cleanup removed %d rows", deleted)
    return row


class _MemoryBackend:
    """Dev/test fallback only — NOT for production (per-worker, volatile)."""

    def __init__(self):
        self._buckets: dict[str, tuple[float, int]] = {}
        self._lock = threading.Lock()

    def hit(self, scope, subject_hash, limit, window) -> int:
        key = f"{scope}:{subject_hash}"
        now = time.time()
        with self._lock:
            ws, hits = self._buckets.get(key, (0.0, 0))
            if now - ws >= window:
                ws, hits = now, 0
            hits += 1
            self._buckets[key] = (ws, hits)
            return hits


_memory = _MemoryBackend()


def enforce(
    db: Session,
    *,
    scope: str,
    subject: str,
    limit: int,
    window_seconds: int,
) -> None:
    """Raise RateLimitExceeded when the subject exceeds the limit.

    No-op when RATE_LIMIT_ENABLED=false. Subjects are hashed before storage.
    """
    if not settings.RATE_LIMIT_ENABLED:
        return

    subject_hash = hash_subject(subject)
    if settings.RATE_LIMIT_BACKEND == "memory":
        hits = _memory.hit(scope, subject_hash, limit, window_seconds)
    else:
        hits = _postgres_hit(db, scope, subject_hash, limit, window_seconds)

    if hits > limit:
        raise RateLimitExceeded(window_seconds)
