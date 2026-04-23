"""add indexes for vacancies

Revision ID: 004
Revises: 003
Create Date: 2026-04-22
"""
from typing import Sequence, Union

from alembic import op

revision: str = "004"
down_revision: Union[str, None] = "003"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_index("idx_vacancies_skills_gin", "vacancies", ["skills"], postgresql_using="gin")
    op.create_index("idx_vacancies_source", "vacancies", ["source"])
    op.create_index("idx_vacancies_area_name", "vacancies", ["area_name"])
    op.create_index("idx_vacancies_experience", "vacancies", ["experience"])
    op.create_index("idx_vacancies_employment", "vacancies", ["employment"])
    op.create_index("idx_vacancies_published_at", "vacancies", ["published_at"])


def downgrade() -> None:
    op.drop_index("idx_vacancies_skills_gin", table_name="vacancies")
    op.drop_index("idx_vacancies_source", table_name="vacancies")
    op.drop_index("idx_vacancies_area_name", table_name="vacancies")
    op.drop_index("idx_vacancies_experience", table_name="vacancies")
    op.drop_index("idx_vacancies_employment", table_name="vacancies")
    op.drop_index("idx_vacancies_published_at", table_name="vacancies")
