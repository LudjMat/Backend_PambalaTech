"""ORM models mirroring the existing `pambalatech` PostgreSQL schema.

Importing this package registers every model on `Base.metadata`.
DO NOT run Alembic autogenerate until migrations/env.py is updated
(target_metadata is intentionally None — see migrations/README).
"""

from app.models.admin import Admin
from app.models.avaliacao import Avaliacao
from app.models.categoria import Categoria
from app.models.cliente import Cliente
from app.models.codigo import Codigo
from app.models.enums import (
    EstadoPedidoEnum,
    FormaPagamentoEnum,
    NivelAcessoEnum,
    TipoServicoEnum,
)
from app.models.item_pedido import ItemPedido
from app.models.leilao import Leilao
from app.models.pedido import Pedido
from app.models.produto import Produto
from app.models.refresh_token import RefreshToken
from app.models.produto_leilao import ProdutoLeilao
from app.models.produto_venda import ProdutoVenda
from app.models.rate_limit import RateLimit
from app.models.usuario import Usuario
from app.models.vendedor import Vendedor

__all__ = [
    "Admin",
    "Avaliacao",
    "Categoria",
    "Cliente",
    "Codigo",
    "EstadoPedidoEnum",
    "FormaPagamentoEnum",
    "ItemPedido",
    "Leilao",
    "NivelAcessoEnum",
    "Pedido",
    "Produto",
    "ProdutoLeilao",
    "ProdutoVenda",
    "RateLimit",
    "RefreshToken",
    "TipoServicoEnum",
    "Usuario",
    "Vendedor",
]
