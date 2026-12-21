"""add cookieless visit counting

Revision ID: c9e1f4a7b2d6
Revises: b7c4d2e8f913
Create Date: 2026-12-21 12:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


revision: str = "c9e1f4a7b2d6"
down_revision: Union[str, None] = "b7c4d2e8f913"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "visit_salts",
        sa.Column("day", sa.Date(), primary_key=True),
        sa.Column("salt", sa.String(64), nullable=False),
    )
    op.create_table(
        "site_events",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("visitor", sa.String(64), nullable=False),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("path", sa.String(255), nullable=True),
        sa.Column("referrer", sa.String(255), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint("day", "visitor", "kind", name="uq_site_events_day_visitor_kind"),
    )
    op.create_index("ix_site_events_day", "site_events", ["day"])


def downgrade() -> None:
    op.drop_index("ix_site_events_day", table_name="site_events")
    op.drop_table("site_events")
    op.drop_table("visit_salts")
