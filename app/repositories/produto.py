"""Read-only queries for `produto`."""

import uuid

from sqlalchemy import Select, exists, select
from sqlalchemy.orm import Session, selectinload

from app.models.produto import Produto
from app.models.produto_leilao import ProdutoLeilao
from app.models.produto_venda import ProdutoVenda
from app.types import ModalidadeProduto
from app.utils.text import escape_like

_EAGER = (
    selectinload(Produto.categoria),
    selectinload(Produto.venda),
    selectinload(Produto.leilao),
)


def _base_query() -> Select[tuple[Produto]]:
    return select(Produto).options(*_EAGER)


def _modalidade_filter(modalidade: ModalidadeProduto):
    """EXISTS subquery on the concrete modality tables.

    VENDA_DIRETA -> product has a produto_venda row.
    LEILAO        -> product has a produto_leilao row.
    """
    if modalidade == "VENDA_DIRETA":
        return exists(
            select(ProdutoVenda.produto_id).where(
                ProdutoVenda.produto_id == Produto.id
            )
        )
    return exists(
        select(ProdutoLeilao.produto_id).where(
            ProdutoLeilao.produto_id == Produto.id
        )
    )


def list_produtos(
    db: Session,
    *,
    categoria_id: uuid.UUID | None = None,
    busca: str | None = None,
    modalidade: ModalidadeProduto | None = None,
    limit: int = 20,
    offset: int = 0,
) -> list[Produto]:
    stmt = _base_query()
    if categoria_id is not None:
        stmt = stmt.where(Produto.categoria_id == categoria_id)
    if busca:
        stmt = stmt.where(
            Produto.nome_produto.ilike(f"%{escape_like(busca)}%", escape="\\")
        )
    if modalidade is not None:
        stmt = stmt.where(_modalidade_filter(modalidade))
    stmt = stmt.order_by(Produto.nome_produto).limit(limit).offset(offset)
    return list(db.execute(stmt).scalars().unique())


def get_produto(db: Session, produto_id: uuid.UUID) -> Produto | None:
    stmt = _base_query().where(Produto.id == produto_id)
    return db.execute(stmt).scalar_one_or_none()
