"""Public read-only endpoints for products."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.produto import Produto
from app.repositories import produto as produto_repo
from app.schemas.produto import ProdutoDetail, ProdutoListItem
from app.types import ModalidadeProduto

router = APIRouter(prefix="/products", tags=["products"])


@router.get("", response_model=list[ProdutoListItem])
def list_products(
    categoria_id: uuid.UUID | None = Query(default=None),
    q: str | None = Query(default=None, max_length=150),
    modalidade: ModalidadeProduto | None = Query(
        default=None,
        description=(
            "Modalidade concreta do produto: VENDA_DIRETA (tem registo em "
            "produto_venda) ou LEILAO (tem registo em produto_leilao)."
        ),
    ),
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    db: Session = Depends(get_db),
) -> list[Produto]:
    return produto_repo.list_produtos(
        db,
        categoria_id=categoria_id,
        busca=q,
        modalidade=modalidade,
        limit=limit,
        offset=offset,
    )


@router.get("/{produto_id}", response_model=ProdutoDetail)
def get_product(produto_id: uuid.UUID, db: Session = Depends(get_db)) -> Produto:
    produto = produto_repo.get_produto(db, produto_id)
    if produto is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Produto não encontrado",
        )
    return produto
