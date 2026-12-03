"""add notified_at to performance_runs

Revision ID: 20261202_0097
Revises: 20261202_0096
Create Date: 2026-12-02

"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261202_0097"
down_revision: Union[str, None] = "20261202_0096"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("performance_runs", sa.Column("notified_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("performance_runs", "notified_at")
