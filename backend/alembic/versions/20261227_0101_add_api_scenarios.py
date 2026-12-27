"""Store independent API scenarios and versioned run summaries in the shared database.

Import the legacy per-replica files separately before starting any new writers.
See docs/api-scenario-storage-migration.md. Downgrade requires a backup of both tables.
"""

from alembic import op
import sqlalchemy as sa

revision: str = "20261227_0101"
down_revision: str | None = "20261217_0100"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.create_table(
        "api_scenarios",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("project_id", sa.Integer(), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("module_id", sa.Integer(), sa.ForeignKey("modules.id", ondelete="SET NULL")),
        sa.Column("env_id", sa.Integer(), sa.ForeignKey("environments.id", ondelete="SET NULL")),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("steps", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("version >= 1", name="ck_api_scenarios_version"),
        sqlite_autoincrement=True,
    )
    op.create_index("ix_api_scenarios_project_updated", "api_scenarios", ["project_id", "updated_at"])
    op.create_table(
        "api_scenario_runs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("scenario_id", sa.Integer(), sa.ForeignKey("api_scenarios.id", ondelete="CASCADE"), nullable=False),
        sa.Column("scenario_version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("duration_ms", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_api_scenario_runs_latest", "api_scenario_runs", ["scenario_id", "scenario_version", "id"])


def downgrade() -> None:
    op.drop_index("ix_api_scenario_runs_latest", table_name="api_scenario_runs")
    op.drop_table("api_scenario_runs")
    op.drop_index("ix_api_scenarios_project_updated", table_name="api_scenarios")
    op.drop_table("api_scenarios")
