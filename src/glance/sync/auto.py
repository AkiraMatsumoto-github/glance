"""画面を開いたときの取り込み（POST /api/sync・GET /api/sync。technical_design.md §6.5）。

ログイン中に画面を開くと、画面が POST /api/sync を呼ぶ。紐づけ（接続設定）ごとに、今日（日本時間）その紐づけ先の
取得ログが無ければ、API の中で裏で取り込む（2026-11-29 利用者の決定。毎日のタイマーは使わない）。
- 1日に何回開いても、紐づけごとに1回だけ。失敗した回も数える（同じ失敗で何度も呼ばない。翌日にやり直す）
- 新しく紐づけたサイト・紐づけ先を変えたサイトは、その日のうちでも次に開いたときに取る（紐づけ先ごとに見るため）
- 取るのは、ログインした人の顧客のサイトだけ。顧客ごとに、動かす取り込みは1つまで
"""

import asyncio
import logging
from collections.abc import Callable
from datetime import date, datetime, time
from zoneinfo import ZoneInfo

from fastapi import APIRouter, FastAPI, Request
from pydantic import BaseModel
from sqlalchemy import exists, select
from sqlalchemy.ext.asyncio import AsyncSession

from glance.auth.deps import CurrentUser, Db
from glance.db.models import Connection, Site, SyncRun
from glance.sync.common import Outcome
from glance.sync.runner import Syncer
from glance.sync.sitemap import FakeSitemapFetcher, HttpSitemapFetcher

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)

JST = ZoneInfo("Asia/Tokyo")
SOURCES = ("gsc", "bing")


class SyncStatus(BaseModel):
    running: bool  # この顧客の取り込みが動いているか


async def pending_sites(db: AsyncSession, tenant_id: int, today: date) -> dict[str, list[int]]:
    """今日まだ取っていない紐づけ（ソースごとのサイト ID）。取得ログの紐づけ先（target）が今と同じものだけを数える。"""
    since = datetime.combine(today, time(), JST)
    synced_today = exists().where(
        SyncRun.site_id == Connection.site_id,
        SyncRun.source == Connection.source,
        SyncRun.target == Connection.target,
        SyncRun.started_at >= since,
    )
    rows = await db.execute(
        select(Connection.source, Connection.site_id)
        .join(Site, Site.id == Connection.site_id)
        .where(Site.tenant_id == tenant_id, Connection.source.in_(SOURCES), Connection.target.is_not(None), ~synced_today)
        .order_by(Connection.source, Connection.site_id)
    )
    pending: dict[str, list[int]] = {}
    for source, site_id in rows:
        pending.setdefault(source, []).append(site_id)
    return pending


class AutoSync:
    """顧客ごとに、裏で動いている取り込みを持つ。API の中（1つのプロセス）だけで数える。"""

    def __init__(self, make_syncer: Callable[[date], Syncer]) -> None:
        self._make_syncer = make_syncer
        self._tasks: dict[int, asyncio.Task[None]] = {}
        self._lock = asyncio.Lock()  # 同時に頼まれても、同じ顧客の取り込みを重ねて始めない

    def running(self, tenant_id: int) -> bool:
        task = self._tasks.get(tenant_id)
        return task is not None and not task.done()

    async def start(self, db: AsyncSession, tenant_id: int) -> bool:
        """今日まだの紐づけがあれば、裏で取り込みを始める。取り込みが動いているか（今始めたものを含む）を返す。"""
        async with self._lock:
            if self.running(tenant_id):
                return True
            today = datetime.now(JST).date()
            pending = await pending_sites(db, tenant_id, today)
            if not pending:
                return False
            self._tasks[tenant_id] = asyncio.create_task(self._run(self._make_syncer(today), pending, tenant_id))
            return True

    async def _run(self, syncer: Syncer, pending: dict[str, list[int]], tenant_id: int) -> None:
        try:
            # サイト ID は空にしない（Syncer は空だと全サイトを取るため）
            await asyncio.gather(*(syncer.run({source}, site_ids) for source, site_ids in pending.items() if site_ids))
        except Exception:
            log.exception("画面を開いたときの取り込みが途中で止まった（顧客 %s）", tenant_id)

    async def wait(self) -> None:
        """動いている取り込みが終わるのを待つ（テスト用）。"""
        await asyncio.gather(*self._tasks.values(), return_exceptions=True)

    async def close(self) -> None:
        """API を止めるときに、動いている取り込みを止める（止めた分は、次の日に続きから取る）。"""
        for task in self._tasks.values():
            task.cancel()
        await self.wait()


def _report(outcome: Outcome) -> None:
    # 失敗だけを API のログに出す（journalctl -u glance-api）。成否は取得ログ（sync_runs）にも残る
    if outcome.error is not None:
        log.warning("取り込みに失敗: %s %s %s", outcome.site, outcome.table, outcome.error)


def create_auto_sync(app: FastAPI) -> AutoSync:
    settings = app.state.settings
    # サイトマップは、フェイクモードではダミー（取り込みのコマンドと同じ）
    sitemap_fetcher = FakeSitemapFetcher() if settings.fake_google else HttpSitemapFetcher()

    def make_syncer(today: date) -> Syncer:
        return Syncer(
            app.state.sessionmaker,
            app.state.google_factory,
            app.state.bing_client,
            app.state.cipher,
            today,
            sitemap_fetcher=sitemap_fetcher,
            allowed_emails=settings.allowed_email_list,
            report=_report,
        )

    return AutoSync(make_syncer)


@router.post("/sync")
async def start_sync(request: Request, db: Db, user: CurrentUser) -> SyncStatus:
    return SyncStatus(running=await request.app.state.auto_sync.start(db, user.tenant_id))


@router.get("/sync")
async def sync_status(request: Request, user: CurrentUser) -> SyncStatus:
    return SyncStatus(running=request.app.state.auto_sync.running(user.tenant_id))
