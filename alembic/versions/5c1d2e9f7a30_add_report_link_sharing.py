"""add report link sharing

Revision ID: 5c1d2e9f7a30
Revises: 4faa97fd166a
Create Date: 2026-12-19 21:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "5c1d2e9f7a30"
down_revision: Union[str, None] = "4faa97fd166a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column("report_snapshots", sa.Column("is_shared", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade() -> None:
    op.drop_column("report_snapshots", "is_shared")
