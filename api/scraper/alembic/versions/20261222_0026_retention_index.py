"""Indexa los lotes de retención sin bloquear las escrituras."""

from collections.abc import Sequence

from alembic import op

revision: str = "20261222_0026"
down_revision: str = "20261012_0025"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.execute("""
        ALTER TABLE resolver_logs
            ADD INDEX ix_resolver_logs_created_id (created_at, id),
            ALGORITHM=INPLACE, LOCK=NONE
    """)


def downgrade() -> None:
    op.drop_index("ix_resolver_logs_created_id", table_name="resolver_logs")
