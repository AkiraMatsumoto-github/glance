"""SNS の画面（Buffer）の表（sns_design.md §7、database_design.md §11）

- buffer_keys: Buffer の API キー（顧客ごと。暗号化して持つ）。connections.buffer_key_id で、サイトがどれを使うか持つ
- buffer_posts: Buffer で送った投稿と、今の数字（投稿ごとに最新の値だけ。取り込むたびに書き換える）

Revision ID: 0010
Revises: 0009
Create Date: 2026-12-09
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0010"
down_revision: str | None = "0009"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "buffer_keys",
        sa.Column("id", sa.Integer(), primary_key=True),
        sa.Column("tenant_id", sa.Integer(), sa.ForeignKey("tenants.id"), nullable=False),
        sa.Column("name", sa.String(100), nullable=False),
        sa.Column("key_encrypted", sa.Text(), nullable=False),
        sa.Column("last4", sa.String(4), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("tenant_id", "name"),
    )
    op.create_index("ix_buffer_keys_tenant_id", "buffer_keys", ["tenant_id"])
    op.add_column(
        "connections",
        sa.Column("buffer_key_id", sa.Integer(), sa.ForeignKey("buffer_keys.id", ondelete="RESTRICT")),
    )
    op.create_table(
        "buffer_posts",
        sa.Column("site_id", sa.Integer(), sa.ForeignKey("sites.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("post_id", sa.Text(), primary_key=True),
        sa.Column("channel_id", sa.Text(), nullable=False),
        sa.Column("network", sa.String(16), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("path", sa.Text()),
        sa.Column("utm_source", sa.Text()),
        sa.Column("external_link", sa.Text()),
        sa.Column("views", sa.Integer(), nullable=False),
        sa.Column("reactions", sa.Integer(), nullable=False),
        sa.Column("comments", sa.Integer(), nullable=False),
        sa.Column("reposts", sa.Integer(), nullable=False),
        sa.Column("clicks", sa.Integer()),
        sa.Column("quotes", sa.Integer()),
    )
    op.create_index("ix_buffer_posts_site_sent", "buffer_posts", ["site_id", "sent_at"])


def downgrade() -> None:
    op.drop_index("ix_buffer_posts_site_sent", table_name="buffer_posts")
    op.drop_table("buffer_posts")
    op.drop_column("connections", "buffer_key_id")
    op.drop_index("ix_buffer_keys_tenant_id", table_name="buffer_keys")
    op.drop_table("buffer_keys")
