"""Model for table `cliente` — role table: PK is also FK to usuario.id."""

import uuid

from sqlalchemy import ForeignKey, String, Text
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class Cliente(Base):
    __tablename__ = "cliente"

    usuario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("usuario.id", ondelete="CASCADE"),
        primary_key=True,
    )
    local_entrega: Mapped[str | None] = mapped_column(Text)
    carteira_leilao: Mapped[str | None] = mapped_column(String(100))

    usuario: Mapped["Usuario"] = relationship(back_populates="cliente")
    pedidos: Mapped[list["Pedido"]] = relationship(back_populates="cliente")
    avaliacoes: Mapped[list["Avaliacao"]] = relationship(back_populates="cliente")
    leiloes: Mapped[list["Leilao"]] = relationship(back_populates="cliente")
