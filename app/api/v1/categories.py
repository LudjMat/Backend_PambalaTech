"""Public read-only endpoints for categories."""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.models.categoria import Categoria
from app.repositories import categoria as categoria_repo
from app.schemas.categoria import CategoriaPublic

router = APIRouter(prefix="/categories", tags=["categories"])


@router.get("", response_model=list[CategoriaPublic])
def list_categories(db: Session = Depends(get_db)) -> list[Categoria]:
    return categoria_repo.list_categorias(db)


@router.get("/{categoria_id}", response_model=CategoriaPublic)
def get_category(
    categoria_id: uuid.UUID, db: Session = Depends(get_db)
) -> Categoria:
    categoria = categoria_repo.get_categoria(db, categoria_id)
    if categoria is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Categoria não encontrada",
        )
    return categoria
