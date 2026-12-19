"""add soft delete to reports and jobs

Revision ID: 8e3b6a1c2d47
Revises: 5c1d2e9f7a30
Create Date: 2026-12-19 23:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "8e3b6a1c2d47"
down_revision: Union[str, None] = "5c1d2e9f7a30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("report_snapshots", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("analysis_jobs", sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True))


def downgrade() -> None:
    op.drop_column("analysis_jobs", "deleted_at")
    op.drop_column("report_snapshots", "deleted_at")
