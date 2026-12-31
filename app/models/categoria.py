"""Model for table `categoria`."""

import uuid

from sqlalchemy import Boolean, String, Text, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.types import Uuid

from app.core.database import Base


class Categoria(Base):
    __tablename__ = "categoria"
    __table_args__ = (
        UniqueConstraint("nome_categoria", name="categoria_nome_categoria_key"),
    )

    id_categoria: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    nome_categoria: Mapped[str] = mapped_column(String(100), nullable=False)
    descricao_categoria: Mapped[str | None] = mapped_column(Text)
    ativo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    produtos: Mapped[list["Produto"]] = relationship(back_populates="categoria")
