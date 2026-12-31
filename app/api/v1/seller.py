"""Seller product management endpoints (Fase 5.3).

All routes require an authenticated user with a `vendedor` profile
(`require_vendedor`) and only ever touch products whose
`produto.vendedor_id` equals the seller's `usuario_id` — enforced by the
seller-scoped repository primitive, which returns None (→ 404) for
anything else.

No physical DELETE: deactivation goes through PATCH /{id}/status so order
history (item_pedido RESTRICT) and reviews are preserved.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from app.api.deps import require_vendedor
from app.core.database import get_db
from app.models.produto import Produto
from app.models.vendedor import Vendedor
from app.repositories import produto as produto_repo
from app.schemas.produto import (
    ProdutoCreateIn,
    ProdutoSellerDetail,
    ProdutoSellerPage,
    ProdutoStatusIn,
    ProdutoUpdateIn,
)
from app.services import produto_service
from app.services.produto_service import ProdutoServiceError
from app.types import ModalidadeProduto

router = APIRouter(prefix="/seller/products", tags=["seller-products"])


def _owned_or_404(
    db: Session, vendedor: Vendedor, produto_id: uuid.UUID
) -> Produto:
    produto = produto_repo.get_produto_do_vendedor(
        db, produto_id, vendedor.usuario_id
    )
    if produto is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Produto não encontrado",
        )
    return produto


def _svc_error(exc: ProdutoServiceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("", response_model=ProdutoSellerPage)
def list_my_products(
    vendedor: Vendedor = Depends(require_vendedor),
    q: str | None = Query(default=None, max_length=150),
    categoria_id: uuid.UUID | None = Query(default=None),
    modalidade: ModalidadeProduto | None = Query(default=None),
    ativo: bool | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    db: Session = Depends(get_db),
) -> ProdutoSellerPage:
    items, total = produto_repo.list_produtos_do_vendedor(
        db,
        vendedor.usuario_id,
        q=q,
        categoria_id=categoria_id,
        modalidade=modalidade,
        ativo=ativo,
        page=page,
        page_size=page_size,
    )
    return ProdutoSellerPage(
        items=items, total=total, page=page, page_size=page_size
    )


@router.post(
    "",
    response_model=ProdutoSellerDetail,
    status_code=status.HTTP_201_CREATED,
)
def create_product(
    data: ProdutoCreateIn,
    vendedor: Vendedor = Depends(require_vendedor),
    db: Session = Depends(get_db),
) -> Produto:
    try:
        return produto_service.create_produto(db, vendedor, data)
    except ProdutoServiceError as exc:
        raise _svc_error(exc)


@router.get("/{produto_id}", response_model=ProdutoSellerDetail)
def get_my_product(
    produto_id: uuid.UUID,
    vendedor: Vendedor = Depends(require_vendedor),
    db: Session = Depends(get_db),
) -> Produto:
    return _owned_or_404(db, vendedor, produto_id)


@router.patch("/{produto_id}", response_model=ProdutoSellerDetail)
def update_product(
    produto_id: uuid.UUID,
    data: ProdutoUpdateIn,
    vendedor: Vendedor = Depends(require_vendedor),
    db: Session = Depends(get_db),
) -> Produto:
    produto = _owned_or_404(db, vendedor, produto_id)
    try:
        return produto_service.update_produto(db, produto, vendedor, data)
    except ProdutoServiceError as exc:
        raise _svc_error(exc)


@router.patch("/{produto_id}/status", response_model=ProdutoSellerDetail)
def set_product_status(
    produto_id: uuid.UUID,
    data: ProdutoStatusIn,
    vendedor: Vendedor = Depends(require_vendedor),
    db: Session = Depends(get_db),
) -> Produto:
    produto = _owned_or_404(db, vendedor, produto_id)
    return produto_service.set_status(db, produto, data.ativo)
