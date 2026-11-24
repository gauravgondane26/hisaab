"""documents.failed_step and failure_reason: which step failed and why.

Revision ID: 0008
Revises: 0007
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0008"
down_revision: str | Sequence[str] | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("documents", sa.Column("failed_step", sa.String(length=20), nullable=True))
    op.add_column("documents", sa.Column("failure_reason", sa.Text(), nullable=True))
    op.create_check_constraint(
        "step_valid", "documents", "failed_step IN ('ocr', 'extract', 'cascade')"
    )


def downgrade() -> None:
    op.drop_constraint("step_valid", "documents", type_="check")
    op.drop_column("documents", "failure_reason")
    op.drop_column("documents", "failed_step")
