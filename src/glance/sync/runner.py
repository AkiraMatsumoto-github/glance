"""Search Console・Bing・Cloudflare・GA4・Buffer の取り込み（data_sources.md §1〜§4・§6・§8・§9、database_design.md §3〜§5・§10・§11）。

ふだんは、ログイン中に画面を開いたときに API が裏で動かす（glance/sync/auto.py）。手で動かすときは
python -m glance.sync（glance/sync/__main__.py）。紐づけたサイトだけを取る。
取り方は、Search Console が glance/sync/gsc.py、Bing が glance/sync/bing.py、Cloudflare が glance/sync/cloudflare.py、
GA4 が glance/sync/ga4.py、Buffer が glance/sync/buffer.py。
取得ごとに取得ログ（sync_runs）を残す（glance/sync/common.py）。
"""

import asyncio
from collections.abc import Awaitable, Callable
from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from glance.auth.crypto import TokenCipher
from glance.bing.client import BingClient
from glance.buffer.client import BufferClient
from glance.cloudflare.client import CloudflareClient
from glance.db.models import Connection, Site, Source
from glance.google.factory import GoogleFactory
from glance.jst import JST
from glance.sync.bing import BingSync
from glance.sync.buffer import BufferSync
from glance.sync.cloudflare import CloudflareSync
from glance.sync.common import Outcome, SyncLog, error_text
from glance.sync.ga4 import Ga4Sync
from glance.sync.gsc import GscSync
from glance.sync.sitemap import SitemapFetcher


class Syncer:
    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        google_factory: GoogleFactory,
        bing_client: BingClient,
        cloudflare_client: CloudflareClient,
        buffer_client: BufferClient,
        cipher: TokenCipher | None,
        now: datetime,
        *,
        sitemap_fetcher: SitemapFetcher,
        allowed_emails: list[str],
        months: int | None = None,
        report: Callable[[Outcome], None] = lambda _o: None,
    ) -> None:
        """now は取り込みの「今」。Search Console・Bing・GA4・Buffer は今日（日本時間）、Cloudflare は今の時までを取る。
        months は、Search Console・GA4 の過去分を、その月数前の月初から取るとき（コマンドの --months。gsc.py・ga4.py）。"""
        self._sessions = sessionmaker
        self._report = report
        log = SyncLog(sessionmaker, report)
        today = now.astimezone(JST).date()
        self._gsc = GscSync(sessionmaker, log, today, google_factory, sitemap_fetcher, allowed_emails, months)
        self._ga4 = Ga4Sync(sessionmaker, log, today, google_factory, allowed_emails, months)
        self._sources: dict[Source, GscSync | BingSync | CloudflareSync | Ga4Sync | BufferSync] = {
            "gsc": self._gsc,
            "bing": BingSync(sessionmaker, log, bing_client, cipher),
            "cloudflare": CloudflareSync(sessionmaker, log, cloudflare_client, cipher, now),
            "ga4": self._ga4,
            "buffer": BufferSync(sessionmaker, log, buffer_client, cipher, today),
        }

    async def run(self, sources: set[Source], site_ids: list[int] | None = None) -> list[Outcome]:
        """紐づけた（接続設定の行がある）サイト・ソースを取る。1つが落ちても、ほかは続ける。
        Search Console のディスカバーは入らない（run_gsc_discover で続けて取る）。"""
        pairs = await self._pairs(sources & set(self._sources), site_ids)
        return await self._gather(pairs, lambda site, c: self._sources[c.source].run(site, c))

    async def run_gsc_discover(self, site_ids: list[int] | None) -> list[Outcome]:
        """Search Console を紐づけたサイトの、ディスカバーを取る（検索の表を取ったあと。glance/sync/auto.py）。"""
        return await self._gather(await self._pairs({"gsc"}, site_ids), self._gsc.run_discover)

    async def run_ga4_yesterday(self, site_ids: list[int]) -> list[Outcome]:
        """GA4 を紐づけたサイトの、昨日だけを取り直す（「更新」で今日を取ったあと。glance/sync/auto.py）。"""
        return await self._gather(await self._pairs({"ga4"}, site_ids), self._ga4.run_yesterday)

    async def _pairs(self, sources: set[Source], site_ids: list[int] | None) -> list[tuple[Site, Connection]]:
        """紐づけた（接続設定の行がある）サイト・ソース。site_ids が無ければ全サイト。"""
        async with self._sessions() as db:
            query = (
                select(Site, Connection)
                .join(Connection, Connection.site_id == Site.id)
                .where(Connection.source.in_(sources))
                .order_by(Site.sort_order, Site.id, Connection.source)
            )
            if site_ids:
                query = query.where(Site.id.in_(site_ids))
            return [(site, connection) for site, connection in await db.execute(query)]

    async def _gather(
        self, pairs: list[tuple[Site, Connection]], job: Callable[[Site, Connection], Awaitable[list[Outcome]]]
    ) -> list[Outcome]:
        """サイト・ソースごとに並べて取る（GSC の上限は、サイトと利用者ごとに1分1,200回）。1つが落ちても、ほかは続ける。"""
        results = await asyncio.gather(*(job(site, c) for site, c in pairs), return_exceptions=True)
        outcomes: list[Outcome] = []
        for (site, c), result in zip(pairs, results, strict=True):
            if isinstance(result, BaseException):
                # 取得ログも書けなかった（DB のエラーなど）。結果にだけ出す
                failed = Outcome(site.name, c.source, "-", None, None, 0, error_text(result))
                self._report(failed)
                outcomes.append(failed)
            else:
                outcomes.extend(result)
        return outcomes
