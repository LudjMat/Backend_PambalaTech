"""Unit tests for Pydantic public schemas — no database required."""

import uuid
from datetime import date, datetime
from decimal import Decimal

from app.models.categoria import Categoria
from app.models.enums import (
    EstadoPedidoEnum,
    FormaPagamentoEnum,
    NivelAcessoEnum,
    TipoServicoEnum,
)
from app.models.produto import Produto
from app.models.produto_leilao import ProdutoLeilao
from app.models.produto_venda import ProdutoVenda
from app.models.usuario import Usuario
from app.models.vendedor import Vendedor
from app.schemas.categoria import CategoriaPublic
from app.schemas.produto import (
    ProdutoDetail,
    ProdutoListItem,
    ProdutoPublic,
)

SENSITIVE_KEYS = {
    "palavra_passe", "codigo_hash", "numero_telefone", "whatsapp", "nif",
    "doc_img", "endereco", "local_entrega", "carteira_leilao", "foto",
    "data_expiracao", "nivel_acesso", "estado", "email", "nome", "id",
}


def _produto(**kw) -> Produto:
    base = dict(
        id=uuid.uuid4(),
        vendedor_id=uuid.uuid4(),
        categoria_id=uuid.uuid4(),
        nome_produto="iPhone 13",
        tag="eletronicos",
        imagem="http://example.com/img.png",
        quant=2,
        descricao="Bom estado",
        forma_pagamento=FormaPagamentoEnum.MULTICAIXA_EXPRESS,
    )
    base.update(kw)
    return Produto(**base)


def _categoria() -> Categoria:
    return Categoria(
        id_categoria=uuid.uuid4(),
        nome_categoria="Telefones",
        descricao_categoria="Smartphones",
    )


def test_categoria_schema_serializes():
    cat = CategoriaPublic.model_validate(_categoria())
    data = cat.model_dump(mode="json")
    assert set(data) == {"id_categoria", "nome_categoria", "descricao_categoria"}
    assert isinstance(data["id_categoria"], str)


def test_produto_public_fields_only():
    prod = _produto()
    prod.categoria = _categoria()
    data = ProdutoPublic.model_validate(prod).model_dump(mode="json")
    assert set(data) == {
        "id", "nome_produto", "tag", "imagem", "quant", "descricao",
        "forma_pagamento", "categoria",
    }
    assert data["forma_pagamento"] == "MULTICAIXA_EXPRESS"


def test_produto_list_item_includes_price_summaries():
    prod = _produto()
    prod.categoria = _categoria()
    prod.venda = ProdutoVenda(produto_id=prod.id, preco=Decimal("150.00"))
    prod.leilao = ProdutoLeilao(
        produto_id=prod.id,
        preco_inicial=Decimal("100.00"),
        diretrizes="Segredo interno?",
        data_inicio=datetime(2026, 1, 1),
        data_fim=datetime(2026, 1, 2),
    )
    item = ProdutoListItem.model_validate(prod).model_dump(mode="json")
    assert item["venda"] == {"preco": "150.00"}
    # list summary must NOT include auction guidelines
    assert "diretrizes" not in item["leilao"]


def test_produto_detail_includes_diretrizes():
    prod = _produto()
    prod.categoria = _categoria()
    prod.venda = None
    prod.leilao = ProdutoLeilao(
        produto_id=prod.id,
        preco_inicial=Decimal("100.00"),
        diretrizes="Regras do leilão",
        data_inicio=datetime(2026, 1, 1),
        data_fim=datetime(2026, 1, 2),
    )
    detail = ProdutoDetail.model_validate(prod).model_dump(mode="json")
    assert detail["leilao"]["diretrizes"] == "Regras do leilão"
    assert detail["venda"] is None


def test_sensitive_fields_never_serialized():
    """Even if sensitive relations exist on the ORM object, schemas must not
    leak them."""
    prod = _produto()
    prod.categoria = _categoria()
    prod.venda = ProdutoVenda(produto_id=prod.id, preco=Decimal("10.00"))
    prod.leilao = None
    # attach sensitive objects that schemas must ignore
    prod.vendedor = Vendedor(
        usuario_id=prod.vendedor_id,
        nif="123456789",
        whatsapp="+244900000000",
        tipo_servico=TipoServicoEnum.VENDA_DIRETA,
    )
    prod.vendedor.usuario = Usuario(
        id=prod.vendedor_id,
        nome="Vendedor Secreto",
        numero_telefone="+244911111111",
        email="v@example.com",
        palavra_passe="hash-super-secreto",
        data_criacao=date(2026, 1, 1),
    )

    for schema in (ProdutoPublic, ProdutoListItem, ProdutoDetail):
        payload = schema.model_validate(prod).model_dump(mode="json")
        blob = str(payload)
        for forbidden in (
            "palavra_passe", "hash-super-secreto", "nif", "whatsapp",
            "numero_telefone", "email", "vendedor", "Vendedor Secreto",
        ):
            assert forbidden not in blob, f"{schema.__name__} leaked {forbidden}"


def test_enums_and_edge_values():
    prod = _produto(
        tag=None, imagem=None, descricao=None, quant=0,
        forma_pagamento=FormaPagamentoEnum.DINHEIRO,
    )
    prod.categoria = _categoria()
    prod.venda = None
    prod.leilao = None
    data = ProdutoListItem.model_validate(prod).model_dump(mode="json")
    assert data["tag"] is None and data["quant"] == 0
    assert data["venda"] is None and data["leilao"] is None
    assert data["forma_pagamento"] == "DINHEIRO"
