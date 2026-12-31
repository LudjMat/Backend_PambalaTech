"""Model for table `produto`."""

import uuid

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.types import Uuid

from app.core.database import Base
from app.models.enums import FormaPagamentoEnum


class Produto(Base):
    __tablename__ = "produto"
    __table_args__ = (
        CheckConstraint("quant >= 0", name="produto_quant_check"),
        Index("idx_produto_vendedor", "vendedor_id"),
        Index("idx_produto_categoria", "categoria_id"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    vendedor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid, ForeignKey("vendedor.usuario_id", ondelete="CASCADE"), nullable=False
    )
    categoria_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("categoria.id_categoria", ondelete="RESTRICT"),
        nullable=False,
    )
    nome_produto: Mapped[str] = mapped_column(String(150), nullable=False)
    tag: Mapped[str | None] = mapped_column(String(100))
    imagem: Mapped[str | None] = mapped_column(Text)
    quant: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    descricao: Mapped[str | None] = mapped_column(Text)
    forma_pagamento: Mapped[FormaPagamentoEnum] = mapped_column(
        ENUM(
            FormaPagamentoEnum,
            name="forma_pagamento_enum",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=FormaPagamentoEnum.MULTICAIXA_EXPRESS,
        server_default="MULTICAIXA_EXPRESS",
    )
    ativo: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True, server_default="true"
    )

    vendedor: Mapped["Vendedor"] = relationship(back_populates="produtos")
    categoria: Mapped["Categoria"] = relationship(back_populates="produtos")
    venda: Mapped["ProdutoVenda"] = relationship(
        back_populates="produto", uselist=False
    )
    leilao: Mapped["ProdutoLeilao"] = relationship(
        back_populates="produto", uselist=False
    )
    itens_pedido: Mapped[list["ItemPedido"]] = relationship(
        back_populates="produto"
    )
    avaliacoes: Mapped[list["Avaliacao"]] = relationship(back_populates="produto")
