"""add_soft_delete_to_vacancies

Revision ID: 318669f1c88d
Revises: 005
Create Date: 2026-04-24 16:40:51.922852

"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = '318669f1c88d'
down_revision: Union[str, None] = '005'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('vacancies', sa.Column('deleted_at', postgresql.TIMESTAMP(timezone=True), nullable=True))
    op.create_index('idx_vacancies_deleted_at', 'vacancies', ['deleted_at'], unique=False)


def downgrade() -> None:
    op.drop_index('idx_vacancies_deleted_at', table_name='vacancies')
    op.drop_column('vacancies', 'deleted_at')
