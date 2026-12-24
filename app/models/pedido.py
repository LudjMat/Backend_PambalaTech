"""Model for table `pedido`."""

import uuid
from datetime import date
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, Index, Numeric, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.dialects.postgresql import ENUM
from sqlalchemy.types import Uuid

from app.core.database import Base
from app.models.enums import EstadoPedidoEnum


class Pedido(Base):
    __tablename__ = "pedido"
    __table_args__ = (Index("idx_pedido_cliente", "cliente_id"),)

    id_pedido: Mapped[uuid.UUID] = mapped_column(
        Uuid, primary_key=True, server_default=func.gen_random_uuid()
    )
    cliente_id: Mapped[uuid.UUID] = mapped_column(
        Uuid,
        ForeignKey("cliente.usuario_id", ondelete="RESTRICT"),
        nullable=False,
    )
    data_pedido: Mapped[date] = mapped_column(
        Date, nullable=False, server_default=func.current_date()
    )
    valor_total: Mapped[Decimal] = mapped_column(
        Numeric(12, 2), nullable=False, default=Decimal("0.00")
    )
    estado: Mapped[EstadoPedidoEnum] = mapped_column(
        ENUM(
            EstadoPedidoEnum,
            name="estado_pedido_enum",
            create_type=False,
            values_callable=lambda e: [m.value for m in e],
        ),
        nullable=False,
        default=EstadoPedidoEnum.PENDENTE,
        server_default="PENDENTE",
    )

    cliente: Mapped["Cliente"] = relationship(back_populates="pedidos")
    itens: Mapped[list["ItemPedido"]] = relationship(
        back_populates="pedido", cascade="all, delete-orphan"
    )
