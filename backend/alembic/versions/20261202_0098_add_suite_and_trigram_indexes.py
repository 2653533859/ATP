"""add suite run created_at and trigram search indexes

Revision ID: 20261202_0098
Revises: 20261202_0097
Create Date: 2026-12-02

"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op


revision: str = "20261202_0098"
down_revision: Union[str, None] = "20261202_0097"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TRIGRAM_INDEXES = (
    ("ix_test_cases_name_trgm", "test_cases", "name"),
    ("ix_test_cases_summary_trgm", "test_cases", "summary"),
    ("ix_test_cases_case_code_trgm", "test_cases", "case_code"),
    ("ix_defects_title_trgm", "defects", "title"),
    ("ix_defects_description_trgm", "defects", "description"),
)


def upgrade() -> None:
    op.create_index("ix_suite_runs_created_at", "suite_runs", ["created_at"])
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    for index_name, table_name, column_name in _TRIGRAM_INDEXES:
        op.execute(
            f"CREATE INDEX IF NOT EXISTS {index_name} "
            f"ON {table_name} USING gin ({column_name} gin_trgm_ops)"
        )


def downgrade() -> None:
    for index_name, _table_name, _column_name in _TRIGRAM_INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {index_name}")
    op.drop_index("ix_suite_runs_created_at", table_name="suite_runs")
