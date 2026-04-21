"""add source columns to vacancies

Revision ID: 002
Revises: 001
Create Date: 2026-04-22
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "002"
down_revision: Union[str, None] = "001"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "vacancies",
        sa.Column("source", sa.String(length=20), nullable=False, server_default="hh"),
    )
    op.add_column("vacancies", sa.Column("source_id", sa.String(length=100), nullable=True))
    op.add_column("vacancies", sa.Column("tg_channel", sa.String(length=100), nullable=True))

    op.execute("UPDATE vacancies SET source = 'hh' WHERE source IS NULL")
    op.execute("UPDATE vacancies SET source_id = hh_id WHERE source_id IS NULL AND hh_id IS NOT NULL")

    op.alter_column(
        "vacancies",
        "hh_id",
        existing_type=sa.String(length=50),
        nullable=True,
    )
    op.execute("ALTER TABLE vacancies DROP CONSTRAINT IF EXISTS vacancies_hh_id_key")
    op.create_index(
        "uq_vacancies_source_source_id_not_null",
        "vacancies",
        ["source", "source_id"],
        unique=True,
        postgresql_where=sa.text("source_id IS NOT NULL"),
    )


def downgrade() -> None:
    op.drop_index("uq_vacancies_source_source_id_not_null", table_name="vacancies")
    op.execute("DELETE FROM vacancies WHERE source <> 'hh'")
    op.execute("UPDATE vacancies SET hh_id = source_id WHERE hh_id IS NULL AND source = 'hh'")
    op.create_unique_constraint("vacancies_hh_id_key", "vacancies", ["hh_id"])
    op.alter_column(
        "vacancies",
        "hh_id",
        existing_type=sa.String(length=50),
        nullable=False,
    )
    op.drop_column("vacancies", "tg_channel")
    op.drop_column("vacancies", "source_id")
    op.drop_column("vacancies", "source")
