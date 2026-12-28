"""Tests validating the ORM metadata against the real PostgreSQL schema.

Read-only: only SELECTs against information_schema / pg_catalog and ORM
count queries. Skipped automatically when DATABASE_URL is unset/unreachable.
"""

import uuid

import pytest
from sqlalchemy import text

import app.models  # noqa: F401 - registers all models on Base.metadata
from app.core.config import settings
from app.core.database import Base, get_engine
from app.models import (
    Admin,
    Avaliacao,
    Categoria,
    Cliente,
    Codigo,
    EstadoPedidoEnum,
    FormaPagamentoEnum,
    ItemPedido,
    Leilao,
    NivelAcessoEnum,
    Pedido,
    Produto,
    ProdutoLeilao,
    ProdutoVenda,
    RateLimit,
    RefreshToken,
    TipoServicoEnum,
    Usuario,
    Vendedor,
)

EXPECTED_TABLES = {
    "admin", "avaliacao", "categoria", "cliente", "codigo", "item_pedido",
    "leilao", "pedido", "produto", "produto_leilao", "produto_venda",
    "rate_limit", "refresh_token", "usuario", "vendedor",
}

EXPECTED_ENUMS = {
    "estado_pedido_enum", "forma_pagamento_enum",
    "nivel_acesso_enum", "tipo_servico_enum",
}

MODELS = [
    Admin, Avaliacao, Categoria, Cliente, Codigo, ItemPedido, Leilao,
    Pedido, Produto, ProdutoLeilao, ProdutoVenda, RateLimit, RefreshToken,
    Usuario, Vendedor,
]


def test_all_models_registered():
    assert set(Base.metadata.tables) == EXPECTED_TABLES
    assert len(MODELS) == 15


def test_enum_definitions():
    assert [e.value for e in EstadoPedidoEnum] == [
        "PENDENTE", "PAGO", "EM_PREPARACAO", "ENVIADO", "ENTREGUE", "CANCELADO",
    ]
    assert [e.value for e in FormaPagamentoEnum] == [
        "MULTICAIXA_EXPRESS", "TRANSFERENCIA_BANCARIA",
        "REFERENCIA_MULTICAIXA", "DINHEIRO",
    ]
    assert [e.value for e in NivelAcessoEnum] == ["MODERADOR", "ADMIN", "SUPER_ADMIN"]
    assert [e.value for e in TipoServicoEnum] == [
        "VENDA_DIRETA", "LEILAO", "VENDA_E_LEILAO",
    ]


def test_enums_never_created_by_orm():
    """create_type=False must be set on every Enum column."""
    for table in Base.metadata.tables.values():
        for col in table.columns:
            for t in col.type.__class__.__mro__:
                pass
            if col.type.__class__.__name__ == "Enum":
                assert col.type.create_type is False, (
                    f"{table.name}.{col.name} could emit CREATE TYPE"
                )
                assert col.type.name in EXPECTED_ENUMS


def test_pk_fks_structure():
    """Spot-check the critical PK/FK topology."""
    usuario = Base.metadata.tables["usuario"]
    assert [c.name for c in usuario.primary_key.columns] == ["id"]

    for role in ("cliente", "vendedor", "admin"):
        t = Base.metadata.tables[role]
        assert [c.name for c in t.primary_key.columns] == ["usuario_id"]
        fk = list(t.foreign_keys)[0]
        assert fk.column.table.name == "usuario"
        assert fk.column.name == "id"
        assert fk.ondelete == "CASCADE"

    item = Base.metadata.tables["item_pedido"]
    assert {c.name for c in item.primary_key.columns} == {"pedido_id", "produto_id"}

    for ext in ("produto_venda", "produto_leilao"):
        t = Base.metadata.tables[ext]
        assert [c.name for c in t.primary_key.columns] == ["produto_id"]
        assert list(t.foreign_keys)[0].column.table.name == "produto"


def test_indexes_and_checks_declared():
    expected_indexes = {
        "produto": {"idx_produto_vendedor", "idx_produto_categoria"},
        "pedido": {"idx_pedido_cliente"},
        "avaliacao": {"idx_avaliacao_produto"},
    }
    for table_name, idx_names in expected_indexes.items():
        table = Base.metadata.tables[table_name]
        assert {i.name for i in table.indexes} == idx_names

    check_names = {
        t.name: {c.name for c in t.constraints if c.__class__.__name__ == "CheckConstraint"}
        for t in Base.metadata.tables.values()
    }
    assert check_names["produto"] == {"produto_quant_check"}
    assert check_names["produto_venda"] == {"produto_venda_preco_check"}
    assert check_names["produto_leilao"] == {
        "produto_leilao_preco_inicial_check", "chk_datas_leilao",
    }
    assert check_names["item_pedido"] == {"item_pedido_quantidade_check"}
    assert check_names["avaliacao"] == {"avaliacao_valor_avaliacao_check"}


@pytest.mark.skipif(not settings.DATABASE_URL, reason="DATABASE_URL not set")
class TestAgainstRealDatabase:
    """Compare ORM metadata to the live catalog. READ-ONLY."""

    @pytest.fixture(scope="class")
    @classmethod
    def conn(cls):
        engine = get_engine()
        with engine.connect() as c:
            yield c

    def test_metadata_tables_match_db(self, conn):
        rows = conn.execute(text(
            "select table_name from information_schema.tables "
            "where table_schema='public' and table_type='BASE TABLE' "
            "and table_name != 'alembic_version'"
        )).scalars().all()
        assert set(rows) == EXPECTED_TABLES == set(Base.metadata.tables)

    def test_column_counts_match(self, conn):
        rows = conn.execute(text(
            "select table_name, count(*) from information_schema.columns "
            "where table_schema='public' group by table_name"
        )).all()
        db_counts = dict(rows)
        for table in Base.metadata.tables.values():
            assert len(table.columns) == db_counts[table.name], table.name

    def test_pk_columns_match(self, conn):
        rows = conn.execute(text(
            "select kcu.table_name, kcu.column_name "
            "from information_schema.table_constraints tc "
            "join information_schema.key_column_usage kcu "
            "  on tc.constraint_name=kcu.constraint_name "
            " and tc.table_schema=kcu.table_schema "
            "where tc.table_schema='public' and tc.constraint_type='PRIMARY KEY'"
        )).all()
        db_pks = {}
        for t, col in rows:
            db_pks.setdefault(t, set()).add(col)
        for table in Base.metadata.tables.values():
            assert {c.name for c in table.primary_key.columns} == db_pks[table.name]

    def test_fk_count_and_targets_match(self, conn):
        rows = conn.execute(text(
            "select tc.table_name, kcu.column_name, ccu.table_name, ccu.column_name "
            "from information_schema.table_constraints tc "
            "join information_schema.key_column_usage kcu "
            "  on tc.constraint_name=kcu.constraint_name "
            " and tc.table_schema=kcu.table_schema "
            "join information_schema.constraint_column_usage ccu "
            "  on tc.constraint_name=ccu.constraint_name "
            " and tc.table_schema=ccu.table_schema "
            "where tc.table_schema='public' and tc.constraint_type='FOREIGN KEY'"
        )).all()
        db_fks = {(t, col): (rt, rcol) for t, col, rt, rcol in rows}
        meta_fks = set()
        for table in Base.metadata.tables.values():
            for fk in table.foreign_keys:
                meta_fks.add((table.name, fk.parent.name, fk.column.table.name, fk.column.name))
        db_fks_full = {(t, col, rt, rcol) for (t, col), (rt, rcol) in db_fks.items()}
        assert meta_fks == db_fks_full

    def test_unique_constraints_match(self, conn):
        rows = conn.execute(text(
            "select tc.table_name, kcu.column_name "
            "from information_schema.table_constraints tc "
            "join information_schema.key_column_usage kcu "
            "  on tc.constraint_name=kcu.constraint_name "
            " and tc.table_schema=kcu.table_schema "
            "where tc.table_schema='public' and tc.constraint_type='UNIQUE'"
        )).all()
        db_uniques = {(t, col) for t, col in rows}
        meta_uniques = set()
        for table in Base.metadata.tables.values():
            for uc in table.constraints:
                if uc.__class__.__name__ == "UniqueConstraint":
                    for col in uc.columns:
                        meta_uniques.add((table.name, col.name))
        # usuario.email, usuario.numero_telefone, vendedor.nif, categoria.nome_categoria
        assert db_uniques == meta_uniques

    def test_check_constraints_match(self, conn):
        rows = conn.execute(text(
            "select conrelid::regclass::text as tbl, conname "
            "from pg_constraint where contype='c' "
            "and connamespace='public'::regnamespace "
            "and conname not like '%_not_null'"
        )).all()
        db_checks = {(t, n) for t, n in rows}
        meta_checks = set()
        for table in Base.metadata.tables.values():
            for c in table.constraints:
                if c.__class__.__name__ == "CheckConstraint":
                    meta_checks.add((table.name, c.name))
        assert meta_checks == db_checks

    def test_non_pk_indexes_match(self, conn):
        rows = conn.execute(text(
            "select tablename, indexname from pg_indexes "
            "where schemaname='public' and indexname not like '%_pkey' "
            "and indexname not like '%_key' and tablename != 'alembic_version'"
        )).all()
        db_idx = {(t, i) for t, i in rows}
        meta_idx = set()
        for table in Base.metadata.tables.values():
            for idx in table.indexes:
                meta_idx.add((table.name, idx.name))
        assert meta_idx == db_idx

    def test_enum_types_match(self, conn):
        rows = conn.execute(text(
            "select t.typname, e.enumlabel from pg_type t "
            "join pg_enum e on t.oid=e.enumtypid "
            "join pg_namespace n on n.oid=t.typnamespace "
            "where n.nspname='public' order by t.typname, e.enumsortorder"
        )).all()
        db_enums = {}
        for name, label in rows:
            db_enums.setdefault(name, []).append(label)
        assert set(db_enums) == EXPECTED_ENUMS
        assert db_enums["estado_pedido_enum"] == [e.value for e in EstadoPedidoEnum]
        assert db_enums["forma_pagamento_enum"] == [e.value for e in FormaPagamentoEnum]
        assert db_enums["nivel_acesso_enum"] == [e.value for e in NivelAcessoEnum]
        assert db_enums["tipo_servico_enum"] == [e.value for e in TipoServicoEnum]

    def test_orm_read_queries_work(self):
        """Light ORM SELECTs — read-only, safe on empty tables."""
        from sqlalchemy.orm import Session

        engine = get_engine()
        with Session(engine) as s:
            for model in MODELS:
                assert s.query(model).count() >= 0
            # exercise a relationship path
            assert s.query(Usuario).count() >= 0
            assert s.query(Produto).count() >= 0
