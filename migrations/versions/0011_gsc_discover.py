"""Search Console のディスカバーの表（gsc_discover_design.md、database_design.md §4）

- gsc_discover_page: 日付×ページのクリックと表示回数（掲載順位は API が返さないので持たない）

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-23
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0011"
down_revision: str | None = "0010"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "gsc_discover_page",
        sa.Column("site_id", sa.Integer(), sa.ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("page", sa.Text(), primary_key=True),
        sa.Column("clicks", sa.Integer(), nullable=False),
        sa.Column("impressions", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("gsc_discover_page")
