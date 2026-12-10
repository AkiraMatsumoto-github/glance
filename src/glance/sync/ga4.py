"""GA4 の取り込み（data_sources.md §1・§2・§2.1・§6、database_design.md §3）。

- 日ごとの表は、「取得済みの最終日の3日前」から今日までを、1日ずつ取り直して上書きする（Search Console と同じ。初めては
  3ヶ月前の月初から）。1日分は、全部の表を GA4 から（並べて）取ってから、表ごとに消して入れ直す（表の間で同じ日がそろうように）。
  過去分: months を渡すと（コマンドの --months）、その月数前の月初から、どれかの表でまだ取っていない日も取る（Search Console と
  同じ。2026-12-10 利用者の依頼で、1年分を取るために足した）。途中で失敗したら、そこで止める（次回は、取得済みの最終日から続ける）。
- 過去の日（確定していない3日）は、1日1回取り直せば十分とする。今日（日本時間）の取り込みですでに取り直していれば、今日の分だけを
  取る（「更新」は押すたびに取り込むので、毎回3日前から取ると50秒ほどかかった。2026-12-01 利用者の決定）。1時間ごとの表も同じ。
  「更新」では、今日を取ったあとに昨日を取り直す（run_yesterday。GA4 は昨日の数字も数時間遅れて入るので、1日の初めの回が
  早い時刻だと、その日のうちは昨日が少ないまま残った。今日の数字を先に出すため、別の回にする。2026-12-06 利用者の決定）。
- ランディングページは、日ごとに、全体の表のセッションの多い順に上位300と、残りを足した「(その他)」にまとめる。上位300は
  全体の表で決め、ランディングページを持つどの表も同じページを残す（(not set) はいつも残す。2026-11-30 利用者の決定）。
  閲覧ページは、PV の多い順に上位300と「(その他)」（タイトルは空）。
- 1時間ごとの表は、日ごとの表とは別に、1時間ごとの表の取得済みの最終日の3日前から今日まで（昨日までの14日より前は取らない。
  data_sources.md §2.1）。日ごとの表の範囲に合わせると、途中で止まった日が二度と埋まらなかった（2026-12-01 のレビュー）。
  今日の分は、日ごとの表と同じく、取ったときまでの途中の数（画面の「今日」。取り直すのは「更新」を押したとき。2026-12-01 利用者の決定）。
  ランディングページなしのセッションとそれ以外を、2回に分けて取る。昨日までの14日より前の行は消す。
- 文字列は、制御文字を除き、長さを切る（glance/sync/values.py の clip。そろえて同じになった行は足し合わせる）。
- GA4 が一部の行を (other) にまとめた日は、取得ログの note に残す。
- 紐づけた（サイトを追加した）利用者の許可で呼ぶ。プロパティは接続設定の紐づけ先（target。サイトのプロパティ ID）。
"""

import asyncio
from collections import defaultdict
from collections.abc import Coroutine, Iterable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import ColumnElement, delete, func, select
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
from glance.ga4_data import (
    HOUR_FORMAT,
    NOT_SET,
    OTHER,
    USERS_BREAKDOWN,
    USERS_DAILY_TOTAL,
    USERS_PERIOD,
    hourly_first_day,
    hours_between,
)
from glance.google.client import Ga4Match, Ga4ReportRow, GoogleClient
from glance.google.factory import GoogleFactory
from glance.jst import JST, day_start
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
from glance.sync.values import LONG_TEXT_BYTES, SHORT_TEXT_BYTES, clip, page_path

LANDING_TOP = 300  # ランディングページ・閲覧ページは、日ごとに上位300まで（database_design.md §3）
ROW_LIMIT = 100_000  # 1回の取得の行数（GA4 の上限は25万）。超える日は offset で続きを取る
# プロパティごとに、同時に呼ぶ数（GA4 の上限は、プロパティごとに同時に10。2026-12-01 に、全サイト合わせて5から変えた）
GA4_CONCURRENCY = 5
RELINK = "GA4 のプロパティを見られる利用者で、サイトを追加し直してください"
OTHER_ROW_NOTE = "GA4 が一部の行を (other) にまとめた日があります"
LANDING_PAGE = "landingPage"
PAGE_PATH = "pagePath"
PAGE_TITLE = "pageTitle"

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
    [PAGE_PATH, PAGE_TITLE, "language"],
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
# ユーザー数は、日ごとの全体（言語ごと）だけ（glance/ga4_data.py。database_design.md §3 の週・月・内訳は、使うときに足す）。
# 画面のカードは延べの人数（users）を使う。新規・アクティブは、コホート分析に使うために持つ（2026-12-01 利用者の決定）
USERS = Ga4Table(
    Ga4Users,
    ["language"],
    ["language"],
    ["totalUsers", "newUsers", "activeUsers"],
    ["users", "new_users", "active_users"],
    fixed={"period": USERS_PERIOD, "breakdown": USERS_BREAKDOWN, "breakdown_value": ""},
    scope=USERS_DAILY_TOTAL,
)
DAILY_TABLES = [TOTALS, PAGES, AUDIENCE, UTM_DEVICE, EVENTS, USERS]

HOURLY_TABLE = Ga4Hourly.__tablename__
HOURLY_DIMS = ["dateHour", "sessionDefaultChannelGroup", "sessionSource", "sessionMedium", "sessionCampaignName", "deviceCategory", "language"]
HOURLY_COLUMNS = ["hour", "channel", "source", "medium", "campaign", "device", "language"]

Key = tuple[str, ...]


def dim_value(dim: str, value: str) -> str:
    """GA4 の値をそろえる。ランディングページ・ページはパスにする（クエリ文字列つきは同じページになる）。どれも制御文字を除き、
    長さを切る（glance/sync/values.py）。"""
    if dim in (LANDING_PAGE, PAGE_PATH):
        return page_path(value)
    return clip(value, LONG_TEXT_BYTES if dim == PAGE_TITLE else SHORT_TEXT_BYTES)


def merge_rows(dims: list[str], rows: Iterable[Ga4ReportRow]) -> dict[Key, list[int]]:
    """GA4 の行を、そろえた軸ごとに足し合わせる（そろえて同じになった行は1行にする）。"""
    merged: dict[Key, list[int]] = {}
    for row in rows:
        key = tuple(dim_value(d, v) for d, v in zip(dims, row.dims, strict=True))
        total = merged.setdefault(key, [0] * len(row.metrics))
        for i, value in enumerate(row.metrics):
            total[i] += round(value)
    return merged


def top_pages(merged: dict[Key, list[int]], page_at: int) -> set[str]:
    """page_at 番目の軸のページのうち、最初の指標（全体の表はセッション、閲覧ページは PV）の多い順に上位 LANDING_TOP と (not set)。"""
    totals: dict[str, int] = defaultdict(int)
    for key, metrics in merged.items():
        totals[key[page_at]] += metrics[0]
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


async def all_of[T](calls: list[Coroutine[Any, Any, T]]) -> list[T]:
    """並べて呼び、全部の結果を順に返す。どれかが失敗したら残りを止め、その失敗をそのまま上げる（取得ログに理由の文を残すため）。"""
    try:
        async with asyncio.TaskGroup() as group:
            tasks = [group.create_task(call) for call in calls]
    except ExceptionGroup as e:
        raise e.exceptions[0] from None
    return [task.result() for task in tasks]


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
    return [
        {
            "site_id": site_id,
            "no_landing": no_landing,
            **dict(zip(HOURLY_COLUMNS, [datetime.strptime(hour, HOUR_FORMAT).replace(tzinfo=JST), *rest], strict=True)),
            **dict(zip(COMMON_COLUMNS, metrics, strict=True)),
        }
        for (hour, *rest), metrics in merge_rows(HOURLY_DIMS, rows).items()
    ]


class Ga4Sync:
    """1つのサイトの GA4 を取る。"""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        log: SyncLog,
        today: date,
        google_factory: GoogleFactory,
        allowed_emails: list[str],
        months: int | None,
    ) -> None:
        self._sessions = sessions
        self._log = log
        self._today = today
        self._months = months  # 過去分を取るとき、何ヶ月前の月初から取るか（None ならふだんの取り込み）
        self._google_factory = google_factory
        self._allowed_emails = allowed_emails
        self._slots: defaultdict[str, asyncio.Semaphore] = defaultdict(lambda: asyncio.Semaphore(GA4_CONCURRENCY))

    async def run(self, site: Site, connection: Connection) -> list[Outcome]:
        """取得済みの最終日の3日前から今日まで（今日の取り込みで過去の日をもう取り直していれば、今日だけ）。過去分を取るときは、
        その前のまだ取っていない日も（日ごとの表だけ）。"""
        return await self._run_days(site, connection, await self._days(site.id), await self._hourly_days(site.id))

    async def run_yesterday(self, site: Site, connection: Connection) -> list[Outcome]:
        """昨日だけを取り直す（「更新」で今日を取ったあと。GA4 は昨日の数字も遅れて入るため。glance/sync/auto.py）。"""
        yesterday = [self._today - timedelta(days=1)]
        return await self._run_days(site, connection, yesterday, yesterday)

    async def _run_days(self, site: Site, connection: Connection, days: list[date], hourly_days: list[date]) -> list[Outcome]:
        """days（日ごとの表）と hourly_days（1時間ごとの表）を古い順に取り、表ごとに取得ログを書く。"""
        started_at = datetime.now(UTC)
        target = connection.target
        assert target
        daily_end: date | None = None  # 取り終えた最後の日
        hourly_end: date | None = None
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
                daily_end = day
            for day in hourly_days:
                rows[HOURLY_TABLE] += await self._hourly_day(site.id, target, client, day)
                hourly_end = day
            await self._drop_old_hours(site.id)
        except Exception as e:  # noqa: BLE001 ここで止め、次回は取得済みの最終日から続ける
            error = error_text(e)
        note = f"{OTHER_ROW_NOTE}（{other_days}日）" if other_days else None
        spans = {t.name: (days, daily_end) for t in DAILY_TABLES} | {HOURLY_TABLE: (hourly_days, hourly_end)}
        return [
            await self._log.write(
                site, "ga4", name, target=target, started_at=started_at, start=asked[0] if asked else None,
                end=end, rows=rows[name], error=error, note=note,
            )
            for name, (asked, end) in spans.items()
        ]

    async def _days(self, site_id: int) -> list[date]:
        """日ごとの表で取る日（古い順）。表ごとの取得済みの最終日のうち、いちばん古い日の3日前から今日まで（あとから足した表も、
        初めの範囲から埋まるように）。どれかの表がまだ一度も取れていなければ、3ヶ月前の月初から。
        過去分を取るときは、months ヶ月前の月初からその前の日までのうち、どれかの表でまだ取っていない日（数字が無く、取得ログでも
        取り終えていない日）を前に足す（1日分は全部の表を一緒に取るので、表ごとには分けない）。"""
        latest: list[date | None] = []
        async with self._sessions() as db:
            for t in DAILY_TABLES:
                stored = await db.scalar(select(func.max(t.model.date)).where(t.model.site_id == site_id, *t.scope))
                latest.append(await last_fetched(db, site_id, t.name, stored))
            known = [d for d in latest if d is not None]
            oldest = min(known) if len(known) == len(latest) else None
            start = resume_from(months_ago(self._today, FIRST_MONTHS), oldest)
            start = await self._skip_refetched(db, site_id, [t.name for t in DAILY_TABLES], start)
            days = span_days(start, self._today)
            if self._months is None:
                return days
            first = months_ago(self._today, self._months)
            have = set.intersection(
                *[
                    set(
                        await db.scalars(
                            select(t.model.date)
                            .where(t.model.site_id == site_id, *t.scope, t.model.date >= first, t.model.date < start)
                            .distinct()
                        )
                    )
                    | await asked_days(db, site_id, t.name, first, start)
                    for t in DAILY_TABLES
                ]
            )
            return missing_past_days(first, start, have) + days

    async def _hourly_days(self, site_id: int) -> list[date]:
        """1時間ごとの表で取る日（古い順）。1時間ごとの表の取得済みの最終日の3日前から今日まで。昨日までの HOURLY_DAYS 日より前は
        取らない（まだ一度も取っていなければ、その全部と今日）。"""
        async with self._sessions() as db:
            last = await db.scalar(select(func.max(Ga4Hourly.hour)).where(Ga4Hourly.site_id == site_id))
            latest = await last_fetched(db, site_id, HOURLY_TABLE, last.astimezone(JST).date() if last else None)
            start = resume_from(hourly_first_day(self._today), latest)
            return span_days(await self._skip_refetched(db, site_id, [HOURLY_TABLE], start), self._today)

    async def _skip_refetched(self, db: AsyncSession, site_id: int, tables: list[str], start: date) -> date:
        """取る範囲の始まり。どの表も、start から今日までを取り終えた回があれば（今日の取り込みで、過去の日をもう取り直して
        いる）、今日だけにする（過去の日は、1日1回取り直せば十分）。そうでなければ start のまま。"""
        done = await db.scalar(
            select(func.count(func.distinct(SyncRun.table_name))).where(
                SyncRun.site_id == site_id,
                SyncRun.table_name.in_(tables),
                SyncRun.start_date <= start,
                SyncRun.end_date >= self._today,
            )
        )
        return self._today if done == len(tables) else start

    async def _day(self, site_id: int, property_id: str, client: GoogleClient, day: date) -> tuple[dict[str, int], bool]:
        """1日分の日ごとの表を全部（並べて）取って入れ直す。表ごとの行数と、(other) にまとめられたかを返す。"""
        reports = await all_of([self._fetch(client, property_id, t.dims, t.metrics, None, day) for t in DAILY_TABLES])
        fetched = {t.name: report for t, report in zip(DAILY_TABLES, reports, strict=True)}
        other = any(o for _rows, o in fetched.values())
        merged = {t.name: merge_rows(t.dims, fetched[t.name][0]) for t in DAILY_TABLES}
        landing_keep = top_pages(merged[TOTALS.name], TOTALS.dims.index(LANDING_PAGE))
        page_keep = top_pages(merged[PAGES.name], PAGES.dims.index(PAGE_PATH))
        values: dict[str, list[dict[str, Any]]] = {}
        for t in DAILY_TABLES:
            rows = merged[t.name]
            if LANDING_PAGE in t.dims:
                rows = fold_pages(rows, t.dims.index(LANDING_PAGE), landing_keep, blank={})
            elif t is PAGES:
                rows = fold_pages(rows, PAGES.dims.index(PAGE_PATH), page_keep, blank={PAGES.dims.index(PAGE_TITLE): ""})
            values[t.name] = table_values(t, site_id, day, rows)
        async with self._sessions() as db:
            await wait_turn(db, "ga4", site_id, day)
            for t in DAILY_TABLES:
                await db.execute(delete(t.model).where(t.model.site_id == site_id, t.model.date == day, *t.scope))
                await insert_rows(db, t.model, values[t.name])
            await db.commit()
        return {name: len(rows) for name, rows in values.items()}, other

    async def _hourly_day(self, site_id: int, property_id: str, client: GoogleClient, day: date) -> int:
        """1日分の1時間ごとの表。ランディングページなしのセッションと、それ以外を分けて（並べて）取る。"""
        kinds = (True, False)  # ランディングページなしか
        reports = await all_of(
            [
                self._fetch(client, property_id, HOURLY_DIMS, COMMON_METRICS, Ga4Match(LANDING_PAGE, NOT_SET, negate=not no_landing), day)
                for no_landing in kinds
            ]
        )
        values = [v for no_landing, (rows, _other) in zip(kinds, reports, strict=True) for v in hourly_values(site_id, no_landing, rows)]
        async with self._sessions() as db:
            await wait_turn(db, HOURLY_TABLE, site_id, day)
            await db.execute(delete(Ga4Hourly).where(Ga4Hourly.site_id == site_id, *hours_between(day, day)))
            await insert_rows(db, Ga4Hourly, values)
            await db.commit()
        return len(values)

    async def _drop_old_hours(self, site_id: int) -> None:
        """1時間ごとの表は、昨日までの HOURLY_DAYS 日と今日だけ持つ。"""
        async with self._sessions() as db:
            cutoff = day_start(hourly_first_day(self._today))
            await db.execute(delete(Ga4Hourly).where(Ga4Hourly.site_id == site_id, Ga4Hourly.hour < cutoff))
            await db.commit()

    async def _fetch(
        self, client: GoogleClient, property_id: str, dims: list[str], metrics: list[str], match: Ga4Match | None, day: date
    ) -> tuple[list[Ga4ReportRow], bool]:
        rows: list[Ga4ReportRow] = []
        other = False
        while True:
            offset = len(rows)
            report = await with_quota_retries(
                self._slots[property_id], lambda: client.ga4_report(property_id, day, dims, metrics, match, offset, ROW_LIMIT)
            )
            rows.extend(report.rows)
            other = other or report.other_row
            if not report.rows or len(rows) >= report.row_count:
                return rows, other
