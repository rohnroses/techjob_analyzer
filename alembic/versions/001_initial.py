"""initial

Revision ID: 001
Revises:
Create Date: 2026-04-21
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, TIMESTAMP, UUID

revision: str = "001"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("hashed_password", sa.String(255), nullable=False),
        sa.Column("datetime_created", TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("datetime_updated", TIMESTAMP(timezone=True), nullable=True),
    )
    op.create_index("ix_users_email", "users", ["email"])

    op.create_table(
        "vacancies",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("hh_id", sa.String(50), nullable=False, unique=True),
        sa.Column("title", sa.String(500), nullable=False),
        sa.Column("company", sa.String(500)),
        sa.Column("salary_from", sa.Integer()),
        sa.Column("salary_to", sa.Integer()),
        sa.Column("currency", sa.String(10)),
        sa.Column("area_name", sa.String(200)),
        sa.Column("skills", ARRAY(sa.String)),
        sa.Column("description", sa.Text()),
        sa.Column("experience", sa.String(100)),
        sa.Column("employment", sa.String(100)),
        sa.Column("published_at", TIMESTAMP(timezone=True)),
        sa.Column("datetime_created", TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("datetime_updated", TIMESTAMP(timezone=True), nullable=True),
    )
    op.create_index("ix_vacancies_hh_id", "vacancies", ["hh_id"])

    op.create_table(
        "parse_runs",
        sa.Column("id", UUID(as_uuid=True), primary_key=True),
        sa.Column("status", sa.String(20), default="pending"),
        sa.Column("started_at", TIMESTAMP(timezone=True)),
        sa.Column("finished_at", TIMESTAMP(timezone=True)),
        sa.Column("vacancies_fetched", sa.Integer(), default=0),
        sa.Column("error", sa.Text()),
        sa.Column("datetime_created", TIMESTAMP(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("datetime_updated", TIMESTAMP(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("parse_runs")
    op.drop_table("vacancies")
    op.drop_table("users")
