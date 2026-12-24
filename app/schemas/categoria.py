"""Schemas for `categoria`."""

import uuid

from pydantic import BaseModel, ConfigDict


class CategoriaPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id_categoria: uuid.UUID
    nome_categoria: str
    descricao_categoria: str | None
