"""Add an immutable identity for new case deliveries."""

from alembic import op
import sqlalchemy as sa

revision: str = "20261212_0099"
down_revision: str | None = "20261202_0098"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    op.add_column("test_runs", sa.Column("identity_token", sa.String(32), nullable=True))


def downgrade() -> None:
    op.drop_column("test_runs", "identity_token")
