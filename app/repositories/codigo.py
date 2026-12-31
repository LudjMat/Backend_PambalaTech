"""Queries for `codigo` — verification/recovery codes.

Rules enforced here:
- Lookups are ALWAYS scoped by (codigo_hash, proposito). A proposito of
  NULL (legacy rows) never matches: callers must pass a concrete purpose.
- A usable code requires estado=true, usado_em IS NULL and
  data_expiracao > now().
"""

import uuid
from datetime import datetime

from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.models.codigo import Codigo


def create(
    db: Session,
    *,
    usuario_id: uuid.UUID,
    codigo_hash: str,
    data_expiracao: datetime,
    proposito: str,
    email_destino: str | None = None,
) -> Codigo:
    row = Codigo(
        usuario_id=usuario_id,
        codigo_hash=codigo_hash,
        data_expiracao=data_expiracao,
        proposito=proposito,
        email_destino=email_destino,
    )
    db.add(row)
    db.flush()
    return row


def find_by_hash(
    db: Session, codigo_hash: str, proposito: str
) -> Codigo | None:
    """Unlocked lookup by hash+purpose — used only to discover usuario_id
    before taking locks. NEVER trust the result without revalidation."""
    if proposito is None:
        return None
    stmt = select(Codigo).where(
        Codigo.codigo_hash == codigo_hash,
        Codigo.proposito == proposito,
    )
    return db.execute(stmt).scalar_one_or_none()


def find_by_hash_for_update(
    db: Session, codigo_hash: str, proposito: str
) -> Codigo | None:
    """Fetch a code by hash+purpose locking the row (SELECT ... FOR UPDATE).

    proposito must be a concrete purpose; NULL (legacy rows) is rejected
    by simply never matching.
    """
    if proposito is None:
        return None
    stmt = (
        select(Codigo)
        .where(
            Codigo.codigo_hash == codigo_hash,
            Codigo.proposito == proposito,
        )
        .with_for_update()
        # populate_existing: callers may hold a stale copy of this row in
        # the identity map (e.g. an unlocked peek). FOR UPDATE must return
        # the state actually committed under the lock, or a concurrent
        # confirm could validate against pre-commit values and double-
        # consume the code.
        .execution_options(populate_existing=True)
    )
    return db.execute(stmt).scalar_one_or_none()


def find_latest_by_usuario_purpose(
    db: Session, usuario_id: uuid.UUID, proposito: str
) -> Codigo | None:
    """Most recent code for a user+purpose (any state)."""
    if proposito is None:
        return None
    stmt = (
        select(Codigo)
        .where(
            Codigo.usuario_id == usuario_id,
            Codigo.proposito == proposito,
        )
        .order_by(Codigo.criado_em.desc())
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()


def list_usable_by_usuario_purpose(
    db: Session, usuario_id: uuid.UUID, proposito: str, now: datetime
) -> list[Codigo]:
    """Codes that could still validate: active, unused, unexpired."""
    if proposito is None:
        return []
    stmt = select(Codigo).where(
        Codigo.usuario_id == usuario_id,
        Codigo.proposito == proposito,
        Codigo.estado.is_(True),
        Codigo.usado_em.is_(None),
        Codigo.data_expiracao > now,
    )
    return list(db.execute(stmt).scalars())


def revoke_usable(
    db: Session, usuario_id: uuid.UUID, proposito: str
) -> int:
    """Revoke every usable code of a user+purpose (estado=False).

    Used codes (usado_em set) are untouched; revocation is not consumption.
    """
    result = db.execute(
        update(Codigo)
        .where(
            Codigo.usuario_id == usuario_id,
            Codigo.proposito == proposito,
            Codigo.estado.is_(True),
            Codigo.usado_em.is_(None),
        )
        .values(estado=False)
    )
    return result.rowcount


def mark_as_used(db: Session, codigo: Codigo, when: datetime) -> None:
    """Consume a code: record usado_em and deactivate (estado=False)."""
    codigo.usado_em = when
    codigo.estado = False
    db.flush()


def cleanup_expired(
    db: Session, before: datetime, limit: int
) -> int:
    """Delete up to `limit` codes expired before `before`. Returns count."""
    sub = (
        select(Codigo.id_codigo)
        .where(Codigo.data_expiracao < before)
        .order_by(Codigo.data_expiracao)
        .limit(limit)
    )
    result = db.execute(delete(Codigo).where(Codigo.id_codigo.in_(sub)))
    return result.rowcount
