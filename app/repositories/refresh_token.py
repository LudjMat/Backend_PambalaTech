"""Queries for `refresh_token` — opaque rotating sessions."""

import uuid
from datetime import datetime

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.models.refresh_token import RefreshToken


def get_by_token_hash_for_update(
    db: Session, token_hash: str
) -> RefreshToken | None:
    """Fetch a token row locking it (SELECT ... FOR UPDATE) for rotation."""
    stmt = (
        select(RefreshToken)
        .where(RefreshToken.token_hash == token_hash)
        .with_for_update()
    )
    return db.execute(stmt).scalar_one_or_none()


def get_by_id(db: Session, token_id: uuid.UUID) -> RefreshToken | None:
    return db.get(RefreshToken, token_id)


def revoke_family(db: Session, familia: uuid.UUID, when: datetime) -> int:
    """Revoke every non-revoked token in a family. Returns rows affected."""
    result = db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.familia == familia,
            RefreshToken.revogado_em.is_(None),
        )
        .values(revogado_em=when)
    )
    return result.rowcount


def list_active_for_user(
    db: Session, usuario_id: uuid.UUID, now: datetime
) -> list[RefreshToken]:
    stmt = (
        select(RefreshToken)
        .where(
            RefreshToken.usuario_id == usuario_id,
            RefreshToken.revogado_em.is_(None),
            RefreshToken.expira_em > now,
        )
        .order_by(RefreshToken.criado_em.desc())
    )
    return list(db.execute(stmt).scalars())


def revoke_all_for_user(db: Session, usuario_id: uuid.UUID, when: datetime) -> int:
    """Revoke every non-revoked session of a user. Returns rows affected."""
    result = db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.usuario_id == usuario_id,
            RefreshToken.revogado_em.is_(None),
        )
        .values(revogado_em=when)
    )
    return result.rowcount


def revoke_others_for_user(
    db: Session, usuario_id: uuid.UUID, keep_id: uuid.UUID, when: datetime
) -> int:
    result = db.execute(
        update(RefreshToken)
        .where(
            RefreshToken.usuario_id == usuario_id,
            RefreshToken.id != keep_id,
            RefreshToken.revogado_em.is_(None),
        )
        .values(revogado_em=when)
    )
    return result.rowcount
