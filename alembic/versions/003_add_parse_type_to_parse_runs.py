"""add parse_type to parse_runs

Revision ID: 003
Revises: 002
Create Date: 2026-04-22
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "003"
down_revision: Union[str, None] = "002"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "parse_runs",
        sa.Column("parse_type", sa.String(length=20), nullable=False, server_default="hh"),
    )


def downgrade() -> None:
    op.drop_column("parse_runs", "parse_type")
