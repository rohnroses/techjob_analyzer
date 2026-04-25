"""add search indexes for vacancies

Revision ID: 006
Revises: 318669f1c88d
Create Date: 2026-04-25
"""
from typing import Sequence, Union

from alembic import op

revision: str = "006"
down_revision: Union[str, None] = "318669f1c88d"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_vacancies_title_trgm
        ON vacancies USING gin (lower(title) gin_trgm_ops)
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_vacancies_company_trgm
        ON vacancies USING gin (lower(company) gin_trgm_ops)
        WHERE company IS NOT NULL
        """
    )
    op.execute(
        """
        CREATE INDEX IF NOT EXISTS idx_vacancies_active_source_published_at
        ON vacancies (source, published_at DESC)
        WHERE deleted_at IS NULL
        """
    )


def downgrade() -> None:
    op.drop_index("idx_vacancies_active_source_published_at", table_name="vacancies")
    op.drop_index("idx_vacancies_company_trgm", table_name="vacancies")
    op.drop_index("idx_vacancies_title_trgm", table_name="vacancies")
