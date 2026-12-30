"""Business logic for verification/recovery codes (`codigo` table).

Security invariants:
- Plaintext codes are NEVER stored — only the HMAC-SHA256 digest
  (app.utils.codigo, keyed by CODE_HASH_SECRET_KEY).
- Lookups are always scoped by (hash, proposito); rows with
  proposito=NULL (legacy) can never validate.
- At most ONE usable code per (usuario, proposito): issuing a new code
  revokes the previous usable ones. Issuance takes a FOR UPDATE lock on
  the usuario row, so concurrent requests serialize even when no code
  exists yet.
- A code is usable only when estado=true, usado_em IS NULL and
  data_expiracao > now() (naive UTC — the column is
  `timestamp without time zone`). Consumption sets usado_em (timestamptz)
  and estado=False in the SAME transaction as any follow-up change
  (email_verificado_em / palavra_passe / session revocation).
- Public error details never reveal whether a code expired, was used or
  belongs to another account.
"""

import secrets
import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models.codigo import Codigo
from app.models.usuario import Usuario
from app.repositories import codigo as codigo_repo
from app.repositories import refresh_token as rt_repo
from app.repositories import usuario as usuario_repo
from app.utils.codigo import hash_codigo

PURPOSE_EMAIL_VERIFICATION = "EMAIL_VERIFICATION"
PURPOSE_PASSWORD_RESET = "PASSWORD_RESET"
PURPOSE_PHONE_VERIFICATION = "PHONE_VERIFICATION"

_VALID_PURPOSES = {
    PURPOSE_EMAIL_VERIFICATION,
    PURPOSE_PASSWORD_RESET,
    PURPOSE_PHONE_VERIFICATION,
}

_TTL_BY_PURPOSE = {
    PURPOSE_EMAIL_VERIFICATION: "CODE_VERIFICATION_EMAIL_TTL_SECONDS",
    PURPOSE_PASSWORD_RESET: "CODE_PASSWORD_RESET_TTL_SECONDS",
    PURPOSE_PHONE_VERIFICATION: "CODE_PHONE_VERIFICATION_TTL_SECONDS",
}

# Generic public detail — never distinguish expired/used/wrong-account.
PUBLIC_CODE_ERROR = "Código inválido ou expirado"


class CodigoError(Exception):
    """Base code error -> mapped to HTTP by the router (all 400)."""

    status_code = 400
    detail = PUBLIC_CODE_ERROR


class CodigoExpiradoError(CodigoError):
    detail = "Código expirado"


class CodigoJaUtilizadoError(CodigoError):
    detail = "Código já utilizado"


def _utcnow() -> datetime:
    """Naive UTC — matches `data_expiracao` (timestamp without time zone)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def _ttl_seconds(proposito: str) -> int:
    return int(getattr(settings, _TTL_BY_PURPOSE[proposito]))


# ------------------------------------------------------------------ create

def generate_code() -> str:
    """Cryptographically random code.

    CODE_ENTROPY_BYTES is the entropy in BYTES; token_urlsafe encodes it
    to ~43 urlsafe chars for the default 32 bytes.
    """
    return secrets.token_urlsafe(settings.CODE_ENTROPY_BYTES)


def create_code(
    db: Session,
    usuario_id: uuid.UUID,
    proposito: str,
) -> tuple[str, Codigo]:
    """Issue a new code for (usuario, proposito); returns (plain, row).

    The usuario row is locked FOR UPDATE first, so two concurrent issues
    for the same user+purpose serialize: the second sees the first's
    committed state after the lock is released. Revocation of previous
    usable codes, creation of the new row and the commit are a single
    transaction — never two usable codes, never a lost update.
    """
    if proposito not in _VALID_PURPOSES:
        raise ValueError(f"proposito inválido: {proposito!r}")

    locked = usuario_repo.get_by_id_for_update(db, usuario_id)
    if locked is None:
        raise ValueError(f"utilizador inexistente: {usuario_id}")

    codigo_repo.revoke_usable(db, usuario_id, proposito)

    # Bind the code to the address it will actually be sent to. Only
    # email-based purposes carry a destination; PHONE_VERIFICATION (future
    # SMS) stays NULL for now.
    email_destino = (
        locked.email.strip().lower()
        if proposito in (PURPOSE_EMAIL_VERIFICATION, PURPOSE_PASSWORD_RESET)
        else None
    )

    plain = generate_code()
    now = _utcnow()
    row = codigo_repo.create(
        db,
        usuario_id=usuario_id,
        codigo_hash=hash_codigo(plain),
        data_expiracao=now + timedelta(seconds=_ttl_seconds(proposito)),
        proposito=proposito,
        email_destino=email_destino,
    )
    db.commit()
    db.refresh(row)
    return plain, row


# ---------------------------------------------------------------- validate

def _lock_and_check(db: Session, plain_code: str, proposito: str) -> Codigo:
    """Lock the code row and run all validity checks. Does NOT consume.

    The caller decides what to do after validation and commits once, so
    consumption + side effects (email flag, password, session revocation)
    are atomic.
    """
    if proposito not in _VALID_PURPOSES:
        raise ValueError(f"proposito inválido: {proposito!r}")

    row = codigo_repo.find_by_hash_for_update(
        db, hash_codigo(plain_code), proposito
    )
    if row is None:
        raise CodigoError()

    # `usado_em` is the unambiguous consumption marker; `estado=false`
    # covers both revoked and consumed rows.
    if row.usado_em is not None or not row.estado:
        raise CodigoJaUtilizadoError()
    if row.data_expiracao <= _utcnow():
        raise CodigoExpiradoError()
    return row


def _consume(db: Session, row: Codigo) -> None:
    """Mark the locked row as used (flush only — caller commits)."""
    codigo_repo.mark_as_used(db, row, datetime.now(timezone.utc))


def validate_code(
    db: Session, plain_code: str, proposito: str
) -> Codigo:
    """Validate and consume a code in a single transaction.

    Touches ONLY the codigo row — no usuario lock is needed, so it cannot
    deadlock with issuance (which locks usuario -> codigo).
    """
    row = _lock_and_check(db, plain_code, proposito)
    _consume(db, row)
    db.commit()
    return row


def _lock_user_then_code(
    db: Session, plain_code: str, proposito: str
) -> tuple[Usuario, Codigo]:
    """Acquire locks in the canonical order: USUARIO -> CODIGO.

    1. Peek the code WITHOUT a lock only to learn usuario_id (immutable,
       but the row itself is re-fetched and fully revalidated later).
    2. Lock the usuario row FOR UPDATE.
    3. Re-fetch and lock the codigo row FOR UPDATE and re-run ALL checks.

    This matches create_code (usuario -> codigo UPDATE/INSERT), so
    issuance and confirmation can never deadlock against each other.
    """
    if proposito not in _VALID_PURPOSES:
        raise ValueError(f"proposito inválido: {proposito!r}")

    peek = codigo_repo.find_by_hash(db, hash_codigo(plain_code), proposito)
    if peek is None:
        raise CodigoError()

    usuario = usuario_repo.get_by_id_for_update(db, peek.usuario_id)
    if usuario is None:
        raise CodigoError()

    row = codigo_repo.find_by_hash_for_update(
        db, hash_codigo(plain_code), proposito
    )
    # Revalidate EVERYTHING on the locked row: the peek is stale by
    # definition, and the code may have been consumed/revoked meanwhile.
    if (
        row is None
        or row.id_codigo != peek.id_codigo
        or row.usuario_id != usuario.id
    ):
        raise CodigoError()
    if row.usado_em is not None or not row.estado:
        raise CodigoJaUtilizadoError()
    if row.data_expiracao <= _utcnow():
        raise CodigoExpiradoError()
    return usuario, row


def revoke_user_codes(
    db: Session, usuario_id: uuid.UUID, proposito: str
) -> int:
    """Revoke all usable codes of a user+purpose. Returns rows affected."""
    count = codigo_repo.revoke_usable(db, usuario_id, proposito)
    db.commit()
    return count


# ------------------------------------------------------- email verification

def confirm_email_verification(
    db: Session, email: str, plain_code: str
) -> Usuario:
    """Consume an EMAIL_VERIFICATION code and mark the account verified.

    Locks are taken usuario -> codigo (same order as create_code).
    The provided email must match the account's CURRENT email, otherwise
    the attempt fails with the generic error (and the code is NOT
    consumed). Consumption, `email_verificado_em` and the commit are one
    transaction.
    """
    usuario, row = _lock_user_then_code(
        db, plain_code, PURPOSE_EMAIL_VERIFICATION
    )

    # Email binding (migration 0005): the code must have been issued to
    # the account's CURRENT email AND the caller must prove knowledge of
    # that same address. NULL destination (legacy/pre-0005) always fails.
    current_email = usuario.email.strip().lower()
    if (
        row.email_destino is None
        or row.email_destino != current_email
        or email.strip().lower() != current_email
    ):
        raise CodigoError()

    _consume(db, row)
    usuario.email_verificado_em = datetime.now(timezone.utc)
    db.commit()
    return usuario


# ---------------------------------------------------------- password reset

def confirm_password_reset(
    db: Session, plain_code: str, new_password: str
) -> Usuario:
    """Consume a PASSWORD_RESET code, set the new Argon2id password and
    revoke every refresh token of the account — all in ONE transaction.

    The code can only ever touch the account it was issued for (the row's
    usuario_id). Locks are taken usuario -> codigo -> refresh_token,
    consistent with issuance. Stateless JWT access tokens already issued
    remain valid until their natural expiry (<= 15 min); there is no
    instant revocation mechanism for them.
    """
    usuario, row = _lock_user_then_code(
        db, plain_code, PURPOSE_PASSWORD_RESET
    )

    # Email binding (migration 0005): the reset code is only valid for
    # the address it was sent to. If the account email changed after
    # issuance, email_destino no longer matches and the code dies.
    # NULL destination (legacy/pre-0005) always fails.
    if (
        row.email_destino is None
        or row.email_destino != usuario.email.strip().lower()
    ):
        raise CodigoError()

    _consume(db, row)
    usuario.palavra_passe = hash_password(new_password)
    rt_repo.revoke_all_for_user(db, usuario.id, _utcnow())
    db.commit()
    return usuario


def mark_email_as_verified(db: Session, usuario: Usuario) -> None:
    """Record email verification timestamp (timestamptz, UTC)."""
    usuario.email_verificado_em = datetime.now(timezone.utc)
    db.commit()
