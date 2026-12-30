"""Model for table `usuario` (root entity)."""

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class Usuario(Base):
    __tablename__ = "usuario"
    __table_args__ = (
        UniqueConstraint("email", name="usuario_email_key"),
        UniqueConstraint("numero_telefone", name="usuario_numero_telefone_key"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    nome: Mapped[str] = mapped_column(String(150), nullable=False)
    numero_telefone: Mapped[str] = mapped_column(String(25), nullable=False)
    email: Mapped[str] = mapped_column(String(150), nullable=False)
    foto: Mapped[str | None] = mapped_column(Text)
    data_criacao: Mapped[date] = mapped_column(
        Date, nullable=False, server_default=func.current_date()
    )
    endereco: Mapped[str | None] = mapped_column(Text)
    palavra_passe: Mapped[str] = mapped_column(String(255), nullable=False)
    # NULL = email not verified. Never auto-set by migrations; only the
    # legitimate EMAIL_VERIFICATION flow may populate it.
    email_verificado_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    cliente: Mapped["Cliente"] = relationship(back_populates="usuario", uselist=False)
    vendedor: Mapped["Vendedor"] = relationship(back_populates="usuario", uselist=False)
    admin: Mapped["Admin"] = relationship(back_populates="usuario", uselist=False)
    codigos: Mapped[list["Codigo"]] = relationship(back_populates="usuario")
    refresh_tokens: Mapped[list["RefreshToken"]] = relationship()
