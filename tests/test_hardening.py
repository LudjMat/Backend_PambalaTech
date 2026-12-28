"""Hardening tests: rate limiting, CSRF trusted origins, cookie flags.

Isolated `pambalatech_test` database; monkeypatched settings keep limits
deterministic. No production writes.
"""

import hashlib
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from tests.dbutils import stamp_alembic_head
from app.core import ratelimit
from app.core.config import Settings, settings
from app.core.database import Base, get_db
from app.core.security import hash_password
from app.main import app
from app.models.usuario import Usuario

TEST_DB_NAME = "pambalatech_test"
COOKIE = settings.REFRESH_COOKIE_NAME
PASSWORD = "SenhaForte@123"
TRUSTED = "http://testserver,http://app.exemplo.ao"

ENUM_DEFS = {
    "estado_pedido_enum": [
        "PENDENTE", "PAGO", "EM_PREPARACAO", "ENVIADO", "ENTREGUE", "CANCELADO",
    ],
    "forma_pagamento_enum": [
        "MULTICAIXA_EXPRESS", "TRANSFERENCIA_BANCARIA",
        "REFERENCIA_MULTICAIXA", "DINHEIRO",
    ],
    "nivel_acesso_enum": ["MODERADOR", "ADMIN", "SUPER_ADMIN"],
    "tipo_servico_enum": ["VENDA_DIRETA", "LEILAO", "VENDA_E_LEILAO"],
}


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


@pytest.fixture(scope="module")
def test_engine():
    admin_engine = create_engine(
        make_url(settings.DATABASE_URL).set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    with admin_engine.connect() as conn:
        exists = conn.execute(
            text("select 1 from pg_database where datname=:n"),
            {"n": TEST_DB_NAME},
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    admin_engine.dispose()

    engine = create_engine(
        make_url(settings.DATABASE_URL).set(database=TEST_DB_NAME)
    )
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        conn.commit()
    with engine.begin() as conn:
        for name, labels in ENUM_DEFS.items():
            labels_sql = ", ".join(f"'{l}'" for l in labels)
            conn.execute(text(f"CREATE TYPE public.{name} AS ENUM ({labels_sql})"))
    Base.metadata.create_all(engine)
    stamp_alembic_head(
        make_url(settings.DATABASE_URL)
        .set(database=TEST_DB_NAME)
        .render_as_string(hide_password=False)
    )

    with Session(engine) as s:
        s.add(Usuario(
            nome="RL User", numero_telefone="+244900000020",
            email="rl@example.com", palavra_passe=hash_password(PASSWORD),
        ))
        s.commit()
    yield engine
    engine.dispose()


@pytest.fixture()
def db(test_engine):
    session = Session(test_engine)
    yield session
    session.close()


@pytest.fixture()
def client(test_engine):
    session = Session(test_engine)

    def override():
        yield session

    saved_rl = settings.RATE_LIMIT_ENABLED
    saved_origins = settings.AUTH_TRUSTED_ORIGINS
    saved_limits = {
        k: getattr(settings, k) for k in dir(settings)
        if k.startswith("RATE_LIMIT_") and k.endswith("_LIMIT")
    }
    settings.RATE_LIMIT_ENABLED = True
    settings.AUTH_TRUSTED_ORIGINS = TRUSTED
    for k in saved_limits:
        setattr(settings, k, 100000)  # tests set their own low limits
    app.dependency_overrides[get_db] = override
    c = TestClient(app)
    yield c
    c.cookies.clear()
    app.dependency_overrides.clear()
    settings.RATE_LIMIT_ENABLED = saved_rl
    settings.AUTH_TRUSTED_ORIGINS = saved_origins
    for k, v in saved_limits.items():
        setattr(settings, k, v)
    session.close()


def _login(client, login="rl@example.com", password=PASSWORD):
    return client.post("/api/v1/auth/login",
                       json={"login": login, "password": password})


# ---------------------------------------------------------- rate limits

class TestRateLimitLogin:
    def test_login_ip_limit_429(self, client, monkeypatch):
        monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_IP_LIMIT", 3)
        monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_IP_WINDOW_SECONDS", 600)
        monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_ID_LIMIT", 1000)
        for _ in range(3):
            assert _login(client).status_code in (200, 401)
        r = _login(client)
        assert r.status_code == 429
        assert "retry-after" in {k.lower() for k in r.headers}

    def test_login_identifier_limit_429(self, client, monkeypatch):
        """Identifier bucket is independent: same id hits its own limit."""
        monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_IP_LIMIT", 1000)
        monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_ID_LIMIT", 2)
        monkeypatch.setattr(settings, "RATE_LIMIT_LOGIN_ID_WINDOW_SECONDS", 600)
        assert _login(client, "id-unico-1@example.com", "x").status_code == 401
        assert _login(client, "id-unico-1@example.com", "x").status_code == 401
        r = _login(client, "id-unico-1@example.com", "x")
        assert r.status_code == 429
        # different identifier unaffected
        assert _login(client, "id-unico-2@example.com", "x").status_code == 401

    def test_identifier_normalization(self):
        """Email and phone forms of the same login share the bucket via
        normalized subject hashing (unit level)."""
        h1 = ratelimit.hash_subject("user@example.com")
        h2 = ratelimit.hash_subject("USER@EXAMPLE.COM")
        # normalize happens in router (strip().lower()) before hashing
        assert h1 != h2  # hashing is raw; normalization is caller's job
        assert ratelimit.hash_subject(" user@example.com ".strip().lower()) == h1

    def test_register_ip_limit_429(self, client, monkeypatch):
        monkeypatch.setattr(settings, "RATE_LIMIT_REGISTER_IP_LIMIT", 2)
        monkeypatch.setattr(settings, "RATE_LIMIT_REGISTER_IP_WINDOW_SECONDS", 3600)
        payload = {
            "nome": "RL Reg", "email": "rlreg1@example.com",
            "numero_telefone": "+244900000030", "password": PASSWORD,
        }
        assert client.post("/api/v1/auth/register", json=payload).status_code == 201
        payload["email"] = "rlreg2@example.com"
        payload["numero_telefone"] = "+244900000031"
        assert client.post("/api/v1/auth/register", json=payload).status_code == 201
        payload["email"] = "rlreg3@example.com"
        payload["numero_telefone"] = "+244900000032"
        r = client.post("/api/v1/auth/register", json=payload)
        assert r.status_code == 429

    def test_refresh_ip_limit_429(self, client, monkeypatch):
        monkeypatch.setattr(settings, "RATE_LIMIT_REFRESH_IP_LIMIT", 2)
        monkeypatch.setattr(settings, "RATE_LIMIT_REFRESH_IP_WINDOW_SECONDS", 600)
        assert _login(client).status_code == 200
        headers = {"Origin": "http://testserver"}
        r1 = client.post("/api/v1/auth/refresh", headers=headers)
        assert r1.status_code == 200
        r2 = client.post("/api/v1/auth/refresh", headers=headers)
        assert r2.status_code == 200
        r3 = client.post("/api/v1/auth/refresh", headers=headers)
        assert r3.status_code == 429

    def test_rate_limit_window_resets(self, db):
        """Fixed window: a stale window_start resets the counter to 1."""
        scope, subj = "unit_test", "subject-x"
        key = f"{scope}:{ratelimit.hash_subject(subj)}"
        db.execute(text("DELETE FROM rate_limit WHERE key = :k"), {"k": key})
        # seed an expired-window row with hits already over the limit
        stale = _utcnow() - timedelta(seconds=3600)
        db.execute(
            text(
                "INSERT INTO rate_limit (key, window_start, hits, expires_at)"
                " VALUES (:k, :ws, 99, :exp)"
            ),
            {"k": key, "ws": stale, "exp": _utcnow() + timedelta(seconds=60)},
        )
        db.commit()
        # new fixed window -> counter restarts at 1, not 100
        ratelimit.enforce(db, scope=scope, subject=subj, limit=2,
                          window_seconds=60)
        ratelimit.enforce(db, scope=scope, subject=subj, limit=2,
                          window_seconds=60)
        with pytest.raises(ratelimit.RateLimitExceeded):
            ratelimit.enforce(db, scope=scope, subject=subj, limit=2,
                              window_seconds=60)

    def test_memory_backend_isolation(self):
        """Memory backend keeps independent buckets per scope+subject."""
        mem = ratelimit._MemoryBackend()
        assert mem.hit("a", "x", 1, 60) == 1
        assert mem.hit("a", "x", 1, 60) == 2
        assert mem.hit("b", "x", 1, 60) == 1   # different scope
        assert mem.hit("a", "y", 1, 60) == 1   # different subject


# ---------------------------------------------------------- CSRF origins

class TestTrustedOrigins:
    def _refresh(self, client, headers=None):
        return client.post("/api/v1/auth/refresh", headers=headers or {})

    def test_origin_trusted_passes_origin_check(self, client):
        # no cookie -> passes verify_origin, fails later with 401
        r = self._refresh(client, headers={"Origin": "http://app.exemplo.ao"})
        assert r.status_code == 401

    def test_origin_untrusted_403(self, client):
        r = self._refresh(client, headers={"Origin": "https://evil.example.com"})
        assert r.status_code == 403

    def test_origin_missing_and_no_referer_403(self, client):
        r = self._refresh(client)
        assert r.status_code == 403

    def test_referer_trusted_accepted(self, client):
        r = self._refresh(
            client, headers={"Referer": "http://app.exemplo.ao/dashboard"})
        assert r.status_code == 401  # origin ok, no cookie

    def test_referer_untrusted_403(self, client):
        r = self._refresh(
            client, headers={"Referer": "https://evil.example.com/x"})
        assert r.status_code == 403

    def test_forwarded_headers_cannot_spoof(self, client):
        """X-Forwarded-* must not influence the origin decision."""
        r = self._refresh(client, headers={
            "Origin": "https://evil.example.com",
            "X-Forwarded-Host": "app.exemplo.ao",
            "X-Forwarded-Proto": "https",
            "X-Forwarded-For": "127.0.0.1",
        })
        assert r.status_code == 403

    def test_empty_trusted_origins_denies_everything(self, client, monkeypatch):
        monkeypatch.setattr(settings, "AUTH_TRUSTED_ORIGINS", "")
        r = self._refresh(client, headers={"Origin": "http://testserver"})
        assert r.status_code == 403

    def test_wildcard_rejected_in_production(self):
        with pytest.raises(Exception):
            Settings(
                _env_file=None, APP_ENV="production",
                AUTH_TRUSTED_ORIGINS="*",
                DATABASE_URL="postgresql://x",
            )

    def test_wildcard_allowed_outside_production(self):
        s = Settings(
            _env_file=None, APP_ENV="development",
            AUTH_TRUSTED_ORIGINS="*", DATABASE_URL="postgresql://x",
        )
        assert s.trusted_origins == ["*"]


# ------------------------------------------------------------- cookies

class TestCookieFlags:
    def _login_and_get_set_cookie(self, client, monkeypatch):
        r = client.post("/api/v1/auth/login", json={
            "login": "rl@example.com", "password": PASSWORD})
        assert r.status_code == 200
        return r.headers.get("set-cookie", "")

    def test_cookie_flags_development(self, client, monkeypatch):
        monkeypatch.setattr(settings, "APP_ENV", "development")
        sc = self._login_and_get_set_cookie(client, monkeypatch)
        assert "httponly" in sc.lower()
        assert "samesite=lax" in sc.lower()
        assert "path=/api/v1/auth" in sc.lower()
        # Secure absent in development (no HTTPS)
        assert "secure" not in sc.lower().replace("samesite", "")

    def test_cookie_secure_in_production(self, client, monkeypatch):
        monkeypatch.setattr(settings, "APP_ENV", "production")
        sc = self._login_and_get_set_cookie(client, monkeypatch)
        assert "secure" in sc.lower()
        assert "httponly" in sc.lower()
        assert "samesite=lax" in sc.lower()

    def test_secure_cannot_be_disabled_in_production(self):
        """refresh_cookie_secure derives from APP_ENV only - no override."""
        s = Settings(
            _env_file=None, APP_ENV="production", DATABASE_URL="postgresql://x")
        assert s.refresh_cookie_secure is True


# ------------------------------------------------------- trusted proxies

from types import SimpleNamespace  # noqa: E402


def _fake_request(peer: str, xff: str | None = None):
    headers = {}
    if xff is not None:
        headers["x-forwarded-for"] = xff
    return SimpleNamespace(
        client=SimpleNamespace(host=peer), headers=headers)


class TestTrustedProxies:
    def test_trusted_proxy_recovers_client_ip(self, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", "10.0.0.1")
        req = _fake_request("10.0.0.1", "203.0.113.9, 10.0.0.1")
        assert ratelimit.client_ip(req) == "203.0.113.9"

    def test_untrusted_peer_ignores_forged_xff(self, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", "10.0.0.1")
        req = _fake_request("198.51.100.66", "1.2.3.4")
        assert ratelimit.client_ip(req) == "198.51.100.66"

    def test_no_trusted_proxies_configured_ignores_xff(self, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", "")
        req = _fake_request("10.0.0.1", "203.0.113.9")
        assert ratelimit.client_ip(req) == "10.0.0.1"

    def test_multi_proxy_chain(self, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", "10.0.0.0/8")
        # client -> proxy1(10.1.1.1) -> proxy2(10.2.3.4) -> app
        req = _fake_request("10.2.3.4", "198.51.100.7, 10.1.1.1")
        assert ratelimit.client_ip(req) == "198.51.100.7"

    def test_chain_stops_at_first_untrusted_hop(self, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", "10.0.0.0/8")
        # attacker-controlled leftmost entries are still returned as the
        # claimed client - but only the hop the trusted proxy saw matters
        req = _fake_request("10.2.3.4", "9.9.9.9, 8.8.8.8, 10.1.1.1")
        assert ratelimit.client_ip(req) == "8.8.8.8"

    def test_cidr_ipv4(self, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", "192.168.0.0/16")
        req = _fake_request("192.168.1.50", "203.0.113.9")
        assert ratelimit.client_ip(req) == "203.0.113.9"
        req2 = _fake_request("192.167.1.50", "203.0.113.9")
        assert ratelimit.client_ip(req2) == "192.167.1.50"

    def test_ipv6_proxy_and_client(self, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", "fd00::/8")
        req = _fake_request("fd00::1", "2001:4860:4860::8888, fd00::2")
        assert ratelimit.client_ip(req) == "2001:4860:4860::8888"

    def test_all_hops_trusted_returns_leftmost(self, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", "10.0.0.0/8")
        req = _fake_request("10.9.9.9", "10.1.1.1, 10.2.2.2")
        assert ratelimit.client_ip(req) == "10.1.1.1"

    def test_missing_xff_returns_peer(self, monkeypatch):
        monkeypatch.setattr(settings, "TRUSTED_PROXIES", "10.0.0.1")
        assert ratelimit.client_ip(_fake_request("10.0.0.1")) == "10.0.0.1"

    def test_invalid_trusted_proxies_rejected(self):
        with pytest.raises(Exception):
            Settings(
                _env_file=None, TRUSTED_PROXIES="999.999.0.1",
                DATABASE_URL="postgresql://x")
        with pytest.raises(Exception):
            Settings(
                _env_file=None, TRUSTED_PROXIES="10.0.0.1,bogus",
                DATABASE_URL="postgresql://x")

    def test_valid_trusted_proxies_accepted(self):
        s = Settings(
            _env_file=None,
            TRUSTED_PROXIES="10.0.0.1, 192.168.0.0/16, fd00::/8",
            DATABASE_URL="postgresql://x")
        assert len(s.trusted_proxy_networks) == 3


# --------------------------------------------------- rate_limit cleanup

def _seed_rate_limit(db, prefix: str, n: int, expired: bool):
    now = _utcnow()
    exp = now - timedelta(hours=1) if expired else now + timedelta(hours=1)
    ws = now - timedelta(hours=2) if expired else now
    for i in range(n):
        db.execute(
            text(
                "INSERT INTO rate_limit (key, window_start, hits, expires_at)"
                " VALUES (:k, :ws, 1, :exp)"
            ),
            {"k": f"{prefix}:{i}", "ws": ws, "exp": exp})
    db.commit()


def _count(db, prefix: str) -> int:
    return db.execute(
        text("SELECT count(*) FROM rate_limit WHERE key LIKE :p"),
        {"p": f"{prefix}:%"}).scalar_one()


class TestRateLimitCleanup:
    def test_cleanup_deletes_only_expired(self, db):
        _seed_rate_limit(db, "cln_a", 3, expired=True)
        _seed_rate_limit(db, "cln_b", 2, expired=False)
        deleted = ratelimit._cleanup_expired(db, _utcnow())
        assert deleted >= 3
        assert _count(db, "cln_a") == 0
        assert _count(db, "cln_b") == 2

    def test_cleanup_respects_batch_limit(self, db):
        _seed_rate_limit(db, "cln_c", 5, expired=True)

        def expired_count():
            return db.execute(
                text("SELECT count(*) FROM rate_limit WHERE expires_at < :n"),
                {"n": _utcnow()}).scalar_one()

        before = expired_count()
        deleted = ratelimit._cleanup_expired(db, _utcnow(), batch=2)
        assert deleted == 2
        assert expired_count() == before - 2
        # repeated bounded runs drain the rest (other expired rows may
        # exist from earlier tests, so assert on the prefix, not totals)
        for _ in range(3):
            ratelimit._cleanup_expired(db, _utcnow(), batch=10)
        assert _count(db, "cln_c") == 0

    def test_cleanup_advisory_lock_blocks_second_worker(self, db, test_engine):
        _seed_rate_limit(db, "cln_d", 2, expired=True)
        other = Session(test_engine)
        try:
            # worker A holds the advisory xact lock
            got = other.execute(
                text("SELECT pg_try_advisory_xact_lock(:k)"),
                {"k": ratelimit._CLEANUP_LOCK_KEY}).scalar()
            assert got is True
            # worker B cannot clean while A holds the lock
            deleted = ratelimit._cleanup_expired(db, _utcnow())
            assert deleted == 0
            assert _count(db, "cln_d") == 2
        finally:
            other.rollback()  # releases xact lock
            other.close()
        # after release, cleanup proceeds
        assert ratelimit._cleanup_expired(db, _utcnow()) >= 2
        assert _count(db, "cln_d") == 0

    def test_rate_limiting_unaffected_during_cleanup(self, db, test_engine):
        """enforce() keeps working while another worker holds the lock."""
        other = Session(test_engine)
        try:
            other.execute(
                text("SELECT pg_try_advisory_xact_lock(:k)"),
                {"k": ratelimit._CLEANUP_LOCK_KEY}).scalar()
            # cleanup is a no-op for the contender...
            assert ratelimit._cleanup_expired(db, _utcnow()) == 0
            # ...but rate limiting still increments normally
            ratelimit.enforce(db, scope="cln_scope", subject="s1",
                              limit=5, window_seconds=60)
            ratelimit.enforce(db, scope="cln_scope", subject="s1",
                              limit=5, window_seconds=60)
            row = db.execute(
                text("SELECT hits FROM rate_limit WHERE key = :k"),
                {"k": f"cln_scope:{ratelimit.hash_subject('s1')}"}
            ).scalar_one()
            assert row == 2
        finally:
            other.rollback()
            other.close()

    def test_cleanup_via_postgres_hit_still_limits(self, db):
        """End-to-end: enforce raises after limit even with cleanup active."""
        for _ in range(2):
            ratelimit.enforce(db, scope="cln_e2e", subject="s2",
                              limit=2, window_seconds=60)
        with pytest.raises(ratelimit.RateLimitExceeded):
            ratelimit.enforce(db, scope="cln_e2e", subject="s2",
                              limit=2, window_seconds=60)
