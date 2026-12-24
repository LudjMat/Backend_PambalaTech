"""Public schemas for `produto`.

Only public catalogue fields are exposed. Seller personal data (telefone,
whatsapp, nif, documentos, endereço, foto) and internal/admin data are
intentionally absent from every schema in this module.
"""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict

from app.models.enums import FormaPagamentoEnum
from app.schemas.categoria import CategoriaPublic


class ProdutoVendaPublic(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    preco: Decimal


class ProdutoLeilaoResumo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    preco_inicial: Decimal
    data_inicio: datetime
    data_fim: datetime


class ProdutoLeilaoDetalhe(ProdutoLeilaoResumo):
    diretrizes: str | None


class ProdutoPublic(BaseModel):
    """General public product data (shared by list and detail)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    nome_produto: str
    tag: str | None
    imagem: str | None
    quant: int
    descricao: str | None
    forma_pagamento: FormaPagamentoEnum
    categoria: CategoriaPublic


class ProdutoListItem(ProdutoPublic):
    """List response: general data + sale/auction price summaries."""

    venda: ProdutoVendaPublic | None
    leilao: ProdutoLeilaoResumo | None


class ProdutoDetail(ProdutoPublic):
    """Detail response: general data + full sale/auction details."""

    venda: ProdutoVendaPublic | None
    leilao: ProdutoLeilaoDetalhe | None
