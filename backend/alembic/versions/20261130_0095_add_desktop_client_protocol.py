"""add desktop client protocol tables and device ownership columns

Revision ID: 20261130_0095
Revises: 20261127_0094
Create Date: 2026-11-30 17:35:00
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "20261130_0095"
down_revision: Union[str, None] = "20261127_0094"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "client_nodes",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("client_id", sa.String(length=128), nullable=False),
        sa.Column("owner_id", sa.Integer(), nullable=True),
        sa.Column("machine_name", sa.String(length=128), nullable=False),
        sa.Column("platform", sa.String(length=32), nullable=False),
        sa.Column("app_version", sa.String(length=64), nullable=True),
        sa.Column("engine_version", sa.String(length=64), nullable=True),
        sa.Column("capabilities", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("last_heartbeat_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("client_id", name="uq_client_nodes_client_id"),
    )
    op.create_index("ix_client_nodes_client_id", "client_nodes", ["client_id"], unique=True)
    op.create_index("ix_client_nodes_owner_id", "client_nodes", ["owner_id"], unique=False)
    op.create_index("ix_client_nodes_status", "client_nodes", ["status"], unique=False)

    op.create_table(
        "client_dispatch_jobs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("job_type", sa.String(length=32), nullable=False),
        sa.Column("project_id", sa.Integer(), nullable=False),
        sa.Column("target_run_id", sa.Integer(), nullable=True),
        sa.Column("target_client_id", sa.String(length=128), nullable=False),
        sa.Column("device_id", sa.Integer(), nullable=True),
        sa.Column("device_serial", sa.String(length=128), nullable=False),
        sa.Column("triggered_by", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False),
        sa.Column("cancel_requested", sa.Boolean(), server_default=sa.false(), nullable=False),
        sa.Column("lease_token", sa.String(length=96), nullable=True),
        sa.Column("lease_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("progress_json", sa.JSON(), nullable=False),
        sa.Column("result_json", sa.JSON(), nullable=False),
        sa.Column("error_message", sa.Text(), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True),
        sa.Column("attempt_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("claimed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("finished_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.ForeignKeyConstraint(["device_id"], ["devices.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["triggered_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("idempotency_key", name="uq_client_dispatch_jobs_idempotency_key"),
    )
    op.create_index("ix_client_dispatch_jobs_job_type", "client_dispatch_jobs", ["job_type"], unique=False)
    op.create_index("ix_client_dispatch_jobs_project_id", "client_dispatch_jobs", ["project_id"], unique=False)
    op.create_index("ix_client_dispatch_jobs_target_run_id", "client_dispatch_jobs", ["target_run_id"], unique=False)
    op.create_index(
        "ix_client_dispatch_jobs_target_client_id", "client_dispatch_jobs", ["target_client_id"], unique=False
    )
    op.create_index("ix_client_dispatch_jobs_device_id", "client_dispatch_jobs", ["device_id"], unique=False)
    op.create_index("ix_client_dispatch_jobs_status", "client_dispatch_jobs", ["status"], unique=False)
    op.create_index("ix_client_dispatch_jobs_lease_token", "client_dispatch_jobs", ["lease_token"], unique=False)
    op.create_index("ix_client_dispatch_jobs_lease_expires_at", "client_dispatch_jobs", ["lease_expires_at"], unique=False)
    op.create_index(
        "ix_client_dispatch_jobs_client_status_id",
        "client_dispatch_jobs",
        ["target_client_id", "status", "id"],
        unique=False,
    )

    op.create_table(
        "client_idempotency_records",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("scope", sa.String(length=64), nullable=False),
        sa.Column("idempotency_key", sa.String(length=128), nullable=False),
        sa.Column("response_json", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scope", "idempotency_key", name="uq_client_idempotency_scope_key"),
    )

    with op.batch_alter_table("devices") as batch_op:
        batch_op.add_column(sa.Column("client_id", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("owner_id", sa.Integer(), nullable=True))
        batch_op.add_column(
            sa.Column("connection_mode", sa.String(length=32), server_default="server_local", nullable=False)
        )
        batch_op.create_foreign_key("fk_devices_owner_id_users", "users", ["owner_id"], ["id"], ondelete="SET NULL")
        batch_op.create_index("ix_devices_client_id", ["client_id"], unique=False)
        batch_op.create_index("ix_devices_owner_id", ["owner_id"], unique=False)


def downgrade() -> None:
    with op.batch_alter_table("devices") as batch_op:
        batch_op.drop_index("ix_devices_owner_id")
        batch_op.drop_index("ix_devices_client_id")
        batch_op.drop_constraint("fk_devices_owner_id_users", type_="foreignkey")
        batch_op.drop_column("connection_mode")
        batch_op.drop_column("owner_id")
        batch_op.drop_column("client_id")

    op.drop_table("client_idempotency_records")

    op.drop_index("ix_client_dispatch_jobs_client_status_id", table_name="client_dispatch_jobs")
    op.drop_index("ix_client_dispatch_jobs_lease_expires_at", table_name="client_dispatch_jobs")
    op.drop_index("ix_client_dispatch_jobs_lease_token", table_name="client_dispatch_jobs")
    op.drop_index("ix_client_dispatch_jobs_status", table_name="client_dispatch_jobs")
    op.drop_index("ix_client_dispatch_jobs_device_id", table_name="client_dispatch_jobs")
    op.drop_index("ix_client_dispatch_jobs_target_client_id", table_name="client_dispatch_jobs")
    op.drop_index("ix_client_dispatch_jobs_target_run_id", table_name="client_dispatch_jobs")
    op.drop_index("ix_client_dispatch_jobs_project_id", table_name="client_dispatch_jobs")
    op.drop_index("ix_client_dispatch_jobs_job_type", table_name="client_dispatch_jobs")
    op.drop_table("client_dispatch_jobs")

    op.drop_index("ix_client_nodes_status", table_name="client_nodes")
    op.drop_index("ix_client_nodes_owner_id", table_name="client_nodes")
    op.drop_index("ix_client_nodes_client_id", table_name="client_nodes")
    op.drop_table("client_nodes")
