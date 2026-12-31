"""Read-only queries for `produto`."""

import uuid

from sqlalchemy import Select, exists, func, select
from sqlalchemy.orm import Session, selectinload

from app.models.categoria import Categoria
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


def _ativo_filter(stmt: Select[tuple[Produto]]) -> Select[tuple[Produto]]:
    """Public visibility: active product AND active category.

    Products of an inactive category are hidden from the public catalogue
    even while the product row itself stays active.
    """
    return stmt.where(
        Produto.ativo.is_(True),
        Produto.categoria.has(Categoria.ativo.is_(True)),
    )


def list_produtos(
    db: Session,
    *,
    categoria_id: uuid.UUID | None = None,
    busca: str | None = None,
    modalidade: ModalidadeProduto | None = None,
    apenas_ativos: bool = True,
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
    if apenas_ativos:
        stmt = _ativo_filter(stmt)
    stmt = stmt.order_by(Produto.nome_produto).limit(limit).offset(offset)
    return list(db.execute(stmt).scalars().unique())


def get_produto(
    db: Session, produto_id: uuid.UUID, *, apenas_ativos: bool = True
) -> Produto | None:
    stmt = _base_query().where(Produto.id == produto_id)
    if apenas_ativos:
        stmt = _ativo_filter(stmt)
    return db.execute(stmt).scalar_one_or_none()


def get_produto_do_vendedor(
    db: Session, produto_id: uuid.UUID, vendedor_id: uuid.UUID
) -> Produto | None:
    """Seller-scoped fetch — the anti-IDOR primitive.

    Returns the product ONLY when `produto.vendedor_id` equals the
    authenticated seller's usuario_id; anything else yields None so callers
    can answer 404 without revealing the product exists.
    """
    stmt = _base_query().where(
        Produto.id == produto_id,
        Produto.vendedor_id == vendedor_id,
    )
    return db.execute(stmt).scalar_one_or_none()


# ---------------------------------------------------------------------------
# Seller management (Fase 5.3) — writes stay in the service layer; the repo
# only persists rows and runs seller-scoped reads.
# ---------------------------------------------------------------------------


def _seller_conditions(
    vendedor_id: uuid.UUID,
    *,
    q: str | None,
    categoria_id: uuid.UUID | None,
    modalidade: ModalidadeProduto | None,
    ativo: bool | None,
) -> list:
    conds = [Produto.vendedor_id == vendedor_id]
    if categoria_id is not None:
        conds.append(Produto.categoria_id == categoria_id)
    if q:
        pattern = f"%{escape_like(q)}%"
        conds.append(
            Produto.nome_produto.ilike(pattern, escape="\\")
            | Produto.tag.ilike(pattern, escape="\\")
        )
    if modalidade is not None:
        conds.append(_modalidade_filter(modalidade))
    if ativo is not None:
        conds.append(Produto.ativo.is_(ativo))
    return conds


def list_produtos_do_vendedor(
    db: Session,
    vendedor_id: uuid.UUID,
    *,
    q: str | None = None,
    categoria_id: uuid.UUID | None = None,
    modalidade: ModalidadeProduto | None = None,
    ativo: bool | None = None,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Produto], int]:
    """Seller-scoped list: own products only, optional filters, paginated.

    Returns (items, total). Unlike the public catalogue this NEVER applies
    the visibility filter — sellers see their own active AND inactive
    products, including those in inactive categories.
    """
    conds = _seller_conditions(
        vendedor_id,
        q=q,
        categoria_id=categoria_id,
        modalidade=modalidade,
        ativo=ativo,
    )
    total = db.scalar(
        select(func.count(Produto.id)).where(*conds)
    ) or 0
    stmt = (
        _base_query()
        .where(*conds)
        .order_by(Produto.nome_produto, Produto.id)
        .limit(page_size)
        .offset((page - 1) * page_size)
    )
    items = list(db.execute(stmt).scalars().unique())
    return items, total


def add_produto(db: Session, **fields) -> Produto:
    produto = Produto(**fields)
    db.add(produto)
    return produto


def add_produto_venda(db: Session, produto_id: uuid.UUID, preco) -> None:
    db.add(ProdutoVenda(produto_id=produto_id, preco=preco))


def add_produto_leilao(
    db: Session,
    produto_id: uuid.UUID,
    *,
    preco_inicial,
    diretrizes: str | None,
    data_inicio,
    data_fim,
) -> None:
    db.add(
        ProdutoLeilao(
            produto_id=produto_id,
            preco_inicial=preco_inicial,
            diretrizes=diretrizes,
            data_inicio=data_inicio,
            data_fim=data_fim,
        )
    )


def remove_extensoes(db: Session, produto: Produto) -> None:
    """Delete the produto_venda / produto_leilao rows of a product."""
    if produto.venda is not None:
        db.delete(produto.venda)
    if produto.leilao is not None:
        db.delete(produto.leilao)
