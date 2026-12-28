"""Model for table `codigo` (verification/recovery codes).

`proposito` was added in revision 0002: VARCHAR(32) NULL-able for legacy
compatibility, CHECK-limited to EMAIL_VERIFICATION / PHONE_VERIFICATION /
PASSWORD_RESET. Application code must always set a proposito on new rows.

`criado_em` and `usado_em` were added in revision 0004 for lifecycle tracking.
Application code must reject codes with proposito=NULL (legacy rows).
"""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    String,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class Codigo(Base):
    __tablename__ = "codigo"
    __table_args__ = (
        CheckConstraint(
            "proposito IS NULL OR proposito IN "
            "('EMAIL_VERIFICATION', 'PHONE_VERIFICATION', 'PASSWORD_RESET')",
            name="codigo_proposito_check",
        ),
    )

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
    proposito: Mapped[str | None] = mapped_column(String(32))
    criado_em: Mapped[datetime] = mapped_column(
        nullable=False, server_default=func.now()
    )
    usado_em: Mapped[datetime | None] = mapped_column(nullable=True)

    usuario: Mapped["Usuario"] = relationship(back_populates="codigos")
