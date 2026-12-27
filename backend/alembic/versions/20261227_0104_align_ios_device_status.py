"""Align iOS device status storage with the native enum bound by asyncpg.

The initial iOS migration used VARCHAR(32). Some ORM-created databases
already use iosdevicestatus, so leave those columns alone on upgrade.
"""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0104"
down_revision: str | None = "20261227_0103"
branch_labels: str | None = None
depends_on: str | None = None

device_status = postgresql.ENUM("online", "offline", "busy", name="iosdevicestatus", create_type=False)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    columns = sa.inspect(bind).get_columns("ios_devices")
    status_type = next(c["type"] for c in columns if c["name"] == "status")
    if isinstance(status_type, postgresql.ENUM) and status_type.name == device_status.name:
        return
    device_status.create(bind, checkfirst=True)
    op.alter_column(
        "ios_devices",
        "status",
        existing_type=status_type,
        type_=device_status,
        postgresql_using="status::text::iosdevicestatus",
        existing_nullable=False,
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        op.alter_column(
            "ios_devices",
            "status",
            existing_type=device_status,
            type_=sa.String(length=32),
            postgresql_using="status::text",
            existing_nullable=False,
        )
        device_status.drop(bind, checkfirst=True)
