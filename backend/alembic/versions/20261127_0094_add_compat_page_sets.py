"""add compat_page_sets visual compatibility tables

Revision ID: 20261127_0094
Revises: 20261126_0093
Create Date: 2026-11-27 18:00:00
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261127_0094"
down_revision: Union[str, None] = "20261126_0093"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "compat_page_sets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("name", sa.String(length=256), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("app_package", sa.String(length=256), nullable=True),
        sa.Column("pages_json", sa.JSON(), nullable=False),
        sa.Column("device_ids_json", sa.JSON(), nullable=False),
        sa.Column("baseline_device_id", sa.Integer(), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_compat_page_sets_project_id", "compat_page_sets", ["project_id"], unique=False)

    op.create_table(
        "compat_visual_runs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("page_set_id", sa.Integer(), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("baseline_device_id", sa.Integer(), nullable=True),
        sa.Column("device_ids_json", sa.JSON(), nullable=False),
        sa.Column("summary_json", sa.JSON(), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["created_by"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["page_set_id"], ["compat_page_sets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_compat_visual_runs_page_set_id", "compat_visual_runs", ["page_set_id"], unique=False)
    op.create_index("ix_compat_visual_runs_project_id", "compat_visual_runs", ["project_id"], unique=False)

    op.create_table(
        "compat_page_results",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("run_id", sa.Integer(), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=True),
        sa.Column("device_serial", sa.String(length=128), nullable=False),
        sa.Column("device_label", sa.String(length=128), nullable=False),
        sa.Column("page_key", sa.String(length=128), nullable=False),
        sa.Column("page_title", sa.String(length=256), nullable=False),
        sa.Column("screenshot_object", sa.String(length=512), nullable=True),
        sa.Column("diff_object", sa.String(length=512), nullable=True),
        sa.Column("diff_ratio", sa.Float(), nullable=True),
        sa.Column("resolution", sa.String(length=64), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("reviewer_status", sa.String(length=32), nullable=True),
        sa.Column("reviewer_note", sa.Text(), nullable=True),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["run_id"], ["compat_visual_runs.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_compat_page_results_run_id", "compat_page_results", ["run_id"], unique=False)


def downgrade() -> None:
    op.drop_index("ix_compat_page_results_run_id", table_name="compat_page_results")
    op.drop_table("compat_page_results")
    op.drop_index("ix_compat_visual_runs_project_id", table_name="compat_visual_runs")
    op.drop_index("ix_compat_visual_runs_page_set_id", table_name="compat_visual_runs")
    op.drop_table("compat_visual_runs")
    op.drop_index("ix_compat_page_sets_project_id", table_name="compat_page_sets")
    op.drop_table("compat_page_sets")
