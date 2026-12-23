"""Search Console の取り込み（data_sources.md §1・§3・§6、database_design.md §4）。

- 表ごとに「取得済みの最終日の3日前」から今日までを、1日ずつ取り直して上書きする。初めては3ヶ月前の月初から。
  1日分は、消してから入れ直す（取り直しで消えた行も消える）。途中で失敗したら、その表はそこで止める
  （次回は、取得済みの最終日から続ける）。少ないクエリは、月の数字が確定した後（翌月8日以降）に整理する。
- 過去分: months を渡すと（コマンドの --months）、その月数前の月初から、まだ取っていない日も取る（16ヶ月前まで。数字のある日と、
  取得ログで取り終えた日（数字が無かった日も）は取り直さない）。
- ディスカバー: 検索（web）とは別の表に、同じ決まりで取る。SEO の画面の数字を待たせないよう、検索の表・サイトマップのあとに
  別の回で取る（run_discover。glance/sync/auto.py）。
- サイトマップ: Search Console に登録したサイトマップを読み、載っている URL（パス）を入れ替える（インデックスの目安に使う）。
"""

import asyncio
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from functools import partial
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from glance.db.models import Connection, GscDiscoverPage, GscPage, GscQueryPage, GscSite, Site, SitemapUrl, SyncRun
from glance.google.client import GoogleClient, GscRow, SearchType
from glance.google.factory import GoogleFactory
from glance.sync.common import (
    FIRST_MONTHS,
    Outcome,
    SyncLog,
    asked_days,
    error_text,
    insert_rows,
    last_fetched,
    missing_past_days,
    months_ago,
    resume_from,
    span_days,
    wait_turn,
)
from glance.sync.google import linked_client, with_quota_retries
from glance.sync.sitemap import SitemapFetcher, sitemap_paths
from glance.sync.values import country_code, device, page_path

MAX_MONTHS = 16  # GSC は16ヶ月前まで（data_sources.md §6）
ROW_LIMIT = 25_000  # 1回の取得の上限。これを超える日は startRow で続きを取る
# GSC の上限は、利用者ごとに1分1,200回。同時に呼ぶのは3つまでにし、上限に当たったら待ってやり直す（glance/sync/google.py）
GSC_CONCURRENCY = 3
RELINK = "設定で Search Console を紐づけ直してください"
SMALL_QUERY_IMPRESSIONS = 10  # 月の表示回数がこれ未満のクエリを整理する（data_sources.md §3）

GscModel = type[GscSite] | type[GscPage] | type[GscQueryPage] | type[GscDiscoverPage]


@dataclass(frozen=True)
class GscTable:
    """表と、Search Console に頼む検索タイプ・軸（dimensions）。"""

    model: GscModel
    search_type: SearchType
    dims: list[str]


GSC_TABLES: dict[str, GscTable] = {
    "gsc_site": GscTable(GscSite, "web", ["date", "country", "device"]),
    "gsc_page": GscTable(GscPage, "web", ["date", "page", "device"]),
    "gsc_query_page": GscTable(GscQueryPage, "web", ["date", "query", "page"]),
    "gsc_discover_page": GscTable(GscDiscoverPage, "discover", ["date", "page"]),
}
SITEMAP_TABLE = "sitemap_urls"
CLEANUP_TABLE = "gsc_query_cleanup"


def _table_names(search_type: SearchType) -> list[str]:
    return [name for name, table in GSC_TABLES.items() if table.search_type == search_type]


def _next_month(month: date) -> date:
    return months_ago(month, -1)


# --- 1行をそろえる ---------------------------------------------------------------------------


def _gsc_key(dims: list[str], row: GscRow) -> tuple[Any, ...]:
    convert: dict[str, Callable[[str], Any]] = {
        "date": date.fromisoformat,
        "country": country_code,
        "device": device,
        "page": page_path,
        "query": str,
    }
    return tuple(convert[dim](value) for dim, value in zip(dims, row.keys, strict=True))


def gsc_values(site_id: int, table: GscTable, rows: Iterable[GscRow]) -> list[dict[str, Any]]:
    """API の行を表の行にする。そろえた後に同じ軸になった行（パスが同じ URL など）は足し合わせる。掲載順位は、検索（web）の表だけに入れる。"""
    merged: dict[tuple[Any, ...], list[float]] = {}
    for row in rows:
        total = merged.setdefault(_gsc_key(table.dims, row), [0, 0, 0.0])
        total[0] += row.clicks
        total[1] += row.impressions
        if row.position is not None:
            total[2] += row.position * row.impressions
    values = []
    for key, (clicks, impressions, weighted) in merged.items():
        value = dict(zip(table.dims, key, strict=True))
        value.update(site_id=site_id, clicks=int(clicks), impressions=int(impressions))
        if table.search_type == "web":
            value.update(position=weighted / impressions if impressions else 0.0, position_weighted=weighted)
        values.append(value)
    return values


# --- 取り込み ---------------------------------------------------------------------------------


class GscSync:
    """1つのサイトの Search Console を取る。紐づけた利用者の許可で呼ぶ。"""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        log: SyncLog,
        today: date,
        google_factory: GoogleFactory,
        sitemap_fetcher: SitemapFetcher,
        allowed_emails: list[str],
        months: int | None = None,
    ) -> None:
        self._sessions = sessions
        self._log = log
        self._today = today
        self._months = months  # 過去分を取るとき、何ヶ月前の月初から取るか（None ならふだんの取り込み）
        self._google_factory = google_factory
        self._sitemaps = sitemap_fetcher
        self._allowed_emails = allowed_emails
        self._slots = asyncio.Semaphore(GSC_CONCURRENCY)  # サイトをまたいで、同時に呼ぶ数を抑える

    async def run(self, site: Site, connection: Connection) -> list[Outcome]:
        """検索（web）の表・少ないクエリの整理・サイトマップ。"""
        tables = _table_names("web")
        return await self._with_client(site, connection, [*tables, SITEMAP_TABLE], partial(self._web, site, tables))

    async def run_discover(self, site: Site, connection: Connection) -> list[Outcome]:
        """ディスカバーの表。"""
        tables = _table_names("discover")
        return await self._with_client(site, connection, tables, partial(self._tables, site, tables))

    async def _with_client(
        self, site: Site, connection: Connection, tables: list[str], job: Callable[[str, GoogleClient], Awaitable[list[Outcome]]]
    ) -> list[Outcome]:
        """紐づけ先と、紐づけた利用者の許可で呼ぶクライアントを渡して job を動かす。許可を使えなければ、tables の失敗をログに残す。"""
        started_at = datetime.now(UTC)
        target = connection.target
        assert target
        try:
            client = await linked_client(self._sessions, self._google_factory, self._allowed_emails, site, connection, RELINK)
        except Exception as e:  # noqa: BLE001 ログに残して、ほかのサイトは続ける
            return [
                await self._log.write(site, "gsc", table, target=target, started_at=started_at, error=error_text(e))
                for table in tables
            ]
        return await job(target, client)

    async def _tables(self, site: Site, tables: list[str], target: str, client: GoogleClient) -> list[Outcome]:
        return list(await asyncio.gather(*(self._table(site, target, client, table) for table in tables)))

    async def _web(self, site: Site, tables: list[str], target: str, client: GoogleClient) -> list[Outcome]:
        outcomes = await self._tables(site, tables, target, client)
        query_run = next(o for o in outcomes if o.table == "gsc_query_page")
        # 途中で失敗した月は、月の数字がそろっていないので整理しない（次回、取り終えてから整理する）
        if query_run.error is None and query_run.start is not None and query_run.end is not None:
            outcomes.append(await self._clean_queries(site, target, query_run.start, query_run.end))
        outcomes.append(await self._sitemap(site, target, client))
        return outcomes

    async def _start(self, site_id: int, model: GscModel, table: str) -> date:
        """取得済みの最終日の3日前。数字のある最終日を使う（直近の確定していない日を取り直すため）。

        まだ数字が1日もなければ（サイトを始める前の期間など）、前回までに取り終えた日から続ける。
        """
        async with self._sessions() as db:
            stored = await db.scalar(select(func.max(model.date)).where(model.site_id == site_id))
            latest = await last_fetched(db, site_id, table, stored)
        return resume_from(months_ago(self._today, FIRST_MONTHS), latest)

    async def _days(self, site_id: int, model: GscModel, table: str) -> list[date]:
        """取る日（古い順）。ふだんは _start から今日まで。過去分を取るときは、months ヶ月前の月初から
        _start の前の日までのうち、まだ取っていない日も足す（数字のある日と、取得ログで取り終えた日は取り直さない）。"""
        start = await self._start(site_id, model, table)
        days = span_days(start, self._today)
        if self._months is None:
            return days
        oldest = months_ago(self._today, min(self._months, MAX_MONTHS))
        async with self._sessions() as db:
            have = set(
                await db.scalars(
                    select(model.date).where(model.site_id == site_id, model.date >= oldest, model.date < start).distinct()
                )
            )
            have |= await asked_days(db, site_id, table, oldest, start)
        return missing_past_days(oldest, start, have) + days

    async def _table(self, site: Site, target: str, client: GoogleClient, table: str) -> Outcome:
        spec = GSC_TABLES[table]
        started_at = datetime.now(UTC)
        days = await self._days(site.id, spec.model, table)
        fetched: list[date] = []
        rows, error = 0, None
        try:
            for day in days:
                rows += await self._day(site.id, target, client, spec, day)
                fetched.append(day)
        except Exception as e:  # noqa: BLE001 ここで止め、次回は取得済みの最終日から続ける
            error = error_text(e)
        start = days[0] if days else None
        end = fetched[-1] if fetched else None
        return await self._log.write(
            site, "gsc", table, target=target, started_at=started_at, start=start, end=end, rows=rows, error=error
        )

    async def _day(self, site_id: int, target: str, client: GoogleClient, table: GscTable, day: date) -> int:
        model = table.model
        fetched: list[GscRow] = []
        while True:
            page = await self._call(client, target, day, table, len(fetched))
            fetched.extend(page)
            if len(page) < ROW_LIMIT:
                break
        values = gsc_values(site_id, table, fetched)
        async with self._sessions() as db:
            await wait_turn(db, model.__tablename__, site_id, day)
            await db.execute(delete(model).where(model.site_id == site_id, model.date == day))
            await insert_rows(db, model, values)
            await db.commit()
        return len(values)

    async def _call(self, client: GoogleClient, target: str, day: date, table: GscTable, start_row: int) -> list[GscRow]:
        return await with_quota_retries(
            self._slots,
            lambda: client.gsc_search_analytics(target, table.search_type, day, day, table.dims, start_row, ROW_LIMIT),
        )

    async def _clean_queries(self, site: Site, target: str, start: date, end: date) -> Outcome:
        """月の数字が確定した後（翌月8日以降）に、その月の表示回数が10回未満のクエリを、クエリ表から消す。

        今回取った月と、まだ整理していない月が対象。取れる最初の月（16ヶ月前。過去分を取ったとき）は、Search Console に月の途中から
        しか残っておらず月の数字がそろわないので整理しない。サイト全体の数字は gsc_site から出すので影響しない。
        月ごとに、取得ログに整理した月と消した行数を残す。
        """
        started_at = datetime.now(UTC)
        oldest = months_ago(self._today, MAX_MONTHS)
        async with self._sessions() as db:
            done = set(
                await db.scalars(
                    select(SyncRun.start_date).where(SyncRun.site_id == site.id, SyncRun.table_name == CLEANUP_TABLE, SyncRun.ok)
                )
            )
            months_with_data = {
                m.date() if isinstance(m, datetime) else m
                for m in await db.scalars(
                    select(func.date_trunc("month", GscQueryPage.date)).where(GscQueryPage.site_id == site.id).distinct()
                )
            }
            fetched = set()
            month = start.replace(day=1)
            while month <= end:
                fetched.add(month)
                month = _next_month(month)
            eligible = {
                m
                for m in fetched | (months_with_data - done)
                if m > oldest and self._today >= _next_month(m) + timedelta(days=7)
            }
            removed = 0
            for month in sorted(eligible):
                in_month = (
                    (GscQueryPage.site_id == site.id) & (GscQueryPage.date >= month) & (GscQueryPage.date < _next_month(month))
                )
                small = (
                    select(GscQueryPage.query)
                    .where(in_month)
                    .group_by(GscQueryPage.query)
                    .having(func.sum(GscQueryPage.impressions) < SMALL_QUERY_IMPRESSIONS)
                )
                result = await db.execute(
                    delete(GscQueryPage)
                    .where(in_month, GscQueryPage.query.in_(small))
                    .execution_options(synchronize_session=False)
                )
                count: int = result.rowcount  # type: ignore[attr-defined]
                removed += count
                db.add(
                    SyncRun(site_id=site.id, source="gsc", table_name=CLEANUP_TABLE, target=target, start_date=month,
                            end_date=_next_month(month) - timedelta(days=1), rows=count, ok=True, started_at=started_at)
                )
            await db.commit()
        outcome = Outcome(site.name, "gsc", CLEANUP_TABLE, min(eligible, default=None), max(eligible, default=None), removed)
        self._log.report(outcome)
        return outcome

    async def _sitemap(self, site: Site, target: str, client: GoogleClient) -> Outcome:
        """サイトマップの URL を入れ替える。読めなかったら前のままにする。紐づけたサイトの外は読まない。"""
        started_at = datetime.now(UTC)
        try:
            async with self._slots:
                sitemaps = await client.gsc_sitemaps(target)
            if not sitemaps:
                raise RuntimeError("Search Console にサイトマップが登録されていません")
            paths = sorted(await sitemap_paths(self._sitemaps, sitemaps, target))
            async with self._sessions() as db:
                await wait_turn(db, SITEMAP_TABLE, site.id)
                await db.execute(delete(SitemapUrl).where(SitemapUrl.site_id == site.id))
                await insert_rows(db, SitemapUrl, [{"site_id": site.id, "path": p} for p in paths])
                await db.commit()
        except Exception as e:  # noqa: BLE001
            return await self._log.write(site, "gsc", SITEMAP_TABLE, target=target, started_at=started_at, error=error_text(e))
        return await self._log.write(
            site, "gsc", SITEMAP_TABLE, target=target, started_at=started_at, start=self._today, end=self._today, rows=len(paths)
        )
