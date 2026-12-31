"""Read/write queries for `usuario`."""

import uuid

from sqlalchemy import or_, select, func
from sqlalchemy.orm import Session

from app.models.usuario import Usuario


def get_by_id_for_update(db: Session, usuario_id: uuid.UUID) -> Usuario | None:
    """Fetch a user locking the row (SELECT ... FOR UPDATE).

    Used to serialize per-user operations (e.g. code issuance) so two
    concurrent requests cannot both observe 'no usable code' and insert
    duplicates.
    """
    # populate_existing: if this user is already in the identity map with
    # unexpired attributes, FOR UPDATE must still return the committed
    # state under the lock (callers revalidate after acquiring it).
    stmt = (
        select(Usuario)
        .where(Usuario.id == usuario_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    )
    return db.execute(stmt).scalar_one_or_none()


def find_by_email(db: Session, email: str) -> Usuario | None:
    """Find a user by normalized (lowercase) email."""
    return db.execute(
        select(Usuario).where(
            func.lower(Usuario.email) == email.strip().lower()
        )
    ).scalar_one_or_none()


def find_by_email_or_phone(db: Session, login: str) -> Usuario | None:
    """Find a user by normalized email OR exact phone number."""
    login_clean = login.strip()
    login_lower = login_clean.lower()
    stmt = select(Usuario).where(
        or_(
            func.lower(Usuario.email) == login_lower,
            Usuario.numero_telefone == login_clean,
        )
    )
    return db.execute(stmt).scalar_one_or_none()


def email_exists(db: Session, email: str) -> bool:
    return (
        db.execute(
            select(func.count()).select_from(Usuario).where(
                func.lower(Usuario.email) == email.lower()
            )
        ).scalar_one()
        > 0
    )


def phone_exists(db: Session, numero_telefone: str) -> bool:
    return (
        db.execute(
            select(func.count()).select_from(Usuario).where(
                Usuario.numero_telefone == numero_telefone
            )
        ).scalar_one()
        > 0
    )


def get_by_id(db: Session, usuario_id: uuid.UUID) -> Usuario | None:
    return db.get(Usuario, usuario_id)
