"""Model for table `produto_leilao` — 1:1 extension of produto (auction)."""

import uuid
from datetime import datetime
from decimal import Decimal

from sqlalchemy import CheckConstraint, ForeignKey, Numeric, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class ProdutoLeilao(Base):
    __tablename__ = "produto_leilao"
    __table_args__ = (
        CheckConstraint("preco_inicial >= 0", name="produto_leilao_preco_inicial_check"),
        CheckConstraint("data_fim > data_inicio", name="chk_datas_leilao"),
    )

    produto_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("produto.id", ondelete="CASCADE"),
        primary_key=True,
    )
    preco_inicial: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    diretrizes: Mapped[str | None] = mapped_column(Text)
    data_inicio: Mapped[datetime] = mapped_column(nullable=False)
    data_fim: Mapped[datetime] = mapped_column(nullable=False)

    produto: Mapped["Produto"] = relationship(back_populates="leilao")
    leiloes: Mapped[list["Leilao"]] = relationship(back_populates="produto_leilao")
