"""codigo refactor: timestamps, indexes + usuario.email_verificado_em

Revision ID: 0004_codigo_usuario_refactor
Revises: 0003_rate_limit
Create Date: 2026-12-24

Adds criado_em and usado_em to codigo for better lifecycle tracking.
Adds indexes for performance (usuario_id+proposito, data_expiracao).
Adds email_verificado_em to usuario (NULL = not verified, never auto-set).

Legacy compatibility:
- Existing codigo rows: criado_em set to current timestamp, usado_em remains NULL
- Existing usuario rows: email_verificado_em remains NULL (not verified)
- proposito=NULL rows remain as-is (must be rejected in application logic)
"""

import sqlalchemy as sa
from alembic import op

revision = "0004_codigo_usuario_refactor"
down_revision = "0003_rate_limit"
branch_labels = None
depends_on = None


def upgrade():
    # Adicionar criado_em a codigo (preenchido com timestamp atual para rows existentes)
    op.add_column(
        'codigo',
        sa.Column('criado_em', sa.TIMESTAMP(timezone=True), nullable=False, server_default=sa.func.now())
    )

    # Adicionar usado_em a codigo (NULL para rows existentes = não usado)
    op.add_column(
        'codigo',
        sa.Column('usado_em', sa.TIMESTAMP(timezone=True), nullable=True)
    )

    # Adicionar índice composto para consultas por usuario e proposito
    op.create_index(
        'ix_codigo_usuario_purpose',
        'codigo',
        ['usuario_id', 'proposito']
    )

    # Adicionar índice para limpeza por expiração
    op.create_index(
        'ix_codigo_data_expiracao',
        'codigo',
        ['data_expiracao']
    )

    # Adicionar índice parcial para códigos disponíveis (estado=true, usado_em IS NULL)
    op.create_index(
        'ix_codigo_disponivel',
        'codigo',
        ['usuario_id', 'proposito'],
        unique=False,
        postgresql_where=sa.text("estado = true AND usado_em IS NULL")
    )

    # Adicionar email_verificado_em a usuario (NULL = não verificado)
    op.add_column(
        'usuario',
        sa.Column('email_verificado_em', sa.TIMESTAMP(timezone=True), nullable=True)
    )


def downgrade():
    # Remover email_verificado_em de usuario
    op.drop_column('usuario', 'email_verificado_em')

    # Remover índices de codigo
    op.drop_index('ix_codigo_disponivel', table_name='codigo')
    op.drop_index('ix_codigo_data_expiracao', table_name='codigo')
    op.drop_index('ix_codigo_usuario_purpose', table_name='codigo')

    # Remover colunas de codigo
    op.drop_column('codigo', 'usado_em')
    op.drop_column('codigo', 'criado_em')
