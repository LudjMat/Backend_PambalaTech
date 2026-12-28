"""auth prep: refresh_token table + codigo.proposito

Revision ID: 0002_auth_prep
Revises: 0001_baseline
Create Date: 2026-12-24

Creates `refresh_token` (opaque rotating refresh tokens, stored hashed)
and adds `codigo.proposito` (VARCHAR(32) NULL for legacy rows, CHECK-limited
to EMAIL_VERIFICATION / PHONE_VERIFICATION / PASSWORD_RESET).
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002_auth_prep"
down_revision: Union[str, Sequence[str], None] = "0001_baseline"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "refresh_token",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False,
                  server_default=sa.text("gen_random_uuid()")),
        sa.Column("usuario_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("token_hash", sa.String(length=128), nullable=False),
        sa.Column("expira_em", sa.DateTime(), nullable=False),
        sa.Column("revogado_em", sa.DateTime(), nullable=True),
        sa.Column("familia", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("substitui_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("criado_em", sa.DateTime(), nullable=False,
                  server_default=sa.func.now()),
        sa.Column("ip", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(["usuario_id"], ["usuario.id"],
                                ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["substitui_id"], ["refresh_token.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("token_hash", name="refresh_token_token_hash_key"),
    )
    op.create_index("ix_refresh_token_usuario_id", "refresh_token", ["usuario_id"])
    op.create_index("ix_refresh_token_familia", "refresh_token", ["familia"])

    op.add_column(
        "codigo",
        sa.Column("proposito", sa.String(length=32), nullable=True),
    )
    op.create_check_constraint(
        "codigo_proposito_check",
        "codigo",
        "proposito IS NULL OR proposito IN "
        "('EMAIL_VERIFICATION', 'PHONE_VERIFICATION', 'PASSWORD_RESET')",
    )


def downgrade() -> None:
    op.drop_constraint("codigo_proposito_check", "codigo", type_="check")
    op.drop_column("codigo", "proposito")
    op.drop_index("ix_refresh_token_familia", table_name="refresh_token")
    op.drop_index("ix_refresh_token_usuario_id", table_name="refresh_token")
    op.drop_table("refresh_token")
