"""Google（Search Console・GA4）の取り込みで共通の部品。紐づけた利用者の許可で呼ぶことと、上限に当たったときのやり直し。"""

import asyncio
from collections.abc import Awaitable, Callable

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from glance.db.models import Connection, Site, User
from glance.google.client import GoogleClient, GoogleQuotaExceeded
from glance.google.factory import GoogleFactory

# 上限（GSC は利用者ごとに1分1,200回、GA4 はプロパティごとに1時間のトークン）に当たったら、待ってやり直す
QUOTA_RETRIES = 5
QUOTA_BACKOFF_SECONDS = 15.0  # 15秒、30秒、60秒…と待つ


async def linked_client(
    sessions: async_sessionmaker[AsyncSession],
    google_factory: GoogleFactory,
    allowed_emails: list[str],
    site: Site,
    connection: Connection,
    relink: str,
) -> GoogleClient:
    """紐づけた利用者の許可で呼ぶクライアント。relink は、使えないときにすること（「サイト設定で Search Console を紐づけ直してください」など）。"""
    async with sessions() as db:
        user = await db.get(User, connection.user_id) if connection.user_id else None
    if user is None:
        raise RuntimeError(f"紐づけた利用者がいません。{relink}")
    # 許可リストから外した人・ほかの顧客の人の許可では取らない（API は必ず同じ顧客の人を書くが、念のため）
    if user.email.lower() not in {e.lower() for e in allowed_emails}:
        raise RuntimeError(f"紐づけた利用者が許可リストにいません。{relink}")
    if user.tenant_id != site.tenant_id:
        raise RuntimeError("紐づけた利用者が、このサイトの顧客の人ではありません")
    return google_factory(user)


async def with_quota_retries[T](slots: asyncio.Semaphore, call: Callable[[], Awaitable[T]]) -> T:
    """上限に当たったら、待ってやり直す（slots で、同時に呼ぶ数を抑える）。"""
    for attempt in range(QUOTA_RETRIES + 1):
        async with slots:
            try:
                return await call()
            except GoogleQuotaExceeded:
                if attempt == QUOTA_RETRIES:
                    raise
        await asyncio.sleep(QUOTA_BACKOFF_SECONDS * 2**attempt)
    raise AssertionError("unreachable")
