"""add base_url, web_base_url, and auto-auth fields to environments

Revision ID: 20261202_0096
Revises: 20261130_0095
Create Date: 2026-12-02 09:15:00
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261202_0096"
down_revision: Union[str, None] = "20261130_0095"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("environments", sa.Column("base_url", sa.String(length=512), nullable=True))
    op.add_column("environments", sa.Column("web_base_url", sa.String(length=512), nullable=True))
    op.add_column("environments", sa.Column("auth_config", sa.JSON(), nullable=True))
    op.add_column("environments", sa.Column("auth_cache_encrypted", sa.Text(), nullable=True))
    op.add_column("environments", sa.Column("auth_cache_updated_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("environments", "auth_cache_updated_at")
    op.drop_column("environments", "auth_cache_encrypted")
    op.drop_column("environments", "auth_config")
    op.drop_column("environments", "web_base_url")
    op.drop_column("environments", "base_url")
