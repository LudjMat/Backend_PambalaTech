"""Model for table `produto_venda` — 1:1 extension of produto (direct sale)."""

import uuid
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class ProdutoVenda(Base):
    __tablename__ = "produto_venda"
    __table_args__ = (
        CheckConstraint("preco >= 0", name="produto_venda_preco_check"),
    )

    produto_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("produto.id", ondelete="CASCADE"),
        primary_key=True,
    )
    preco: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    produto: Mapped["Produto"] = relationship(back_populates="venda")
