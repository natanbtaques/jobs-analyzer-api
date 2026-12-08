"""add external_id and posted_at

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-08
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("jobs", sa.Column("external_id", sa.String(length=100), nullable=True))
    op.add_column("jobs", sa.Column("posted_at", sa.String(length=50), nullable=True))


def downgrade() -> None:
    op.drop_column("jobs", "posted_at")
    op.drop_column("jobs", "external_id")
