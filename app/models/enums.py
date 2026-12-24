"""Python enums mirroring the PostgreSQL ENUM types in schema public.

`create_type=False` on the SQLAlchemy Enum columns prevents SQLAlchemy from
emitting CREATE TYPE / ALTER TYPE — the database enums already exist and
must never be modified by the application.
"""

import enum


class EstadoPedidoEnum(str, enum.Enum):
    PENDENTE = "PENDENTE"
    PAGO = "PAGO"
    EM_PREPARACAO = "EM_PREPARACAO"
    ENVIADO = "ENVIADO"
    ENTREGUE = "ENTREGUE"
    CANCELADO = "CANCELADO"


class FormaPagamentoEnum(str, enum.Enum):
    MULTICAIXA_EXPRESS = "MULTICAIXA_EXPRESS"
    TRANSFERENCIA_BANCARIA = "TRANSFERENCIA_BANCARIA"
    REFERENCIA_MULTICAIXA = "REFERENCIA_MULTICAIXA"
    DINHEIRO = "DINHEIRO"


class NivelAcessoEnum(str, enum.Enum):
    MODERADOR = "MODERADOR"
    ADMIN = "ADMIN"
    SUPER_ADMIN = "SUPER_ADMIN"


class TipoServicoEnum(str, enum.Enum):
    VENDA_DIRETA = "VENDA_DIRETA"
    LEILAO = "LEILAO"
    VENDA_E_LEILAO = "VENDA_E_LEILAO"
