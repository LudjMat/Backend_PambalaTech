"""Model for table `admin` — role table: PK is also FK to usuario.id."""

import uuid

from sqlalchemy import ForeignKey
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.types import Uuid

from app.core.database import Base
from app.models.enums import NivelAcessoEnum


class Admin(Base):
    __tablename__ = "admin"

    usuario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("usuario.id", ondelete="CASCADE"),
        primary_key=True,
    )
    nivel_acesso: Mapped[NivelAcessoEnum] = mapped_column(
        ENUM(
            NivelAcessoEnum,
            name="nivel_acesso_enum",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=NivelAcessoEnum.ADMIN,
        server_default="ADMIN",
    )

    usuario: Mapped["Usuario"] = relationship(back_populates="admin")
