"""Seller product management service (Fase 5.3).

Business rules live here; routers stay thin. Every mutation runs inside a
single transaction — produto + extension rows commit or roll back
together. Ownership is NEVER taken from payloads: callers pass the
Vendedor profile resolved by `require_vendedor` and the product is always
re-fetched through the seller-scoped repository primitive.
"""

import uuid

from sqlalchemy.orm import Session

from app.models.enums import TipoServicoEnum
from app.models.produto import Produto
from app.models.vendedor import Vendedor
from app.repositories import categoria as categoria_repo
from app.repositories import produto as produto_repo
from app.schemas.produto import (
    ProdutoCreateIn,
    ProdutoLeilaoIn,
    ProdutoUpdateIn,
    ProdutoVendaIn,
)
from app.types import ModalidadeProduto


class ProdutoServiceError(Exception):
    """Domain error mapped to an HTTP status by the router."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


# tipo_servico declares what the SELLER may offer; the product's actual
# modality still comes from its extension row(s).
_MODALIDADES_POR_TIPO = {
    TipoServicoEnum.VENDA_DIRETA: {"VENDA_DIRETA"},
    TipoServicoEnum.LEILAO: {"LEILAO"},
    TipoServicoEnum.VENDA_E_LEILAO: {"VENDA_DIRETA", "LEILAO"},
}

_BASE_FIELDS = (
    "nome_produto",
    "tag",
    "imagem",
    "quant",
    "descricao",
    "forma_pagamento",
)


def _check_modalidade_permitida(
    vendedor: Vendedor, modalidade: ModalidadeProduto
) -> None:
    permitidas = _MODALIDADES_POR_TIPO[vendedor.tipo_servico]
    if modalidade not in permitidas:
        raise ProdutoServiceError(
            422,
            f"Modalidade '{modalidade}' não suportada pelo tipo de serviço "
            f"'{vendedor.tipo_servico.value}'",
        )


def _check_categoria_utilizavel(db: Session, categoria_id: uuid.UUID) -> None:
    """404 when the category does not exist; 422 when it is inactive."""
    categoria = categoria_repo.get_categoria(
        db, categoria_id, apenas_ativas=False
    )
    if categoria is None:
        raise ProdutoServiceError(404, "Categoria não encontrada")
    if not categoria.ativo:
        raise ProdutoServiceError(422, "Categoria inativa")


def _criar_extensao(
    db: Session,
    produto_id: uuid.UUID,
    modalidade: ModalidadeProduto,
    venda: ProdutoVendaIn | None,
    leilao: ProdutoLeilaoIn | None,
) -> None:
    if modalidade == "VENDA_DIRETA":
        assert venda is not None  # enforced by schema validator
        produto_repo.add_produto_venda(db, produto_id, venda.preco)
    else:
        assert leilao is not None
        produto_repo.add_produto_leilao(
            db,
            produto_id,
            preco_inicial=leilao.preco_inicial,
            diretrizes=leilao.diretrizes,
            data_inicio=leilao.data_inicio,
            data_fim=leilao.data_fim,
        )


def _atualizar_extensao(
    db: Session,
    produto: Produto,
    modalidade: ModalidadeProduto,
    venda: ProdutoVendaIn | None,
    leilao: ProdutoLeilaoIn | None,
) -> None:
    "Apply an extension block to the EXISTING extension of that modality."
    if modalidade == "VENDA_DIRETA":
        if produto.venda is None or venda is None:
            raise ProdutoServiceError(
                422,
                "O produto não tem extensão de venda directa",
            )
        produto.venda.preco = venda.preco
    else:
        if produto.leilao is None or leilao is None:
            raise ProdutoServiceError(
                422,
                "O produto não tem extensão de leilão",
            )
        produto.leilao.preco_inicial = leilao.preco_inicial
        produto.leilao.diretrizes = leilao.diretrizes
        produto.leilao.data_inicio = leilao.data_inicio
        produto.leilao.data_fim = leilao.data_fim


def _commit_ou_rollback(db: Session) -> None:
    try:
        db.commit()
    except Exception:
        db.rollback()
        raise


def create_produto(
    db: Session, vendedor: Vendedor, data: ProdutoCreateIn
) -> Produto:
    _check_modalidade_permitida(vendedor, data.modalidade)
    _check_categoria_utilizavel(db, data.categoria_id)

    try:
        produto = produto_repo.add_produto(
            db,
            vendedor_id=vendedor.usuario_id,
            categoria_id=data.categoria_id,
            nome_produto=data.nome_produto,
            tag=data.tag,
            imagem=data.imagem,
            quant=data.quant,
            descricao=data.descricao,
            forma_pagamento=data.forma_pagamento,
            ativo=True,
        )
        db.flush()  # populate server-generated id before extension insert
        _criar_extensao(
            db, produto.id, data.modalidade, data.venda, data.leilao
        )
        _commit_ou_rollback(db)
    except Exception:
        db.rollback()
        raise
    db.refresh(produto)
    return produto


def update_produto(
    db: Session, produto: Produto, vendedor: Vendedor, data: ProdutoUpdateIn
) -> Produto:
    fields = data.model_fields_set

    for campo in _BASE_FIELDS:
        if campo in fields:
            setattr(produto, campo, getattr(data, campo))

    if "categoria_id" in fields and data.categoria_id is not None:
        _check_categoria_utilizavel(db, data.categoria_id)
        produto.categoria_id = data.categoria_id

    try:
        # --- modality handling ---------------------------------------------
        tem_venda = produto.venda is not None
        tem_leilao = produto.leilao is not None

        if data.modalidade is not None:
            # Explicit modality change: atomic swap of extension rows.
            _check_modalidade_permitida(vendedor, data.modalidade)
            bloco = (
                data.venda
                if data.modalidade == "VENDA_DIRETA"
                else data.leilao
            )
            if bloco is None:
                raise ProdutoServiceError(
                    422,
                    f"Modalidade '{data.modalidade}' exige o bloco de "
                    "extensão correspondente",
                )
            produto_repo.remove_extensoes(db, produto)
            db.flush()
            _criar_extensao(
                db, produto.id, data.modalidade, data.venda, data.leilao
            )
        else:
            # No modality change: blocks may only update existing extensions.
            if data.venda is not None:
                if not tem_venda:
                    raise ProdutoServiceError(
                        422,
                        "O produto não tem extensão de venda directa; "
                        "indica 'modalidade' para a criar",
                    )
                _atualizar_extensao(
                    db, produto, "VENDA_DIRETA", data.venda, None
                )
            if data.leilao is not None:
                if not tem_leilao:
                    raise ProdutoServiceError(
                        422,
                        "O produto não tem extensão de leilão; "
                        "indica 'modalidade' para a criar",
                    )
                _atualizar_extensao(db, produto, "LEILAO", None, data.leilao)

        _commit_ou_rollback(db)
    except Exception:
        db.rollback()
        raise
    db.refresh(produto)
    return produto


def set_status(db: Session, produto: Produto, ativo: bool) -> Produto:
    produto.ativo = ativo
    _commit_ou_rollback(db)
    db.refresh(produto)
    return produto
