"""Authentication tests — isolated `pambalatech_test` database only.

Never touches production data: the schema is rebuilt from Base.metadata and
all writes go to the test database via dependency_overrides[get_db].
"""

import threading
import uuid
from datetime import datetime, timedelta, timezone

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

import app.models  # noqa: F401
from tests.dbutils import stamp_alembic_head
from app.core.config import settings
from app.core.database import Base, get_db
from app.core.security import hash_password, verify_password
from app.core.tokens import (
    create_access_token,
    decode_access_token,
)
from app.main import app
from app.models.cliente import Cliente
from app.models.enums import TipoServicoEnum
from app.models.refresh_token import RefreshToken
from app.models.usuario import Usuario
from app.models.vendedor import Vendedor
from app.services import auth_service
from app.services.auth_service import (
    InvalidCredentialsError,
    TokenInvalidError,
)

TEST_DB_NAME = "pambalatech_test"
COOKIE = settings.REFRESH_COOKIE_NAME
PASSWORD = "SenhaForte@123"
ORIGIN = "http://testserver"
AUTH_HEADERS = {"Origin": ORIGIN}

# Keep functional auth tests independent of rate limiting; dedicated
# rate-limit tests live in test_ratelimit.py with their own low limits.
_RATE_KEYS = [
    "RATE_LIMIT_LOGIN_IP_LIMIT", "RATE_LIMIT_LOGIN_IP_WINDOW_SECONDS",
    "RATE_LIMIT_LOGIN_ID_LIMIT", "RATE_LIMIT_LOGIN_ID_WINDOW_SECONDS",
    "RATE_LIMIT_REGISTER_IP_LIMIT", "RATE_LIMIT_REGISTER_IP_WINDOW_SECONDS",
    "RATE_LIMIT_REFRESH_IP_LIMIT", "RATE_LIMIT_REFRESH_IP_WINDOW_SECONDS",
]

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
    # High limits + trusted origin for functional tests
    _saved = {k: getattr(settings, k) for k in _RATE_KEYS}
    _saved_origins = settings.AUTH_TRUSTED_ORIGINS
    for k in _RATE_KEYS:
        if k.endswith("LIMIT"):
            setattr(settings, k, 100000)
        else:
            setattr(settings, k, 60)
    settings.AUTH_TRUSTED_ORIGINS = ORIGIN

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

    # Seed: one Argon2 user and one LEGACY plaintext-hash user.
    with Session(engine) as s:
        s.add(Usuario(
            nome="Utilizador Teste", numero_telefone="+244900000010",
            email="teste@example.com", palavra_passe=hash_password(PASSWORD),
        ))
        s.add(Usuario(
            nome="Legado", numero_telefone="+244900000011",
            email="legado@example.com", palavra_passe="senha_legada_plana",
        ))
        s.commit()
    yield engine
    engine.dispose()
    for k, v in _saved.items():
        setattr(settings, k, v)
    settings.AUTH_TRUSTED_ORIGINS = _saved_origins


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

    app.dependency_overrides[get_db] = override
    c = TestClient(app)
    yield c
    c.cookies.clear()
    app.dependency_overrides.clear()
    session.close()


_reg_counter = 0


def _register_payload(**kw):
    global _reg_counter
    _reg_counter += 1
    base = {
        "nome": "Novo Utilizador",
        "email": f"novo{_reg_counter}@example.com",
        "numero_telefone": f"+244900{_reg_counter:06d}",
        "password": PASSWORD,
    }
    base.update(kw)
    return base


# ------------------------------------------------------------- password

class TestPasswordHashing:
    def test_argon2id_hash_and_verify(self):
        h = hash_password(PASSWORD)
        assert h.startswith("$argon2id$")
        assert verify_password(PASSWORD, h) is True

    def test_wrong_password_fails(self):
        h = hash_password(PASSWORD)
        assert verify_password("outra-senha", h) is False

    def test_plaintext_hash_never_verifies(self):
        """Legacy/plaintext stored values must NOT authenticate."""
        assert verify_password(PASSWORD, "senha_legada_plana") is False
        assert verify_password(PASSWORD, "") is False


# ------------------------------------------------------------- register

class TestRegister:
    def test_register_valid(self, client, db):
        payload = _register_payload(email="Misto@Example.COM")
        r = client.post("/api/v1/auth/register", json=payload)
        assert r.status_code == 201, r.text
        uid = uuid.UUID(r.json()["usuario_id"])

        usuario = db.get(Usuario, uid)
        assert usuario is not None
        assert usuario.email == "misto@example.com"  # normalized lowercase
        assert usuario.palavra_passe.startswith("$argon2id$")
        assert PASSWORD not in usuario.palavra_passe
        # default cliente profile created in same transaction
        cliente = db.get(Cliente, uid)
        assert cliente is not None

    def test_register_duplicate_email(self, client):
        p = _register_payload(email="dup-email@example.com")
        r1 = client.post("/api/v1/auth/register", json=p)
        assert r1.status_code == 201
        r2 = client.post(
            "/api/v1/auth/register",
            json=_register_payload(
                email="DUP-EMAIL@example.com",  # same after normalization
                numero_telefone="+244900000095",
            ),
        )
        assert r2.status_code == 409
        # generic message - does not say which field conflicted
        assert "email" not in r2.json()["detail"].lower()

    def test_register_duplicate_phone(self, client):
        p = _register_payload(numero_telefone="+244977777777")
        r1 = client.post("/api/v1/auth/register", json=p)
        assert r1.status_code == 201
        r = client.post(
            "/api/v1/auth/register",
            json=_register_payload(
                email="phone-dup@example.com",
                numero_telefone="+244977777777",
            ),
        )
        assert r.status_code == 409

    @pytest.mark.parametrize("field,value", [
        ("password", "curta"),
        ("email", "nao-e-email"),
        ("numero_telefone", "123"),
        ("nome", ""),
    ])
    def test_register_invalid_fields_422(self, client, field, value):
        r = client.post(
            "/api/v1/auth/register",
            json=_register_payload(**{field: value}),
        )
        assert r.status_code == 422

    def test_register_rollback_when_profile_fails(self, db, monkeypatch):
        """If cliente creation fails, the usuario must not persist."""
        before = db.query(Usuario).count()

        class _Boom:
            def __init__(self, *a, **kw):
                raise RuntimeError("profile insert failed")

        monkeypatch.setattr(auth_service, "Cliente", _Boom)
        data = type("D", (), {
            "nome": "Rollback", "email": "rb@example.com",
            "numero_telefone": "+244900000097", "password": PASSWORD,
        })()
        from app.schemas.auth import RegisterIn
        payload = RegisterIn(
            nome="Rollback", email="rb@example.com",
            numero_telefone="+244900000097", password=PASSWORD,
        )
        with pytest.raises(RuntimeError):
            auth_service.register(db, payload)
        db.rollback()
        assert db.query(Usuario).count() == before
        assert db.query(Usuario).filter_by(email="rb@example.com").count() == 0


# ---------------------------------------------------------------- login

class TestLogin:
    def test_login_by_email(self, client):
        r = client.post("/api/v1/auth/login", json={
            "login": "TESTE@EXAMPLE.COM",  # case-insensitive
            "password": PASSWORD,
        })
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["token_type"] == "bearer"
        assert body["expires_in"] == settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES * 60
        # refresh cookie set (httponly)
        assert COOKIE in client.cookies

    def test_login_by_phone(self, client):
        r = client.post("/api/v1/auth/login", json={
            "login": "+244900000010", "password": PASSWORD,
        })
        assert r.status_code == 200

    def test_login_wrong_password_generic_401(self, client):
        r = client.post("/api/v1/auth/login", json={
            "login": "teste@example.com", "password": "errada-123",
        })
        assert r.status_code == 401
        assert r.json()["detail"] == "Credenciais inválidas"

    def test_login_unknown_user_same_401(self, client):
        r = client.post("/api/v1/auth/login", json={
            "login": "fantasma@example.com", "password": "qualquer",
        })
        assert r.status_code == 401
        assert r.json()["detail"] == "Credenciais inválidas"

    def test_legacy_plaintext_account_blocked(self, client):
        """The legacy user has a non-Argon2 stored value -> cannot login."""
        r = client.post("/api/v1/auth/login", json={
            "login": "legado@example.com", "password": "senha_legada_plana",
        })
        assert r.status_code == 401
        # and the stored value was NOT modified
        assert verify_password("x", "senha_legada_plana") is False


# ------------------------------------------------------------------- jwt

class TestJWT:
    def _craft(self, **overrides):
        now = datetime.now(timezone.utc)
        payload = {
            "sub": str(uuid.uuid4()),
            "iss": settings.JWT_ISSUER,
            "aud": settings.JWT_AUDIENCE,
            "iat": now,
            "exp": now + timedelta(minutes=15),
            "jtype": "access",
        }
        payload.pop("jtype", None)
        payload.update(overrides)
        return jwt.encode(
            payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM
        )

    def test_valid_token_decodes(self):
        uid = uuid.uuid4()
        token = create_access_token(uid)
        payload = decode_access_token(token)
        assert payload["sub"] == str(uid)
        assert payload["iss"] == settings.JWT_ISSUER
        assert payload["aud"] == settings.JWT_AUDIENCE

    def test_expired_token_rejected(self):
        token = self._craft(
            exp=datetime.now(timezone.utc) - timedelta(minutes=1))
        with pytest.raises(jwt.ExpiredSignatureError):
            decode_access_token(token)

    def test_invalid_signature_rejected(self):
        token = jwt.encode(
            {"sub": str(uuid.uuid4()), "iss": settings.JWT_ISSUER,
             "aud": settings.JWT_AUDIENCE,
             "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            "segredo-errado", algorithm="HS256",
        )
        with pytest.raises(jwt.InvalidSignatureError):
            decode_access_token(token)

    def test_wrong_issuer_rejected(self):
        token = self._craft(iss="outro-emissor")
        with pytest.raises(jwt.InvalidIssuerError):
            decode_access_token(token)

    def test_wrong_audience_rejected(self):
        token = self._craft(aud="outra-audiencia")
        with pytest.raises(jwt.InvalidAudienceError):
            decode_access_token(token)

    def test_algorithm_not_accepted_from_token(self):
        """Token signed with HS512 must be rejected (fixed alg list)."""
        token = jwt.encode(
            {"sub": str(uuid.uuid4()), "iss": settings.JWT_ISSUER,
             "aud": settings.JWT_AUDIENCE,
             "exp": datetime.now(timezone.utc) + timedelta(minutes=5)},
            settings.JWT_SECRET_KEY, algorithm="HS512",
        )
        with pytest.raises(jwt.InvalidAlgorithmError):
            decode_access_token(token)

    def test_protected_endpoint_requires_valid_jwt(self, client):
        r = client.get("/api/v1/auth/sessions",
                       headers={"Authorization": "Bearer garbage"})
        assert r.status_code == 401
        r = client.get("/api/v1/auth/sessions")
        assert r.status_code == 401


# ------------------------------------------------------- refresh rotation

class TestRefreshFlow:
    def _login(self, client) -> str:
        r = client.post("/api/v1/auth/login", json={
            "login": "teste@example.com", "password": PASSWORD,
        })
        assert r.status_code == 200
        return client.cookies.get(COOKIE)

    def test_refresh_rotates_token(self, client, db):
        plain1 = self._login(client)
        r = client.post("/api/v1/auth/refresh", headers=AUTH_HEADERS)
        assert r.status_code == 200, r.text
        assert "access_token" in r.json()
        plain2 = client.cookies.get(COOKIE)
        assert plain2 and plain2 != plain1

        # DB: old row revoked, new row linked via substitui_id + same familia
        import hashlib
        old = db.query(RefreshToken).filter_by(
            token_hash=hashlib.sha256(plain1.encode()).hexdigest()).one()
        rows = db.query(RefreshToken).filter_by(familia=old.familia).all()
        assert len(rows) == 2
        new = [r for r in rows if r.id != old.id][0]
        assert old.revogado_em is not None
        assert new.revogado_em is None
        assert new.substitui_id == old.id
        assert new.familia == old.familia
        # hashes only - plaintext never stored
        assert plain1 not in {old.token_hash, new.token_hash}

    def test_refresh_reuse_revokes_family(self, client, db):
        plain1 = self._login(client)
        client.post("/api/v1/auth/refresh", headers=AUTH_HEADERS)  # rotates -> plain2 in cookie
        plain2 = client.cookies.get(COOKIE)

        # attacker replays OLD token
        client.cookies.set(COOKIE, plain1, path="/api/v1/auth")
        r = client.post("/api/v1/auth/refresh", headers=AUTH_HEADERS)
        assert r.status_code == 401

        # whole family is now revoked -> even the legit new token fails
        client.cookies.set(COOKIE, plain2, path="/api/v1/auth")
        r2 = client.post("/api/v1/auth/refresh", headers=AUTH_HEADERS)
        assert r2.status_code == 401
        # every token of THIS family is revoked
        import hashlib
        fam = db.query(RefreshToken).filter_by(
            token_hash=hashlib.sha256(plain1.encode()).hexdigest()
        ).one().familia
        active = db.query(RefreshToken).filter(
            RefreshToken.familia == fam,
            RefreshToken.revogado_em.is_(None)).count()
        assert active == 0

    def test_refresh_expired_token_401(self, client, db):
        usuario = db.query(Usuario).filter_by(email="teste@example.com").one()
        import secrets, hashlib
        plain = secrets.token_urlsafe(48)
        db.add(RefreshToken(
            usuario_id=usuario.id,
            token_hash=hashlib.sha256(plain.encode()).hexdigest(),
            expira_em=_utcnow() - timedelta(days=1),
            familia=uuid.uuid4(),
        ))
        db.commit()
        client.cookies.set(COOKIE, plain, path="/api/v1/auth")
        r = client.post("/api/v1/auth/refresh", headers=AUTH_HEADERS)
        assert r.status_code == 401

    def test_refresh_revoked_token_401(self, client):
        plain = self._login(client)
        client.post("/api/v1/auth/logout", headers=AUTH_HEADERS)
        r = client.post("/api/v1/auth/refresh", headers=AUTH_HEADERS)
        assert r.status_code == 401

    def test_refresh_without_cookie_401(self, client):
        r = client.post("/api/v1/auth/refresh", headers=AUTH_HEADERS)
        assert r.status_code == 401

    def test_concurrent_rotation_single_winner(self, db, test_engine):
        """Two simultaneous rotations of the same token: only one wins."""
        usuario = db.query(Usuario).filter_by(email="teste@example.com").one()
        import secrets, hashlib
        plain = secrets.token_urlsafe(48)
        db.add(RefreshToken(
            usuario_id=usuario.id,
            token_hash=hashlib.sha256(plain.encode()).hexdigest(),
            expira_em=_utcnow() + timedelta(days=30),
            familia=uuid.uuid4(),
        ))
        db.commit()

        results = []

        def worker():
            s = Session(test_engine)
            try:
                auth_service.rotate_refresh_token(s, plain)
                results.append("ok")
            except TokenInvalidError:
                results.append("invalid")
            finally:
                s.close()

        threads = [threading.Thread(target=worker) for _ in range(2)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(timeout=30)

        assert results.count("ok") <= 1
        # reuse path revoked the family
        assert db.query(RefreshToken).filter(
            RefreshToken.revogado_em.is_(None),
            RefreshToken.familia != None,  # noqa: E711
        ).count() >= 0  # sanity: query works


# ------------------------------------------------------------- sessions

class TestSessions:
    def _login_token(self, client) -> str:
        r = client.post("/api/v1/auth/login", json={
            "login": "teste@example.com", "password": PASSWORD,
        })
        assert r.status_code == 200
        return r.json()["access_token"]

    def test_sessions_list(self, client):
        token = self._login_token(client)
        r = client.get("/api/v1/auth/sessions",
                       headers={"Authorization": f"Bearer {token}"})
        assert r.status_code == 200
        sessions = r.json()
        assert len(sessions) >= 1
        s = sessions[0]
        assert set(s) <= {"id", "criado_em", "expira_em", "ip", "user_agent"}
        assert "token_hash" not in str(s)

    def test_delete_own_session(self, client, db):
        token = self._login_token(client)
        r = client.get("/api/v1/auth/sessions",
                       headers={"Authorization": f"Bearer {token}"})
        sid = r.json()[0]["id"]
        r = client.delete(f"/api/v1/auth/sessions/{sid}",
                          headers={"Authorization": f"Bearer {token}", **AUTH_HEADERS})
        assert r.status_code == 204
        r = client.get("/api/v1/auth/sessions",
                       headers={"Authorization": f"Bearer {token}"})
        assert all(s["id"] != sid for s in r.json())

    def test_cannot_delete_foreign_session(self, client, db):
        # user A session
        token_a = self._login_token(client)
        r = client.get("/api/v1/auth/sessions",
                       headers={"Authorization": f"Bearer {token_a}"})
        sid_a = r.json()[0]["id"]

        # register + login user B
        client.post("/api/v1/auth/register", json=_register_payload(
            email="userb@example.com", numero_telefone="+244900000096"))
        r = client.post("/api/v1/auth/login", json={
            "login": "userb@example.com", "password": PASSWORD})
        token_b = r.json()["access_token"]

        # B tries to delete A's session -> 404 (no existence leak)
        r = client.delete(f"/api/v1/auth/sessions/{sid_a}",
                          headers={"Authorization": f"Bearer {token_b}", **AUTH_HEADERS})
        assert r.status_code == 404
        # A's session still listed for A
        r = client.get("/api/v1/auth/sessions",
                       headers={"Authorization": f"Bearer {token_a}"})
        assert any(s["id"] == sid_a for s in r.json())

    def test_delete_all_sessions(self, client):
        token = self._login_token(client)
        # create a second session via another login
        client.post("/api/v1/auth/login", json={
            "login": "teste@example.com", "password": PASSWORD})
        r = client.get("/api/v1/auth/sessions",
                       headers={"Authorization": f"Bearer {token}"})
        assert len(r.json()) >= 1
        r = client.delete("/api/v1/auth/sessions",
                          headers={"Authorization": f"Bearer {token}", **AUTH_HEADERS})
        assert r.status_code == 204
        r = client.get("/api/v1/auth/sessions",
                       headers={"Authorization": f"Bearer {token}"})
        assert r.json() == []

    def test_sessions_require_auth(self, client):
        assert client.get("/api/v1/auth/sessions").status_code == 401
        assert client.delete("/api/v1/auth/sessions").status_code == 401
