"""画面を開いたときと「更新」を押したときの取り込み（POST /api/sync・POST /api/sync/refresh・GET /api/sync。technical_design.md §6.5）。

ログイン中に画面を開くと、画面が POST /api/sync を呼ぶ。紐づけ（接続設定）ごとに、その紐づけ先の取得ログが
新しくなければ、API の中で裏で取り込む（2026-11-29 利用者の決定。毎日のタイマーは使わない）。
- Search Console・Bing・GA4・Buffer は、1日に何回開いても紐づけごとに1回だけ（今日（日本時間）の取得ログがあれば取らない）
- Cloudflare（アクセス）は、前に取ってから10分たっていれば取る（直近の1時間ごとの数を見るため）
- 失敗した回も数える（同じ失敗で何度も呼ばない。Search Console・Bing・GA4・Buffer は翌日、Cloudflare は10分後にやり直す）
- 新しく紐づけたサイト・紐づけ先を変えたサイトは、その日のうちでも次に開いたときに取る（紐づけ先ごとに見るため）
- 取るのは、ログインした人の顧客のサイトだけ。顧客・ソースごとに、動かす取り込みは1つまで（ソースどうしは待たない。
  Search Console の初回のような長い取り込みの間も、Cloudflare は10分ごとに取れる）
- 「更新」を押したとき（POST /api/sync/refresh）は、その画面のソースの、取り終えていない紐づけを取る（2026-11-30 利用者の決定。
  トークンの権限が足りずに失敗した後、権限を直して「更新」を押しても、10分・翌日まで取り直さなかった）。取り終えている＝
  Search Console・Bing は1時間以内、Cloudflare は10分以内に取得ログがあり、どの表も最後の回が成功している。取り終えていれば、
  同じ数を取り直さない。GA4 は押したら毎回取り直す（今日の途中の数字を、押したときに新しくするため。2026-12-01 利用者の決定）。
  GA4 は、今日を取ったあとに、続けて昨日を取り直す（2026-12-06 利用者の決定。_refresh_steps）。Buffer は、今日の取得ログが
  無いか最後の回が失敗しているときだけ取り直す（Buffer が数字を新しくするのは1日1回で、回数の枠を LogiShift の投稿と分け合うため。
  2026-12-09 利用者の決定）。取り込み中のソースは重ねて始めない
- Search Console は、検索（web）を取ったあとに、別の回でディスカバーを取る（SEO の画面の数字を待たせないため。2026-12-23 利用者の決定。
  _open_steps。画面を開いたときも「更新」も同じ）
- 様子（GET /api/sync）は、取り込み中のソースと、ソースごとの取り込みが終わった回数を返す。画面は、自分の数字のソースだけを見て
  （SEO は Search Console・Bing、アクセスは Cloudflare、GA4 は GA4、SNS は Buffer。2026-11-29 利用者の決定。初めは顧客ごとに1つの「取り込み中」で、
  Cloudflare の取り込みでも SEO に出ていた）、終わった回数が増えたら数字を読み直す（GA4 の「更新」は今日を、Search Console は
  検索を取り終えた所で読み直すので、続けて昨日・ディスカバーを取る間も、先に取った数字は遅れない）
"""

import asyncio
import logging
from collections import defaultdict
from collections.abc import Awaitable, Callable, Sequence
from datetime import datetime, timedelta
from functools import partial

from fastapi import APIRouter, FastAPI, Request
from pydantic import BaseModel, Field
from sqlalchemy import ColumnElement, Exists, case, exists, or_, select
from sqlalchemy.orm import aliased
from sqlalchemy.ext.asyncio import AsyncSession

from glance.auth.deps import CurrentUser, Db
from glance.db.models import Connection, Site, Source, SyncRun
from glance.jst import JST, day_start
from glance.sync.common import Outcome
from glance.sync.runner import Syncer

router = APIRouter(prefix="/api")
log = logging.getLogger(__name__)

SOURCES: tuple[Source, ...] = ("gsc", "bing", "cloudflare", "ga4", "buffer")
CLOUDFLARE_INTERVAL = timedelta(minutes=10)  # Cloudflare を取り直すまでの間
# 「更新」を押したとき、日ごとのソース（Search Console・Bing）を取り直すまでの間（2026-11-30 利用者の決定。直近の数字が
# 1日の中でも変わり、新しい日が入る時刻も決まっていないため。画面を開いたときの自動の取り込みは、1日1回のまま）。
# GA4 は、押したら毎回取り直す（今日の途中の数字を出し、取り直すのは「更新」を押したときだけにしたため。2026-12-01 利用者の決定）
DAILY_REFRESH_INTERVAL = timedelta(hours=1)


class SyncStatus(BaseModel):
    running: list[Source]  # この顧客の、取り込みが動いているソース（SOURCES の順）
    # この顧客の、ソースごとの、取り込みが終わった回数（API を起動してから。失敗した回も）。画面は、増えたら数字を読み直す
    # （GA4 の「更新」は、今日と昨日を取り終えた所で、Search Console は、検索とディスカバーを取り終えた所で、1回ずつ増える）
    finished: dict[Source, int]


def _since(now: datetime) -> ColumnElement[datetime]:
    """画面を開いたとき、取得ログを新しいとみる始まり。Search Console・Bing・GA4・Buffer は今日（日本時間）、Cloudflare は10分前。"""
    today = day_start(now.astimezone(JST).date())
    return case((Connection.source == "cloudflare", now - CLOUDFLARE_INTERVAL), else_=today)


def _refresh_since(now: datetime) -> ColumnElement[datetime]:
    """「更新」を押したとき、取得ログを新しいとみる始まり。Search Console・Bing は1時間前、Cloudflare は10分前、GA4 は今
    （どの取得ログも新しいとみない＝毎回取り直す）、Buffer は今日（日本時間。今日取り終えていれば取り直さない）。"""
    return case(
        (Connection.source == "cloudflare", now - CLOUDFLARE_INTERVAL),
        (Connection.source == "ga4", now),
        (Connection.source == "buffer", day_start(now.astimezone(JST).date())),
        else_=now - DAILY_REFRESH_INTERVAL,
    )


def _runs_since(since: ColumnElement[datetime], *conditions: ColumnElement[bool]) -> Exists:
    """その紐づけ（紐づけ先が今と同じもの）に、since から後の取得ログがあるか。"""
    return exists().where(
        SyncRun.site_id == Connection.site_id,
        SyncRun.source == Connection.source,
        SyncRun.target == Connection.target,
        SyncRun.started_at >= since,
        *conditions,
    )


async def pending_sites(db: AsyncSession, tenant_id: int, now: datetime) -> dict[Source, list[int]]:
    """画面を開いたとき: まだ取っていない紐づけ（ソースごとのサイト ID）。取得ログが新しければ、失敗した回も取ったとみる
    （同じ失敗で何度も呼ばない）。"""
    return await _linked_sites(db, tenant_id, SOURCES, ~_runs_since(_since(now)))


async def unfinished_sites(db: AsyncSession, tenant_id: int, now: datetime, sources: Sequence[Source]) -> dict[Source, list[int]]:
    """「更新」を押したとき: 取り終えていない紐づけ。新しい取得ログ（Search Console・Bing は1時間以内、Cloudflare は10分以内、
    Buffer は今日）が
    無いか、どれかの表の最後の回が失敗しているもの。取り終えていれば、同じ数を取り直さない（2026-11-30 利用者の決定）。
    GA4 は毎回取り直す（2026-12-01 利用者の決定）。"""
    since = _refresh_since(now)
    later = aliased(SyncRun)
    retried = exists().where(
        later.site_id == SyncRun.site_id,
        later.source == SyncRun.source,
        later.target == SyncRun.target,
        later.table_name == SyncRun.table_name,
        later.ok,
        later.started_at > SyncRun.started_at,
    )
    still_failed = _runs_since(since, ~SyncRun.ok, ~retried)
    return await _linked_sites(db, tenant_id, sources, or_(~_runs_since(since), still_failed))


async def _linked_sites(
    db: AsyncSession, tenant_id: int, sources: Sequence[Source], *conditions: ColumnElement[bool]
) -> dict[Source, list[int]]:
    """顧客の、紐づけ先のある紐づけ（ソースごとのサイト ID）。conditions で絞る。"""
    rows = await db.execute(
        select(Connection.source, Connection.site_id)
        .join(Site, Site.id == Connection.site_id)
        .where(Site.tenant_id == tenant_id, Connection.source.in_(sources), Connection.target.is_not(None), *conditions)
        .order_by(Connection.source, Connection.site_id)
    )
    linked: dict[Source, list[int]] = {}
    for source, site_id in rows:
        linked.setdefault(source, []).append(site_id)
    return linked


# 取り込みの1回分。終わるごとに、終わった回数を増やす（画面は、増えたら数字を読み直す）
Step = Callable[[], Awaitable[list[Outcome]]]


def _open_steps(syncer: Syncer, source: Source, site_ids: list[int]) -> list[Step]:
    """画面を開いたとき: そのソースを1回取る。Search Console は、検索（web）を取ったあとに、別の回でディスカバーを取る
    （SEO の画面の数字を先に出すため。2026-12-23 利用者の決定）。"""
    steps: list[Step] = [partial(syncer.run, {source}, site_ids)]
    if source == "gsc":
        steps.append(partial(syncer.run_gsc_discover, site_ids))
    return steps


def _refresh_steps(syncer: Syncer, source: Source, site_ids: list[int]) -> list[Step]:
    """「更新」を押したとき: GA4 は、今日を取ったあとに、別の回で昨日を取り直す（今日の数字を先に出すため。
    昨日の数字も遅れて入るので、1日の初めの回だけでは、その日のうちは少ないまま残った。2026-12-06 利用者の決定）。"""
    steps = _open_steps(syncer, source, site_ids)
    if source == "ga4":
        steps.append(partial(syncer.run_ga4_yesterday, site_ids))
    return steps


class AutoSync:
    """顧客・ソースごとに、裏で動いている取り込みと、終わった回数を持つ。API の中（1つのプロセス）だけで数える。"""

    def __init__(self, make_syncer: Callable[[datetime], Syncer]) -> None:
        self._make_syncer = make_syncer
        self._tasks: dict[tuple[int, Source], asyncio.Task[None]] = {}
        self._finished: defaultdict[tuple[int, Source], int] = defaultdict(int)
        self._lock = asyncio.Lock()  # 同時に頼まれても、同じ顧客・ソースの取り込みを重ねて始めない

    def status(self, tenant_id: int) -> SyncStatus:
        running = [s for s in SOURCES if (task := self._tasks.get((tenant_id, s))) is not None and not task.done()]
        return SyncStatus(running=running, finished={s: self._finished[(tenant_id, s)] for s in SOURCES})

    async def start(self, db: AsyncSession, tenant_id: int) -> SyncStatus:
        """まだの紐づけがあれば、ソースごとに裏で取り込みを始める（動いているソースは重ねて始めない）。"""
        async with self._lock:
            now = datetime.now(JST)
            return self._launch(tenant_id, now, await pending_sites(db, tenant_id, now), _open_steps)

    async def refresh(self, db: AsyncSession, tenant_id: int, sources: Sequence[Source]) -> SyncStatus:
        """「更新」を押したとき。sources の、取り終えていない紐づけを取る（失敗したままのものも。動いているソースは重ねて始めない）。"""
        async with self._lock:
            now = datetime.now(JST)
            return self._launch(tenant_id, now, await unfinished_sites(db, tenant_id, now, sources), _refresh_steps)

    def _launch(
        self, tenant_id: int, now: datetime, plan: dict[Source, list[int]], steps: Callable[[Syncer, Source, list[int]], list[Step]]
    ) -> SyncStatus:
        busy = set(self.status(tenant_id).running)
        for source, site_ids in plan.items():
            # サイト ID は空にしない（Syncer は空だと全サイトを取るため）
            if source not in busy and site_ids:
                task = asyncio.create_task(self._run(tenant_id, source, steps(self._make_syncer(now), source, site_ids)))
                self._tasks[(tenant_id, source)] = task
        return self.status(tenant_id)

    async def _run(self, tenant_id: int, source: Source, steps: list[Step]) -> None:
        for step in steps:
            try:
                await step()
            except Exception:
                log.exception("画面を開いたときの取り込みが途中で止まった（顧客 %s、%s）", tenant_id, source)
            self._finished[(tenant_id, source)] += 1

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

    def make_syncer(now: datetime) -> Syncer:
        return Syncer(
            app.state.sessionmaker,
            app.state.google_factory,
            app.state.bing_client,
            app.state.cloudflare_client,
            app.state.buffer_client,
            app.state.cipher,
            now,
            sitemap_fetcher=app.state.sitemap_fetcher,
            allowed_emails=settings.allowed_email_list,
            report=_report,
        )

    return AutoSync(make_syncer)


@router.post("/sync")
async def start_sync(request: Request, db: Db, user: CurrentUser) -> SyncStatus:
    return await request.app.state.auto_sync.start(db, user.tenant_id)


class RefreshRequest(BaseModel):
    sources: list[Source] = Field(min_length=1)  # 「更新」を押した画面の数字のソース（アクセスは cloudflare）


@router.post("/sync/refresh")
async def refresh_sync(request: Request, db: Db, user: CurrentUser, body: RefreshRequest) -> SyncStatus:
    return await request.app.state.auto_sync.refresh(db, user.tenant_id, body.sources)


@router.get("/sync")
async def sync_status(request: Request, user: CurrentUser) -> SyncStatus:
    return request.app.state.auto_sync.status(user.tenant_id)
