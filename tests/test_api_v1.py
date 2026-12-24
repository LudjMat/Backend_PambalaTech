"""Endpoint tests for /api/v1 public read-only routes.

Two layers:
- Live read-only tests against the real DB (empty catalogue => empty lists,
  404s, 422 validation). These NEVER write.
- Monkeypatched repository tests to exercise populated responses without
  touching production data.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from unittest import mock

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import event

from app.api.v1 import categories as categories_router
from app.api.v1 import products as products_router
from app.core.database import get_db, get_engine
from app.main import app
from app.models.categoria import Categoria
from app.models.enums import FormaPagamentoEnum
from app.models.produto import Produto
from app.models.produto_leilao import ProdutoLeilao
from app.models.produto_venda import ProdutoVenda
from app.repositories import categoria as categoria_repo
from app.repositories import produto as produto_repo

client = TestClient(app)

FORBIDDEN_KEYS = {
    "palavra_passe", "codigo_hash", "numero_telefone", "whatsapp", "nif",
    "doc_img", "endereco", "local_entrega", "carteira_leilao", "foto",
    "data_expiracao", "nivel_acesso", "email",
}


def _assert_no_sensitive_keys(payload) -> None:
    if isinstance(payload, dict):
        for k, v in payload.items():
            assert k not in FORBIDDEN_KEYS, f"sensitive key leaked: {k}"
            _assert_no_sensitive_keys(v)
    elif isinstance(payload, list):
        for item in payload:
            _assert_no_sensitive_keys(item)


@pytest.fixture(scope="module", autouse=True)
def _write_guard():
    """Fail the test suite if any endpoint attempts a write statement."""
    engine = get_engine()
    forbidden = ("INSERT", "UPDATE", "DELETE", "DROP", "ALTER", "TRUNCATE")

    def guard(conn, cursor, statement, parameters, context, executemany):
        head = statement.lstrip().upper()
        if head.startswith(forbidden):
            raise AssertionError(f"write statement attempted: {statement[:100]}")

    event.listen(engine, "before_cursor_execute", guard)
    yield
    event.remove(engine, "before_cursor_execute", guard)


# ---------- live DB (read-only) ----------

class TestCategoriesLive:
    def test_list_categories(self):
        r = client.get("/api/v1/categories")
        assert r.status_code == 200
        assert isinstance(r.json(), list)
        _assert_no_sensitive_keys(r.json())

    def test_category_detail_404(self):
        r = client.get(f"/api/v1/categories/{uuid.uuid4()}")
        assert r.status_code == 404


class TestProductsLive:
    def test_list_products(self):
        r = client.get("/api/v1/products")
        assert r.status_code == 200
        assert isinstance(r.json(), list)
        _assert_no_sensitive_keys(r.json())

    def test_product_detail_404(self):
        r = client.get(f"/api/v1/products/{uuid.uuid4()}")
        assert r.status_code == 404

    @pytest.mark.parametrize(
        "params",
        [
            {"limit": 0},
            {"limit": 101},
            {"limit": -5},
            {"offset": -1},
            {"modalidade": "INVALIDO"},
            {"categoria_id": "not-a-uuid"},
        ],
    )
    def test_invalid_params_422(self, params):
        r = client.get("/api/v1/products", params=params)
        assert r.status_code == 422

    def test_write_methods_not_allowed(self):
        for method in ("post", "put", "patch", "delete"):
            r = getattr(client, method)("/api/v1/products")
            assert r.status_code in (404, 405)


# ---------- populated responses via monkeypatched repositories ----------

def _fake_produto(with_venda=True, with_leilao=False) -> Produto:
    prod = Produto(
        id=uuid.uuid4(),
        vendedor_id=uuid.uuid4(),
        categoria_id=uuid.uuid4(),
        nome_produto="Samsung Galaxy A54",
        tag="android",
        imagem=None,
        quant=1,
        descricao="Usado",
        forma_pagamento=FormaPagamentoEnum.MULTICAIXA_EXPRESS,
    )
    prod.categoria = Categoria(
        id_categoria=prod.categoria_id,
        nome_categoria="Telefones",
        descricao_categoria=None,
    )
    prod.venda = (
        ProdutoVenda(produto_id=prod.id, preco=Decimal("250.00"))
        if with_venda else None
    )
    prod.leilao = (
        ProdutoLeilao(
            produto_id=prod.id,
            preco_inicial=Decimal("200.00"),
            diretrizes="Regras",
            data_inicio=datetime(2026, 2, 1),
            data_fim=datetime(2026, 2, 10),
        )
        if with_leilao else None
    )
    return prod


class TestProductsPopulated:
    def test_list_with_items(self, monkeypatch):
        items = [_fake_produto()]
        monkeypatch.setattr(produto_repo, "list_produtos", lambda db, **kw: items)
        r = client.get("/api/v1/products")
        assert r.status_code == 200
        body = r.json()
        assert len(body) == 1
        assert body[0]["nome_produto"] == "Samsung Galaxy A54"
        assert body[0]["categoria"]["nome_categoria"] == "Telefones"
        assert body[0]["venda"]["preco"] == "250.00"
        _assert_no_sensitive_keys(body)

    def test_detail_with_auction(self, monkeypatch):
        prod = _fake_produto(with_venda=False, with_leilao=True)
        monkeypatch.setattr(produto_repo, "get_produto", lambda db, pid: prod)
        r = client.get(f"/api/v1/products/{prod.id}")
        assert r.status_code == 200
        body = r.json()
        assert body["venda"] is None
        assert body["leilao"]["diretrizes"] == "Regras"
        _assert_no_sensitive_keys(body)

    def test_detail_404_via_repo(self, monkeypatch):
        monkeypatch.setattr(produto_repo, "get_produto", lambda db, pid: None)
        r = client.get(f"/api/v1/products/{uuid.uuid4()}")
        assert r.status_code == 404

    def test_filters_forwarded_to_repository(self, monkeypatch):
        captured = {}

        def fake_list(db, **kwargs):
            captured.update(kwargs)
            return []

        monkeypatch.setattr(produto_repo, "list_produtos", fake_list)
        cat_id = uuid.uuid4()
        r = client.get(
            "/api/v1/products",
            params={
                "categoria_id": str(cat_id),
                "q": "samsung",
                "modalidade": "VENDA_DIRETA",
                "limit": 10,
                "offset": 5,
            },
        )
        assert r.status_code == 200
        assert captured["categoria_id"] == cat_id
        assert captured["busca"] == "samsung"
        assert captured["modalidade"] == "VENDA_DIRETA"
        assert captured["limit"] == 10 and captured["offset"] == 5


class TestCategoriesPopulated:
    def test_list_populated(self, monkeypatch):
        cat = Categoria(
            id_categoria=uuid.uuid4(),
            nome_categoria="Informática",
            descricao_categoria="PCs e acessórios",
        )
        monkeypatch.setattr(
            categoria_repo, "list_categorias", lambda db: [cat]
        )
        r = client.get("/api/v1/categories")
        assert r.status_code == 200
        body = r.json()
        assert body[0]["nome_categoria"] == "Informática"
        assert set(body[0]) == {
            "id_categoria", "nome_categoria", "descricao_categoria"
        }
        _assert_no_sensitive_keys(body)

    def test_detail_populated_and_404(self, monkeypatch):
        cat = Categoria(
            id_categoria=uuid.uuid4(),
            nome_categoria="Casa",
            descricao_categoria=None,
        )
        monkeypatch.setattr(
            categoria_repo, "get_categoria", lambda db, cid: cat
        )
        r = client.get(f"/api/v1/categories/{cat.id_categoria}")
        assert r.status_code == 200
        assert r.json()["nome_categoria"] == "Casa"

        monkeypatch.setattr(
            categoria_repo, "get_categoria", lambda db, cid: None
        )
        r = client.get(f"/api/v1/categories/{uuid.uuid4()}")
        assert r.status_code == 404


class TestOpenAPI:
    def test_openapi_documents_public_routes(self):
        spec = app.openapi()
        paths = spec["paths"]
        assert "/api/v1/categories" in paths
        assert "/api/v1/categories/{categoria_id}" in paths
        assert "/api/v1/products" in paths
        assert "/api/v1/products/{produto_id}" in paths
        # only GET on public catalogue routes
        for path in (
            "/api/v1/categories",
            "/api/v1/categories/{categoria_id}",
            "/api/v1/products",
            "/api/v1/products/{produto_id}",
        ):
            assert set(paths[path]) == {"get"}, path
