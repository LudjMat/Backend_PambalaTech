"""Model for table `item_pedido` — composite PK (pedido_id, produto_id)."""

import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Integer, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class ItemPedido(Base):
    __tablename__ = "item_pedido"
    __table_args__ = (
        CheckConstraint("quantidade > 0", name="item_pedido_quantidade_check"),
    )

    pedido_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("pedido.id_pedido", ondelete="CASCADE"),
        primary_key=True,
    )
    produto_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("produto.id", ondelete="RESTRICT"),
        primary_key=True,
    )
    quantidade: Mapped[int] = mapped_column(Integer, nullable=False)
    preco_unitario: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    pedido: Mapped["Pedido"] = relationship(back_populates="itens")
    produto: Mapped["Produto"] = relationship(back_populates="itens_pedido")
