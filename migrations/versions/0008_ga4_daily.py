"""GA4 の取り込みの表（全体・ページ）と、GA4 の接続設定の紐づけ先（database_design.md §3）

GA4 の接続設定の紐づけ先（target）に、サイトのプロパティ ID を入れる（取得ログの紐づけ先とそろえ、Search Console などと
同じ決まりで取り込むため。これまでは空だった）。

Revision ID: 0008
Revises: 0007
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _site_id() -> sa.Column:
    return sa.Column("site_id", sa.Integer(), sa.ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True)


def upgrade() -> None:
    op.execute(
        "UPDATE connections SET target = sites.ga4_property_id FROM sites"
        " WHERE connections.site_id = sites.id AND connections.source = 'ga4' AND connections.target IS NULL"
    )
    op.create_table(
        "ga4_totals",
        _site_id(),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("language", sa.Text(), primary_key=True),
        sa.Column("landing_page", sa.Text(), primary_key=True),
        sa.Column("sessions", sa.Integer(), nullable=False),
        sa.Column("engaged_sessions", sa.Integer(), nullable=False),
        sa.Column("page_views", sa.Integer(), nullable=False),
        sa.Column("engagement_seconds", sa.Integer(), nullable=False),
        sa.Column("key_events", sa.Integer(), nullable=False),
    )
    op.create_table(
        "ga4_pages",
        _site_id(),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("page", sa.Text(), primary_key=True),
        sa.Column("page_title", sa.Text(), primary_key=True),
        sa.Column("language", sa.Text(), primary_key=True),
        sa.Column("page_views", sa.Integer(), nullable=False),
        sa.Column("engagement_seconds", sa.Integer(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("ga4_pages")
    op.drop_table("ga4_totals")
    op.execute("UPDATE connections SET target = NULL WHERE source = 'ga4'")
