"""Semantic tests for the `modalidade` filter — isolated test database.

Creates `pambalatech_test` on the same PostgreSQL server (the DB user is a
superuser), builds the schema from Base.metadata and seeds fixture rows.
The PRODUCTION `pambalatech` database is never written to: every fixture
and assertion runs against the test database only.
"""

import uuid
from datetime import datetime
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

import app.models  # noqa: F401 - register metadata
from tests.dbutils import stamp_alembic_head
from app.core.config import settings
from app.core.database import Base, get_db
from app.main import app
from app.models.categoria import Categoria
from app.models.enums import FormaPagamentoEnum, TipoServicoEnum
from app.models.produto import Produto
from app.models.produto_leilao import ProdutoLeilao
from app.models.produto_venda import ProdutoVenda
from app.models.usuario import Usuario
from app.models.vendedor import Vendedor
from app.repositories import produto as produto_repo

TEST_DB_NAME = "pambalatech_test"

ENUM_DEFS = {
    "estado_pedido_enum": [
        "PENDENTE", "PAGO", "EM_PREPARACAO", "ENVIADO", "ENTREGUE", "CANCELADO",
    ],
    "forma_pagamento_enum": [
        "MULTICAIXA_EXPRESS", "TRANSFERENCIA_BANCARIA",
        "REFERENCIA_MULTICAIXA", "DINHEIRO",
    ],
    "nivel_acesso_enum": ["MODERADOR", "ADMIN", "SUPER_ADMIN"],
    "tipo_servico_enum": ["VENDA_DIRETA", "LEILAO", "VENDA_E_LEILAO"],
}


def _test_db_url():
    return make_url(settings.DATABASE_URL).set(database=TEST_DB_NAME)


@pytest.fixture(scope="module")
def test_session():
    """Create pambalatech_test, build schema, seed fixtures, yield Session."""
    admin_engine = create_engine(
        make_url(settings.DATABASE_URL).set(database="postgres"),
        isolation_level="AUTOCOMMIT",
    )
    with admin_engine.connect() as conn:
        exists = conn.execute(
            text("select 1 from pg_database where datname=:n"),
            {"n": TEST_DB_NAME},
        ).scalar()
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{TEST_DB_NAME}"'))
    admin_engine.dispose()

    engine = create_engine(_test_db_url())
    with engine.connect() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
        conn.commit()
    with engine.begin() as conn:
        for name, labels in ENUM_DEFS.items():
            labels_sql = ", ".join(f"'{l}'" for l in labels)
            conn.execute(text(f"CREATE TYPE public.{name} AS ENUM ({labels_sql})"))
    Base.metadata.create_all(engine)
    stamp_alembic_head(
        _test_db_url().render_as_string(hide_password=False)
    )

    session = Session(engine)
    _seed(session)
    session.commit()
    yield session
    session.close()
    engine.dispose()


def _seed(db: Session) -> None:
    cat_tel = Categoria(nome_categoria="Telefonia", descricao_categoria=None)
    cat_info = Categoria(nome_categoria="Informatica", descricao_categoria=None)
    db.add_all([cat_tel, cat_info])
    db.flush()

    u1 = Usuario(
        nome="Vend A", numero_telefone="+244900000001", email="a@test.com",
        palavra_passe="x", data_criacao=datetime(2026, 1, 1).date(),
    )
    u2 = Usuario(
        nome="Vend B", numero_telefone="+244900000002", email="b@test.com",
        palavra_passe="x", data_criacao=datetime(2026, 1, 1).date(),
    )
    db.add_all([u1, u2])
    db.flush()

    # v1 declares VENDA_DIRETA only; v2 declares VENDA_E_LEILAO
    v1 = Vendedor(usuario_id=u1.id, nif="NIF001",
                  tipo_servico=TipoServicoEnum.VENDA_DIRETA)
    v2 = Vendedor(usuario_id=u2.id, nif="NIF002",
                  tipo_servico=TipoServicoEnum.VENDA_E_LEILAO)
    db.add_all([v1, v2])
    db.flush()

    def prod(nome, cat, vend):
        return Produto(
            vendedor_id=vend.usuario_id, categoria_id=cat.id_categoria,
            nome_produto=nome, quant=1,
            forma_pagamento=FormaPagamentoEnum.MULTICAIXA_EXPRESS,
        )

    p1 = prod("iPhone 12", cat_tel, v1)          # venda only, seller=VENDA_DIRETA
    p2 = prod("Galaxy S22", cat_tel, v2)         # leilao only, seller=AMBOS
    p3 = prod("Xiaomi Redmi", cat_info, v2)      # BOTH, seller=AMBOS
    p4 = prod("Notebook Dell", cat_info, v1)     # leilao only, seller=VENDA_DIRETA
    db.add_all([p1, p2, p3, p4])
    db.flush()

    for p in (p1, p3):
        db.add(ProdutoVenda(produto_id=p.id, preco=Decimal("100.00")))
    for p in (p2, p3, p4):
        db.add(ProdutoLeilao(
            produto_id=p.id, preco_inicial=Decimal("50.00"),
            diretrizes=None,
            data_inicio=datetime(2026, 2, 1), data_fim=datetime(2026, 2, 10),
        ))
    db.flush()
    # stash ids on the session for assertions
    db.info["ids"] = {"p1": p1.id, "p2": p2.id, "p3": p3.id, "p4": p4.id,
                      "cat_tel": cat_tel.id_categoria, "cat_info": cat_info.id_categoria}


def _names(produtos):
    return sorted(p.nome_produto for p in produtos)


class TestModalidadeRepository:
    def test_venda_direta(self, test_session):
        res = produto_repo.list_produtos(test_session, modalidade="VENDA_DIRETA")
        assert _names(res) == ["Xiaomi Redmi", "iPhone 12"]

    def test_leilao(self, test_session):
        res = produto_repo.list_produtos(test_session, modalidade="LEILAO")
        assert _names(res) == ["Galaxy S22", "Notebook Dell", "Xiaomi Redmi"]

    def test_sem_modalidade_devolve_tudo(self, test_session):
        res = produto_repo.list_produtos(test_session)
        assert len(res) == 4

    def test_vendedor_ambos_mas_produto_so_leilao(self, test_session):
        """Galaxy S22: vendedor aceita ambos, produto só tem leilão."""
        res = produto_repo.list_produtos(test_session, modalidade="VENDA_DIRETA")
        assert "Galaxy S22" not in _names(res)
        res = produto_repo.list_produtos(test_session, modalidade="LEILAO")
        assert "Galaxy S22" in _names(res)

    def test_sem_duplicados(self, test_session):
        """Produto com ambas as modalidades aparece uma única vez."""
        res = produto_repo.list_produtos(test_session)
        ids = [p.id for p in res]
        assert len(ids) == len(set(ids)) == 4
        res_both = produto_repo.list_produtos(test_session, modalidade="LEILAO")
        xiaomi = [p for p in res_both if p.nome_produto == "Xiaomi Redmi"]
        assert len(xiaomi) == 1

    def test_combinacao_modalidade_categoria_busca_paginacao(self, test_session):
        ids = test_session.info["ids"]
        # VENDA_DIRETA + categoria Telefonia -> só iPhone 12
        res = produto_repo.list_produtos(
            test_session, modalidade="VENDA_DIRETA",
            categoria_id=ids["cat_tel"],
        )
        assert _names(res) == ["iPhone 12"]

        # + busca textual
        res = produto_repo.list_produtos(
            test_session, modalidade="VENDA_DIRETA", busca="xiaomi",
        )
        assert _names(res) == ["Xiaomi Redmi"]

        # paginação: ordenação por nome (collation C: 'X' < 'i');
        # VENDA_DIRETA ordenado = ["Xiaomi Redmi", "iPhone 12"]
        page1 = produto_repo.list_produtos(
            test_session, modalidade="VENDA_DIRETA", limit=1, offset=0)
        page2 = produto_repo.list_produtos(
            test_session, modalidade="VENDA_DIRETA", limit=1, offset=1)
        assert _names(page1) == ["Xiaomi Redmi"]
        assert _names(page2) == ["iPhone 12"]

    def test_sql_uses_exists_not_join(self, test_session):
        """Sanity: generated SQL contains EXISTS, no JOIN on vendedor."""
        from sqlalchemy.dialects import postgresql
        captured = []

        def _before(conn, cursor, statement, parameters, context, executemany):
            captured.append(statement)

        from sqlalchemy import event
        event.listen(test_session.get_bind(), "before_cursor_execute", _before)
        try:
            produto_repo.list_produtos(test_session, modalidade="LEILAO")
        finally:
            event.remove(test_session.get_bind(), "before_cursor_execute", _before)
        sql = " ".join(captured).upper()
        assert "EXISTS" in sql
        assert "JOIN VENDEDOR" not in sql


@pytest.fixture()
def api_client(test_session):
    """TestClient whose get_db yields the isolated test session."""
    def override():
        yield test_session

    app.dependency_overrides[get_db] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestModalidadeEndpoint:
    def test_modalidade_venda_direta(self, api_client):
        r = api_client.get("/api/v1/products", params={"modalidade": "VENDA_DIRETA"})
        assert r.status_code == 200
        assert sorted(p["nome_produto"] for p in r.json()) == [
            "Xiaomi Redmi", "iPhone 12"]

    def test_modalidade_leilao(self, api_client):
        r = api_client.get("/api/v1/products", params={"modalidade": "LEILAO"})
        assert r.status_code == 200
        assert sorted(p["nome_produto"] for p in r.json()) == [
            "Galaxy S22", "Notebook Dell", "Xiaomi Redmi"]

    def test_sem_modalidade(self, api_client):
        r = api_client.get("/api/v1/products")
        assert r.status_code == 200
        assert len(r.json()) == 4

    def test_modalidade_invalida_422(self, api_client):
        for bad in ("VENDA", "AMBOS", "venda_direta", "leilao "):
            r = api_client.get("/api/v1/products", params={"modalidade": bad})
            assert r.status_code == 422, bad

    def test_modalidade_antigo_param_removido(self, api_client):
        """tipo_servico is no longer a filter parameter."""
        r = api_client.get(
            "/api/v1/products", params={"tipo_servico": "VENDA_DIRETA"})
        # unknown query params are ignored by FastAPI -> still 200, all rows
        assert r.status_code == 200
        assert len(r.json()) == 4

    def test_openapi_modalidade_enum(self):
        spec = app.openapi()
        params = spec["paths"]["/api/v1/products"]["get"]["parameters"]
        mod = next(p for p in params if p["name"] == "modalidade")
        assert mod["in"] == "query"
        schema = mod["schema"]
        # Literal -> enum in OpenAPI (inside anyOf for the optional param)
        variants = schema.get("anyOf") or [schema]
        enum_vals = next(
            v["enum"] for v in variants if isinstance(v, dict) and "enum" in v
        )
        assert set(enum_vals) == {"VENDA_DIRETA", "LEILAO"}
        assert "tipo_servico" not in {p["name"] for p in params}
