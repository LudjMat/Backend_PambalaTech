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
    DateTime,
    ForeignKey,
    Index,
    String,
    func,
    text,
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
        # (usuario_id, proposito): lookup of a user's active code per purpose.
        Index("ix_codigo_usuario_purpose", "usuario_id", "proposito"),
        # data_expiracao: cleanup of expired codes.
        Index("ix_codigo_data_expiracao", "data_expiracao"),
        # Partial index over usable codes only (active and not yet consumed).
        Index(
            "ix_codigo_disponivel",
            "usuario_id",
            "proposito",
            postgresql_where=text("estado = true AND usado_em IS NULL"),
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
    # estado: activation flag only (true = not revoked). Consumption is
    # tracked unambiguously by usado_em; expiry by data_expiracao.
    estado: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )
    proposito: Mapped[str | None] = mapped_column(String(32))
    # Email address the code was actually sent to (normalized lowercase).
    # Set for EMAIL_VERIFICATION / PASSWORD_RESET; NULL for legacy rows,
    # PHONE_VERIFICATION (future) and any pre-0005 code — those can never
    # pass the email-binding check in the confirmation flows.
    email_destino: Mapped[str | None] = mapped_column(String(150))
    criado_em: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=func.now()
    )
    usado_em: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    usuario: Mapped["Usuario"] = relationship(back_populates="codigos")
