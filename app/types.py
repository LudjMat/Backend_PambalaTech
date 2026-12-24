"""Shared public type aliases (not DB enums)."""

from typing import Literal

# Concrete sales modality of a product, derived from produto_venda /
# produto_leilao — NOT vendedor.tipo_servico (which is the seller's
# advertised capability, not the product's actual modality).
ModalidadeProduto = Literal["VENDA_DIRETA", "LEILAO"]
