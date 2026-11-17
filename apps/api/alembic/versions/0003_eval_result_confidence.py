"""eval_results.confidence: the field's confidence, for the calibration table.

Revision ID: 0003
Revises: 0002
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("eval_results", sa.Column("confidence", sa.Numeric(5, 4), nullable=True))


def downgrade() -> None:
    op.drop_column("eval_results", "confidence")
