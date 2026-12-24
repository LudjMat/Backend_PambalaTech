"""Model for table `avaliacao` (product review)."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    Index,
    Numeric,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class Avaliacao(Base):
    __tablename__ = "avaliacao"
    __table_args__ = (
        CheckConstraint(
            "valor_avaliacao >= 0 AND valor_avaliacao <= 5",
            name="avaliacao_valor_avaliacao_check",
        ),
        Index("idx_avaliacao_produto", "produto_id"),
    )

    id_avaliacao: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    cliente_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("cliente.usuario_id", ondelete="CASCADE"),
        nullable=False,
    )
    produto_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("produto.id", ondelete="CASCADE"),
        nullable=False,
    )
    comentario: Mapped[str | None] = mapped_column(Text)
    valor_avaliacao: Mapped[Decimal] = mapped_column(Numeric(3, 1), nullable=False)
    data_avaliacao: Mapped[date] = mapped_column(
        Date, nullable=False, server_default=func.current_date()
    )

    cliente: Mapped["Cliente"] = relationship(back_populates="avaliacoes")
    produto: Mapped["Produto"] = relationship(back_populates="avaliacoes")
