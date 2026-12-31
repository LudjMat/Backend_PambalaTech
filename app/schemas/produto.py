"""Schemas for `produto` — public read + seller write."""

import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.enums import FormaPagamentoEnum
from app.schemas.categoria import CategoriaPublic
from app.types import ModalidadeProduto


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


# ---------------------------------------------------------------------------
# Seller write schemas (Fase 5.3)
#
# `vendedor_id`, `id` and `ativo` are NEVER accepted from the client:
# vendedor_id comes from the authenticated profile, id is path/DB-generated,
# and new products always start active (status changes go through
# /{id}/status only).
# ---------------------------------------------------------------------------


class ProdutoVendaIn(BaseModel):
    preco: Decimal = Field(ge=0, max_digits=12, decimal_places=2)


class ProdutoLeilaoIn(BaseModel):
    preco_inicial: Decimal = Field(ge=0, max_digits=12, decimal_places=2)
    diretrizes: str | None = None
    data_inicio: datetime
    data_fim: datetime

    @field_validator("data_inicio", "data_fim")
    @classmethod
    def _strip_tz(cls, v: datetime) -> datetime:
        # Columns are `timestamp without time zone`; normalize aware input.
        return v.replace(tzinfo=None) if v.tzinfo is not None else v

    @model_validator(mode="after")
    def _check_datas(self):
        if self.data_fim <= self.data_inicio:
            raise ValueError("data_fim deve ser posterior a data_inicio")
        return self


def _check_modalidade_blocks(
    modalidade: ModalidadeProduto | None,
    venda,
    leilao,
) -> None:
    """Shared consistency rule: the modality block must match `modalidade`."""
    if modalidade == "VENDA_DIRETA":
        if venda is None:
            raise ValueError("modalidade VENDA_DIRETA exige o bloco 'venda'")
        if leilao is not None:
            raise ValueError("modalidade VENDA_DIRETA não aceita bloco 'leilao'")
    elif modalidade == "LEILAO":
        if leilao is None:
            raise ValueError("modalidade LEILAO exige o bloco 'leilao'")
        if venda is not None:
            raise ValueError("modalidade LEILAO não aceita bloco 'venda'")


class ProdutoCreateIn(BaseModel):
    nome_produto: str = Field(min_length=2, max_length=150)
    tag: str | None = Field(default=None, max_length=100)
    imagem: str | None = Field(default=None, max_length=4096)
    quant: int = Field(default=1, ge=0, le=2_147_483_647)
    descricao: str | None = Field(default=None, max_length=10000)
    categoria_id: uuid.UUID
    forma_pagamento: FormaPagamentoEnum = FormaPagamentoEnum.MULTICAIXA_EXPRESS
    modalidade: ModalidadeProduto
    venda: ProdutoVendaIn | None = None
    leilao: ProdutoLeilaoIn | None = None

    @model_validator(mode="after")
    def _check_modalidade(self):
        _check_modalidade_blocks(self.modalidade, self.venda, self.leilao)
        return self


class ProdutoUpdateIn(BaseModel):
    """PATCH payload — every field optional; only fields present are applied.

    `modalidade` triggers an atomic modality swap: the matching extension
    block is required and ALL existing extension rows are replaced.
    Without `modalidade`, provided blocks update the matching existing
    extension only.
    """

    nome_produto: str | None = Field(default=None, min_length=2, max_length=150)
    tag: str | None = Field(default=None, max_length=100)
    imagem: str | None = Field(default=None, max_length=4096)
    quant: int | None = Field(default=None, ge=0, le=2_147_483_647)
    descricao: str | None = Field(default=None, max_length=10000)
    categoria_id: uuid.UUID | None = None
    forma_pagamento: FormaPagamentoEnum | None = None
    modalidade: ModalidadeProduto | None = None
    venda: ProdutoVendaIn | None = None
    leilao: ProdutoLeilaoIn | None = None


class ProdutoStatusIn(BaseModel):
    ativo: bool


class ProdutoSellerItem(ProdutoListItem):
    """Seller-facing list item — adds the `ativo` flag."""

    ativo: bool


class ProdutoSellerDetail(ProdutoDetail):
    """Seller-facing detail — adds the `ativo` flag."""

    ativo: bool


class ProdutoSellerPage(BaseModel):
    items: list[ProdutoSellerItem]
    total: int
    page: int
    page_size: int
