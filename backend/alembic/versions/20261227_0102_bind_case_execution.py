"""Bind queued test runs to their encrypted case configuration.

Drain in-flight work before changing readers. Older rows cannot be backfilled reliably.
"""

from alembic import op
import sqlalchemy as sa

revision: str = "20261227_0102"
down_revision: str | None = "20261227_0101"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("test_runs", sa.Column("execution_snapshot", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("test_runs", "execution_snapshot")
