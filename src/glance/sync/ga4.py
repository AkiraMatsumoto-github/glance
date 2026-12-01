"""GA4 の取り込み（data_sources.md §1・§2・§2.1・§6、database_design.md §3）。

- 日ごとの表は、「取得済みの最終日の3日前」から今日までを、1日ずつ取り直して上書きする（Search Console と同じ。初めては
  3ヶ月前の月初から）。1日分は、全部の表を GA4 から取ってから、表ごとに消して入れ直す（表の間で同じ日がそろうように）。
  途中で失敗したら、そこで止める（次回は、取得済みの最終日から続ける）。
- ランディングページは、日ごとに、全体の表のセッションの多い順に上位300と、残りを足した「(その他)」にまとめる。上位300は
  全体の表で決め、ランディングページを持つどの表も同じページを残す（(not set) はいつも残す。2026-11-30 利用者の決定）。
  閲覧ページは、PV の多い順に上位300と「(その他)」（タイトルは空）。
- 1時間ごとの表は、日ごとの表と同じ日のうち、直近14日の昨日まで（今日の分は自動では取らない。data_sources.md §2.1）。
  ランディングページなしのセッションとそれ以外を、2回に分けて取る。14日より前の行は消す。
- GA4 が一部の行を (other) にまとめた日は、取得ログの note に残す。
- 紐づけた（サイトを追加した）利用者の許可で呼ぶ。プロパティは接続設定の紐づけ先（target。サイトのプロパティ ID）。
"""

import asyncio
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, time, timedelta
from typing import Any

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from glance.db.models import (
    Connection,
    Ga4DailyAudience,
    Ga4DailyEvent,
    Ga4DailyPage,
    Ga4DailyTotal,
    Ga4DailyUtmDevice,
    Ga4Hourly,
    Ga4Users,
    Site,
    SyncRun,
)
from glance.ga4.schemas import HOURLY_DAYS, OTHER
from glance.google.client import Ga4Match, Ga4ReportRow, GoogleClient
from glance.google.factory import GoogleFactory
from glance.jst import JST
from glance.sync.common import (
    CHUNK,
    FIRST_MONTHS,
    OVERLAP_DAYS,
    Outcome,
    SyncLog,
    error_text,
    months_ago,
    span_days,
    wait_turn,
)
from glance.sync.google import linked_client, with_quota_retries
from glance.sync.values import NOT_SET, page_path

LANDING_TOP = 300  # ランディングページ・閲覧ページは、日ごとに上位300まで（database_design.md §3）
ROW_LIMIT = 100_000  # 1回の取得の行数（GA4 の上限は25万）。超える日は offset で続きを取る
GA4_CONCURRENCY = 5  # サイトをまたいで、同時に呼ぶ数（GA4 の上限は、プロパティごとに同時に10）
RELINK = "GA4 のプロパティを見られる利用者で、サイトを追加し直してください"
OTHER_ROW_NOTE = "GA4 が一部の行を (other) にまとめた日があります"
LANDING_PAGE = "landingPage"
PAGE_PATH = "pagePath"
HOUR_FORMAT = "%Y%m%d%H"  # GA4 の dateHour

# GA4 の共通の指標（database_design.md §3）と、入れる列
COMMON_METRICS = ["sessions", "engagedSessions", "screenPageViews", "userEngagementDuration", "keyEvents"]
COMMON_COLUMNS = ["sessions", "engaged_sessions", "page_views", "engagement_seconds", "key_events"]

Ga4Model = (
    type[Ga4DailyTotal]
    | type[Ga4DailyPage]
    | type[Ga4DailyAudience]
    | type[Ga4DailyUtmDevice]
    | type[Ga4DailyEvent]
    | type[Ga4Users]
)


@dataclass(frozen=True)
class Ga4Table:
    """日ごとの表。dims は GA4 の軸（日付は1日ずつ聞くので入れない）、columns はそれを入れる列（同じ順）。"""

    model: Ga4Model
    dims: list[str]
    columns: list[str]
    metrics: list[str]
    metric_columns: list[str]
    fixed: dict[str, str] = field(default_factory=dict)  # どの行にも入れる値（ユーザー数の期間の単位・内訳の種類など）
    scope: tuple[ColumnElement[bool], ...] = ()  # 1日分を消すときの絞り込み（fixed と同じ値の行だけ）

    @property
    def name(self) -> str:
        return self.model.__tablename__


TOTALS = Ga4Table(Ga4DailyTotal, ["language", LANDING_PAGE], ["language", "landing_page"], COMMON_METRICS, COMMON_COLUMNS)
PAGES = Ga4Table(
    Ga4DailyPage,
    [PAGE_PATH, "pageTitle", "language"],
    ["page", "page_title", "language"],
    ["screenPageViews", "userEngagementDuration"],
    ["page_views", "engagement_seconds"],
)
AUDIENCE = Ga4Table(
    Ga4DailyAudience,
    ["sessionDefaultChannelGroup", "deviceCategory", "newVsReturning", "countryId", "language", LANDING_PAGE],
    ["channel", "device", "new_vs_returning", "country", "language", "landing_page"],
    COMMON_METRICS,
    COMMON_COLUMNS,
)
UTM_DEVICE = Ga4Table(
    Ga4DailyUtmDevice,
    [
        "sessionSource", "sessionMedium", "sessionCampaignName", "sessionManualTerm", "sessionManualAdContent",
        "deviceCategory", "language", LANDING_PAGE,
    ],
    ["source", "medium", "campaign", "term", "content", "device", "language", "landing_page"],
    COMMON_METRICS,
    COMMON_COLUMNS,
)
EVENTS = Ga4Table(
    Ga4DailyEvent,
    ["eventName", "sessionDefaultChannelGroup", "deviceCategory", "language", LANDING_PAGE],
    ["event_name", "channel", "device", "language", "landing_page"],
    ["eventCount"],
    ["event_count"],
)
# ユーザー数は、いまは画面のカードに使う、日ごとの全体（言語ごと）だけ（database_design.md §3 の週・月・内訳は、使うときに足す）
USERS = Ga4Table(
    Ga4Users,
    ["language"],
    ["language"],
    ["totalUsers", "newUsers", "activeUsers"],
    ["users", "new_users", "active_users"],
    fixed={"period": "day", "breakdown": "total", "breakdown_value": ""},
    scope=(Ga4Users.period == "day", Ga4Users.breakdown == "total"),
)
DAILY_TABLES = [TOTALS, PAGES, AUDIENCE, UTM_DEVICE, EVENTS, USERS]

HOURLY_TABLE = Ga4Hourly.__tablename__
HOURLY_DIMS = ["dateHour", "sessionDefaultChannelGroup", "sessionSource", "sessionMedium", "sessionCampaignName", "deviceCategory", "language"]
HOURLY_COLUMNS = ["hour", "channel", "source", "medium", "campaign", "device", "language"]

Key = tuple[str, ...]


def merge_rows(table: Ga4Table, rows: Iterable[Ga4ReportRow]) -> dict[Key, list[int]]:
    """GA4 の行を、そろえた軸ごとに足し合わせる（ランディングページ・ページはパスにそろえる。クエリ文字列つきは同じページになる）。"""
    merged: dict[Key, list[int]] = {}
    for row in rows:
        key = tuple(page_path(v) if d in (LANDING_PAGE, PAGE_PATH) else v for d, v in zip(table.dims, row.dims, strict=True))
        total = merged.setdefault(key, [0] * len(table.metrics))
        for i, value in enumerate(row.metrics):
            total[i] += round(value)
    return merged


def top_pages(merged: dict[Key, list[int]], page_at: int, rank_metric: int) -> set[str]:
    """page_at 番目の軸のページのうち、rank_metric 番目の指標の多い順に上位 LANDING_TOP と (not set)。"""
    totals: dict[str, int] = defaultdict(int)
    for key, metrics in merged.items():
        totals[key[page_at]] += metrics[rank_metric]
    ranked = sorted((p for p in totals if p != NOT_SET), key=lambda p: (-totals[p], p))
    return {*ranked[:LANDING_TOP], NOT_SET}


def fold_pages(merged: dict[Key, list[int]], page_at: int, keep: set[str], blank: dict[int, str]) -> dict[Key, list[int]]:
    """keep に無いページ（page_at 番目の軸）を OTHER に足す。OTHER の行では、blank の軸（位置 → 値）を置き換える
    （閲覧ページのタイトルを空にする）。"""
    folded: dict[Key, list[int]] = {}
    for key, metrics in merged.items():
        if key[page_at] not in keep:
            key = tuple(OTHER if i == page_at else blank.get(i, v) for i, v in enumerate(key))
        total = folded.setdefault(key, [0] * len(metrics))
        for i, value in enumerate(metrics):
            total[i] += value
    return folded


def table_values(table: Ga4Table, site_id: int, day: date, rows: dict[Key, list[int]]) -> list[dict[str, Any]]:
    return [
        {
            "site_id": site_id,
            "date": day,
            **table.fixed,
            **dict(zip(table.columns, key, strict=True)),
            **dict(zip(table.metric_columns, m, strict=True)),
        }
        for key, m in rows.items()
    ]


def hourly_values(site_id: int, no_landing: bool, rows: Iterable[Ga4ReportRow]) -> list[dict[str, Any]]:
    values = []
    for row in rows:
        hour = datetime.strptime(row.dims[0], HOUR_FORMAT).replace(tzinfo=JST)
        values.append(
            {
                "site_id": site_id,
                "no_landing": no_landing,
                **dict(zip(HOURLY_COLUMNS, [hour, *row.dims[1:]], strict=True)),
                **dict(zip(COMMON_COLUMNS, (round(v) for v in row.metrics), strict=True)),
            }
        )
    return values


def day_start(day: date) -> datetime:
    return datetime.combine(day, time(), JST)


class Ga4Sync:
    """1つのサイトの GA4 を取る。"""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        log: SyncLog,
        today: date,
        google_factory: GoogleFactory,
        allowed_emails: list[str],
    ) -> None:
        self._sessions = sessions
        self._log = log
        self._today = today
        self._google_factory = google_factory
        self._allowed_emails = {e.lower() for e in allowed_emails}
        self._slots = asyncio.Semaphore(GA4_CONCURRENCY)

    async def run(self, site: Site, connection: Connection) -> list[Outcome]:
        started_at = datetime.now(UTC)
        target = connection.target
        assert target
        days = await self._days(site.id)
        hourly_days = [d for d in days if self._today - timedelta(days=HOURLY_DAYS) <= d < self._today]
        fetched: list[date] = []
        hourly_fetched: list[date] = []
        rows = dict.fromkeys([*(t.name for t in DAILY_TABLES), HOURLY_TABLE], 0)
        other_days = 0
        error = None
        try:
            client = await linked_client(self._sessions, self._google_factory, self._allowed_emails, site, connection, RELINK)
            for day in days:
                counts, other = await self._day(site.id, target, client, day)
                for name, count in counts.items():
                    rows[name] += count
                other_days += other
                fetched.append(day)
            for day in hourly_days:
                rows[HOURLY_TABLE] += await self._hourly_day(site.id, target, client, day)
                hourly_fetched.append(day)
            await self._drop_old_hours(site.id)
        except Exception as e:  # noqa: BLE001 ここで止め、次回は取得済みの最終日から続ける
            error = error_text(e)
        note = f"{OTHER_ROW_NOTE}（{other_days}日）" if other_days else None
        spans = {t.name: (days, fetched) for t in DAILY_TABLES} | {HOURLY_TABLE: (hourly_days, hourly_fetched)}
        return [
            await self._log.write(
                site, "ga4", name, target=target, started_at=started_at, start=asked[0] if asked else None,
                end=done[-1] if done else None, rows=rows[name], error=error, note=note,
            )
            for name, (asked, done) in spans.items()
        ]

    async def _days(self, site_id: int) -> list[date]:
        """取る日（古い順）。表ごとの取得済みの最終日のうち、いちばん古い日の3日前から今日まで（あとから足した表も、初めの
        範囲から埋まるように）。数字が1日も無い表は、前回までに取り終えた日を使う。どれかの表がまだ一度も取れていなければ、
        3ヶ月前の月初から。"""
        backfill = months_ago(self._today, FIRST_MONTHS)
        latest: list[date | None] = []
        async with self._sessions() as db:
            for t in DAILY_TABLES:
                last = await db.scalar(select(func.max(t.model.date)).where(t.model.site_id == site_id, *t.scope))
                if last is None:
                    last = await db.scalar(
                        select(func.max(SyncRun.end_date)).where(SyncRun.site_id == site_id, SyncRun.table_name == t.name)
                    )
                latest.append(last)
        known = [d for d in latest if d is not None]
        start = backfill if len(known) < len(latest) else max(backfill, min(known) - timedelta(days=OVERLAP_DAYS))
        return span_days(start, self._today)

    async def _day(self, site_id: int, property_id: str, client: GoogleClient, day: date) -> tuple[dict[str, int], bool]:
        """1日分の日ごとの表を全部取って入れ直す。表ごとの行数と、(other) にまとめられたかを返す。"""
        fetched = {t.name: await self._fetch(client, property_id, t.dims, t.metrics, None, day) for t in DAILY_TABLES}
        other = any(o for _rows, o in fetched.values())
        merged = {t.name: merge_rows(t, fetched[t.name][0]) for t in DAILY_TABLES}
        landing_keep = top_pages(merged[TOTALS.name], TOTALS.dims.index(LANDING_PAGE), rank_metric=0)
        page_keep = top_pages(merged[PAGES.name], PAGES.dims.index(PAGE_PATH), rank_metric=0)
        values: dict[str, list[dict[str, Any]]] = {}
        for t in DAILY_TABLES:
            rows = merged[t.name]
            if LANDING_PAGE in t.dims:
                rows = fold_pages(rows, t.dims.index(LANDING_PAGE), landing_keep, blank={})
            elif t is PAGES:
                rows = fold_pages(rows, PAGES.dims.index(PAGE_PATH), page_keep, blank={PAGES.dims.index("pageTitle"): ""})
            values[t.name] = table_values(t, site_id, day, rows)
        async with self._sessions() as db:
            await wait_turn(db, "ga4", site_id, day)
            for t in DAILY_TABLES:
                await db.execute(delete(t.model).where(t.model.site_id == site_id, t.model.date == day, *t.scope))
                await self._insert(db, t.model, values[t.name])
            await db.commit()
        return {name: len(rows) for name, rows in values.items()}, other

    async def _hourly_day(self, site_id: int, property_id: str, client: GoogleClient, day: date) -> int:
        """1日分の1時間ごとの表。ランディングページなしのセッションと、それ以外を分けて取る。"""
        values: list[dict[str, Any]] = []
        for no_landing in (True, False):
            match = Ga4Match(LANDING_PAGE, NOT_SET, negate=not no_landing)
            rows, _other = await self._fetch(client, property_id, HOURLY_DIMS, COMMON_METRICS, match, day)
            values += hourly_values(site_id, no_landing, rows)
        async with self._sessions() as db:
            await wait_turn(db, HOURLY_TABLE, site_id, day)
            await db.execute(
                delete(Ga4Hourly).where(
                    Ga4Hourly.site_id == site_id, Ga4Hourly.hour >= day_start(day), Ga4Hourly.hour < day_start(day + timedelta(days=1))
                )
            )
            await self._insert(db, Ga4Hourly, values)
            await db.commit()
        return len(values)

    async def _drop_old_hours(self, site_id: int) -> None:
        """1時間ごとの表は、直近 HOURLY_DAYS 日だけ持つ。"""
        async with self._sessions() as db:
            cutoff = day_start(self._today - timedelta(days=HOURLY_DAYS))
            await db.execute(delete(Ga4Hourly).where(Ga4Hourly.site_id == site_id, Ga4Hourly.hour < cutoff))
            await db.commit()

    @staticmethod
    async def _insert(db: AsyncSession, model: Ga4Model | type[Ga4Hourly], rows: list[dict[str, Any]]) -> None:
        for i in range(0, len(rows), CHUNK):
            await db.execute(pg_insert(model), rows[i : i + CHUNK])

    async def _fetch(
        self, client: GoogleClient, property_id: str, dims: list[str], metrics: list[str], match: Ga4Match | None, day: date
    ) -> tuple[list[Ga4ReportRow], bool]:
        rows: list[Ga4ReportRow] = []
        other = False
        while True:
            offset = len(rows)
            report = await with_quota_retries(
                self._slots, lambda: client.ga4_report(property_id, day, dims, metrics, match, offset, ROW_LIMIT)
            )
            rows.extend(report.rows)
            other = other or report.other_row
            if not report.rows or len(rows) >= report.row_count:
                return rows, other
