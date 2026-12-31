"""Read-only queries for `categoria`."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.categoria import Categoria


def list_categorias(db: Session, *, apenas_ativas: bool = True) -> list[Categoria]:
    stmt = select(Categoria).order_by(Categoria.nome_categoria)
    if apenas_ativas:
        stmt = stmt.where(Categoria.ativo.is_(True))
    return list(db.execute(stmt).scalars())


def get_categoria(
    db: Session, categoria_id: uuid.UUID, *, apenas_ativas: bool = True
) -> Categoria | None:
    stmt = select(Categoria).where(Categoria.id_categoria == categoria_id)
    if apenas_ativas:
        stmt = stmt.where(Categoria.ativo.is_(True))
    return db.execute(stmt).scalar_one_or_none()
