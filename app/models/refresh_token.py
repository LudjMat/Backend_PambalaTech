"""Model for table `refresh_token` (opaque, rotating, revocable sessions).

Only the SHA-256 hash of each token is stored — never the token itself.
`familia` groups a rotation chain so a reused/revoked token can trigger
revocation of the whole family (reuse detection).
"""

import uuid
from datetime import datetime

from sqlalchemy import ForeignKey, Index, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class RefreshToken(Base):
    __tablename__ = "refresh_token"
    __table_args__ = (
        Index("ix_refresh_token_usuario_id", "usuario_id"),
        Index("ix_refresh_token_familia", "familia"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    usuario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("usuario.id", ondelete="CASCADE"),
        nullable=False,
    )
    token_hash: Mapped[str] = mapped_column(String(128), nullable=False, unique=True)
    expira_em: Mapped[datetime] = mapped_column(nullable=False)
    revogado_em: Mapped[datetime | None] = mapped_column()
    familia: Mapped[uuid.UUID] = mapped_column(Uuid, nullable=False)
    substitui_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid, ForeignKey("refresh_token.id"), nullable=True
    )
    criado_em: Mapped[datetime] = mapped_column(
        server_default=func.now(), nullable=False
    )
    ip: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(Text)

    usuario: Mapped["Usuario"] = relationship(back_populates="refresh_tokens")
    substitui: Mapped["RefreshToken | None"] = relationship(
        remote_side="RefreshToken.id"
    )
