"""GA4 の残りの取り込みの表（オーディエンス・UTM×デバイス・イベント・ユーザー数・1時間ごと。database_design.md §3）

Revision ID: 0009
Revises: 0008
Create Date: 2026-11-30
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0009"
down_revision: str | None = "0008"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _site_id() -> sa.Column:
    return sa.Column("site_id", sa.Integer(), sa.ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True)


def _keys(*names: str) -> list[sa.Column]:
    return [sa.Column(name, sa.Text(), primary_key=True) for name in names]


def _metrics() -> list[sa.Column]:
    return [
        sa.Column(name, sa.Integer(), nullable=False)
        for name in ("sessions", "engaged_sessions", "page_views", "engagement_seconds", "key_events")
    ]


def upgrade() -> None:
    op.create_table(
        "ga4_audience",
        _site_id(),
        sa.Column("date", sa.Date(), primary_key=True),
        *_keys("channel", "device", "new_vs_returning", "country", "language", "landing_page"),
        *_metrics(),
    )
    op.create_table(
        "ga4_utm_device",
        _site_id(),
        sa.Column("date", sa.Date(), primary_key=True),
        *_keys("source", "medium", "campaign", "term", "content", "device", "language", "landing_page"),
        *_metrics(),
    )
    op.create_table(
        "ga4_events",
        _site_id(),
        sa.Column("date", sa.Date(), primary_key=True),
        *_keys("event_name", "channel", "device", "language", "landing_page"),
        sa.Column("event_count", sa.Integer(), nullable=False),
    )
    op.create_table(
        "ga4_users",
        _site_id(),
        sa.Column("period", sa.String(8), primary_key=True),
        sa.Column("date", sa.Date(), primary_key=True),
        sa.Column("breakdown", sa.String(32), primary_key=True),
        *_keys("breakdown_value", "language"),
        sa.Column("users", sa.Integer(), nullable=False),
        sa.Column("new_users", sa.Integer(), nullable=False),
        sa.Column("active_users", sa.Integer(), nullable=False),
    )
    op.create_table(
        "ga4_hourly",
        _site_id(),
        sa.Column("hour", sa.DateTime(timezone=True), primary_key=True),
        *_keys("channel", "source", "medium", "campaign", "device", "language"),
        sa.Column("no_landing", sa.Boolean(), primary_key=True),
        *_metrics(),
    )


def downgrade() -> None:
    for table in ("ga4_hourly", "ga4_users", "ga4_events", "ga4_utm_device", "ga4_audience"):
        op.drop_table(table)
