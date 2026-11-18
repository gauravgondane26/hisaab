"""eval_results.needs_review: whether a cascade run routed the field to a human.

Revision ID: 0004
Revises: 0003
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = "0004"
down_revision: str | Sequence[str] | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("eval_results", sa.Column("needs_review", sa.Boolean(), nullable=True))


def downgrade() -> None:
    op.drop_column("eval_results", "needs_review")
