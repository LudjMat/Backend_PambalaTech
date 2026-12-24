"""Model for table `vendedor` — role table: PK is also FK to usuario.id."""

import uuid

from sqlalchemy import ForeignKey, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.types import Uuid

from app.core.database import Base
from app.models.enums import TipoServicoEnum


class Vendedor(Base):
    __tablename__ = "vendedor"
    __table_args__ = (UniqueConstraint("nif", name="vendedor_nif_key"),)

    usuario_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("usuario.id", ondelete="CASCADE"),
        primary_key=True,
    )
    nif: Mapped[str] = mapped_column(String(30), nullable=False)
    doc_img: Mapped[str | None] = mapped_column(Text)
    whatsapp: Mapped[str | None] = mapped_column(Text)
    tipo_servico: Mapped[TipoServicoEnum] = mapped_column(
        ENUM(
            TipoServicoEnum,
            name="tipo_servico_enum",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=TipoServicoEnum.VENDA_E_LEILAO,
        server_default="VENDA_E_LEILAO",
    )

    usuario: Mapped["Usuario"] = relationship(back_populates="vendedor")
    produtos: Mapped[list["Produto"]] = relationship(back_populates="vendedor")
