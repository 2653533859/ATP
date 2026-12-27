"""Allow iOS cases in the native PostgreSQL enum used by test_cases.case_type.

Existing installations may have the older case_type name or an enum already
populated by ORM creation. Downgrading keeps the label and all existing rows.
"""

from alembic import op
import sqlalchemy as sa

revision: str = "20261227_0103"
down_revision: str | None = "20261227_0102"
branch_labels: str | None = None
depends_on: str | None = None


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    # Resolve the column's actual enum and schema, rather than guessing by name.
    enum = bind.execute(
        sa.text(
            """
            SELECT n.nspname, t.typname
            FROM pg_attribute a
            JOIN pg_type t ON t.oid = a.atttypid
            JOIN pg_namespace n ON n.oid = t.typnamespace
            WHERE a.attrelid = 'test_cases'::regclass
              AND a.attname = 'case_type' AND NOT a.attisdropped AND t.typtype = 'e'
            """
        )
    ).first()
    if enum is not None:
        quote = bind.dialect.identifier_preparer.quote
        qualified_name = f"{quote(enum[0])}.{quote(enum[1])}"
        op.execute(f"ALTER TYPE {qualified_name} ADD VALUE IF NOT EXISTS 'ios'")


def downgrade() -> None:
    # PostgreSQL cannot remove labels without rebuilding the type and dependent columns.
    pass
