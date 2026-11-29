"""アクセスの画面（Cloudflare）の表

- cloudflare_tokens: Cloudflare の API トークン（顧客ごと。暗号化して持つ）。connections.cloudflare_token_id で、サイトがどれを使うか持つ
- cf_agents・cf_paths: UA（とボット判定）・パスの一覧。数の表から番号で指す
- cf_site_stats・cf_agent_stats・cf_page_stats・cf_cross_stats: 数（1日ごとはずっと、1時間ごとは直近48時間だけ）
- radar_bots: Cloudflare Radar のボットの一覧（UA から運営会社を引く）
IP は取らない（2026-11-29 利用者の決定。screen_design.md §9）。

Revision ID: 0006
Revises: 0005
Create Date: 2026-11-29
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _bucket() -> list[sa.Column]:
    return [
        sa.Column("site_id", sa.Integer(), sa.ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("granularity", sa.String(4), primary_key=True),
        sa.Column("at", sa.DateTime(timezone=True), primary_key=True),
    ]


def upgrade() -> None:
    op.create_table(
        "cloudflare_tokens",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("token_encrypted", sa.Text(), nullable=False),
        sa.Column("last4", sa.String(4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "name"),
    )
    op.create_index("ix_cloudflare_tokens_tenant_id", "cloudflare_tokens", ["tenant_id"])
    op.add_column(
        "connections",
        sa.Column("cloudflare_token_id", sa.Integer(), sa.ForeignKey("cloudflare_tokens.id", ondelete="RESTRICT")),
    )
    op.create_table(
        "cf_agents",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("user_agent", sa.Text(), nullable=False),
        sa.Column("verified", sa.String(64), nullable=False),
        sa.UniqueConstraint("user_agent", "verified"),
    )
    op.create_table(
        "cf_paths",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("path", sa.Text(), nullable=False, unique=True),
    )
    op.create_table(
        "cf_site_stats",
        *_bucket(),
        *[sa.Column(name, sa.Integer(), nullable=False)
          for name in ("requests", "verified_bots", "status_4xx", "status_5xx", "blocked", "challenged")],
    )
    op.create_table(
        "cf_agent_stats",
        *_bucket(),
        sa.Column("agent_id", sa.Integer(), sa.ForeignKey("cf_agents.id"), primary_key=True),
        sa.Column("status", sa.SmallInteger(), primary_key=True),
        sa.Column("action", sa.SmallInteger(), primary_key=True),
        sa.Column("requests", sa.Integer(), nullable=False),
    )
    op.create_table(
        "cf_page_stats",
        *_bucket(),
        sa.Column("path_id", sa.Integer(), sa.ForeignKey("cf_paths.id"), primary_key=True),
        sa.Column("status", sa.SmallInteger(), primary_key=True),
        sa.Column("action", sa.SmallInteger(), primary_key=True),
        sa.Column("requests", sa.Integer(), nullable=False),
    )
    op.create_table(
        "cf_cross_stats",
        *_bucket(),
        sa.Column("agent_id", sa.Integer(), sa.ForeignKey("cf_agents.id"), primary_key=True),
        sa.Column("path_id", sa.Integer(), sa.ForeignKey("cf_paths.id"), primary_key=True),
        sa.Column("status", sa.SmallInteger(), primary_key=True),
        sa.Column("requests", sa.Integer(), nullable=False),
    )
    op.create_table(
        "radar_bots",
        sa.Column("slug", sa.String(200), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("operator", sa.Text(), nullable=False),
        sa.Column("categories", JSONB(), nullable=False),
        sa.Column("patterns", JSONB(), nullable=False),
        sa.Column("fetched_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade() -> None:
    for table in ("radar_bots", "cf_cross_stats", "cf_page_stats", "cf_agent_stats", "cf_site_stats", "cf_paths", "cf_agents"):
        op.drop_table(table)
    op.drop_column("connections", "cloudflare_token_id")
    op.drop_index("ix_cloudflare_tokens_tenant_id", table_name="cloudflare_tokens")
    op.drop_table("cloudflare_tokens")
