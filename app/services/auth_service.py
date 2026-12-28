"""Business logic for authentication and session (refresh token) management.

Security invariants enforced here:
- Passwords are Argon2id-hashed; plaintext is NEVER stored or accepted.
- Refresh tokens are opaque random strings; only their SHA-256 hash is
  persisted. Tokens are single-use and rotate on every refresh.
- Reuse of a rotated/revoked token revokes the whole token family.
"""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password, verify_password
from app.models.cliente import Cliente
from app.models.refresh_token import RefreshToken
from app.models.usuario import Usuario
from app.repositories import refresh_token as rt_repo
from app.repositories import usuario as usuario_repo
from app.schemas.auth import LoginIn, RegisterIn


class AuthError(Exception):
    """Base auth error -> mapped to HTTP by the router."""

    status_code = 400
    detail = "Erro de autenticação"


class InvalidCredentialsError(AuthError):
    status_code = 401
    detail = "Credenciais inválidas"


class TokenInvalidError(AuthError):
    status_code = 401
    detail = "Token inválido ou expirado"


class ConflictError(AuthError):
    status_code = 409
    detail = "Dados de registo já utilizados"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _generate_refresh_token() -> str:
    return secrets.token_urlsafe(48)


# ---------------------------------------------------------------- register

def register(db: Session, data: RegisterIn) -> Usuario:
    email = data.email.strip().lower()
    if usuario_repo.email_exists(db, email) or usuario_repo.phone_exists(
        db, data.numero_telefone
    ):
        raise ConflictError()

    usuario = Usuario(
        nome=data.nome.strip(),
        email=email,
        numero_telefone=data.numero_telefone,
        palavra_passe=hash_password(data.password),
    )
    db.add(usuario)
    db.flush()  # obtain usuario.id

    # Every registrant gets the default `cliente` profile in the SAME
    # transaction. Admin is never assignable here; vendedor uses its own flow.
    db.add(Cliente(usuario_id=usuario.id))
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError()
    return usuario


# ------------------------------------------------------------------ login

def authenticate(db: Session, data: LoginIn) -> Usuario:
    usuario = usuario_repo.find_by_email_or_phone(db, data.login)
    # Generic failure: never reveal whether the account exists.
    if usuario is None or not verify_password(
        data.password, usuario.palavra_passe
    ):
        raise InvalidCredentialsError()
    return usuario


# ------------------------------------------------------- refresh tokens

def issue_refresh_token(
    db: Session,
    usuario_id: uuid.UUID,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
    familia: uuid.UUID | None = None,
    substitui_id: uuid.UUID | None = None,
) -> tuple[str, RefreshToken]:
    """Create a new opaque refresh token; returns (plain_token, row)."""
    plain = _generate_refresh_token()
    now = _utcnow()
    row = RefreshToken(
        usuario_id=usuario_id,
        token_hash=_hash_token(plain),
        expira_em=now + timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS),
        familia=familia or uuid.uuid4(),
        substitui_id=substitui_id,
        ip=ip,
        user_agent=user_agent,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return plain, row


def rotate_refresh_token(
    db: Session,
    plain_token: str,
    *,
    ip: str | None = None,
    user_agent: str | None = None,
) -> tuple[str, RefreshToken]:
    """Rotate a refresh token atomically.

    - Unknown hash            -> TokenInvalidError
    - Already revoked (reuse) -> revoke WHOLE family + TokenInvalidError
    - Expired                 -> TokenInvalidError
    - Valid                   -> revoke old row, issue new in same family
    """
    now = _utcnow()
    row = rt_repo.get_by_token_hash_for_update(db, _hash_token(plain_token))

    if row is None:
        raise TokenInvalidError()

    if row.revogado_em is not None:
        # Reuse of a rotated token: assume theft -> kill the family.
        rt_repo.revoke_family(db, row.familia, now)
        db.commit()
        raise TokenInvalidError()

    if row.expira_em <= now:
        db.commit()  # release the row lock; nothing else to change
        raise TokenInvalidError()

    row.revogado_em = now
    db.flush()

    plain, new_row = issue_refresh_token(
        db,
        row.usuario_id,
        ip=ip,
        user_agent=user_agent,
        familia=row.familia,
        substitui_id=row.id,
    )
    return plain, new_row


def revoke_refresh_token(db: Session, plain_token: str) -> None:
    """Logout: revoke the presented token (idempotent)."""
    row = rt_repo.get_by_token_hash_for_update(db, _hash_token(plain_token))
    if row is not None and row.revogado_em is None:
        row.revogado_em = _utcnow()
        db.commit()


def list_sessions(db: Session, usuario_id: uuid.UUID) -> list[RefreshToken]:
    return rt_repo.list_active_for_user(db, usuario_id, _utcnow())


def revoke_all_sessions(db: Session, usuario_id: uuid.UUID) -> int:
    """Revoke ALL sessions of a user (e.g. 'sign out everywhere')."""
    count = rt_repo.revoke_all_for_user(db, usuario_id, _utcnow())
    db.commit()
    return count


def revoke_session(
    db: Session, usuario_id: uuid.UUID, session_id: uuid.UUID
) -> bool:
    """Revoke one session owned by the user. False if not found/foreign."""
    row = rt_repo.get_by_id(db, session_id)
    if row is None or row.usuario_id != usuario_id or row.revogado_em is not None:
        return False
    row.revogado_em = _utcnow()
    db.commit()
    return True
