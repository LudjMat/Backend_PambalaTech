"""Model for table `codigo` (verification/recovery codes)."""

import uuid
from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, String, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class Codigo(Base):
    __tablename__ = "codigo"

    id_codigo: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    usuario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("usuario.id", ondelete="CASCADE"),
        nullable=False,
    )
    codigo_hash: Mapped[str] = mapped_column(String(255), nullable=False)
    data_expiracao: Mapped[datetime] = mapped_column(nullable=False)
    estado: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    usuario: Mapped["Usuario"] = relationship(back_populates="codigos")
