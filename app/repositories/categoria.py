"""Read-only queries for `categoria`."""

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.categoria import Categoria


def list_categorias(db: Session) -> list[Categoria]:
    stmt = select(Categoria).order_by(Categoria.nome_categoria)
    return list(db.execute(stmt).scalars())


def get_categoria(db: Session, categoria_id: uuid.UUID) -> Categoria | None:
    return db.get(Categoria, categoria_id)
