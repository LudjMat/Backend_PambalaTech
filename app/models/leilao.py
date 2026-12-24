"""Model for table `leilao` (auction bid/record linked to produto_leilao)."""

import uuid
from decimal import Decimal

from sqlalchemy import ForeignKey, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class Leilao(Base):
    __tablename__ = "leilao"

    id_leilao: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    produto_leilao_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("produto_leilao.produto_id", ondelete="CASCADE"),
        nullable=False,
    )
    cliente_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("cliente.usuario_id", ondelete="CASCADE"),
        nullable=False,
    )
    lance_inicial: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    lance_final: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)

    produto_leilao: Mapped["ProdutoLeilao"] = relationship(
        back_populates="leiloes"
    )
    cliente: Mapped["Cliente"] = relationship(back_populates="leiloes")
