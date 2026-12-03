"""GA4 の画面の数字を、取り込んだ表から集計する（GET /api/ga4…。technical_design.md §6.7）。

応答の形（glance/ga4/schemas.py）と組み立て（glance/ga4/build.py）はデモ（glance/ga4/demo.py）と共通。ここで作るのは数だけ。
- サイトは、GA4 を紐づけた（接続設定の紐づけ先がある）ものだけ。サイトの並び順。
- data_until は、丸1日の数字がある最終日（今日は途中なので昨日まで）。まだ何も無ければ None。期間は、これに関わらず昨日までで決める。
  fetched_at は、今日の数字を取り込んだ時刻（今日の数字は、この時刻までの途中の数）。
- 言語のフィルターは、期間に出てくる言語から build.language_matches で選んで絞る。「ランディングページなしを除く」は、
  ランディングページを持つ表は landing_page、1時間ごとの表は no_landing で絞る（閲覧ページ・ユーザー数は絞らない）。
- 比べる期間の数は、比べる期間の初日より前から取り込んだ数字があるサイトだけで出す（ほかのサイトは「前と比べて」を出さない）。
- 数のもとの表: カード・推移（日ごと）・ランディングページは全体の表、ユーザー数はユーザー数の表、推移（1時間ごと）は
  1時間ごとの表、チャネル・デバイス・新規/リピーター・国はオーディエンスの表、参照元/メディアは UTM×デバイスの表、
  閲覧ページはページの表、イベントはイベントの表（database_design.md §3）。
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime

from sqlalchemy import ColumnElement, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import InstrumentedAttribute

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
from glance.ga4 import build
from glance.ga4.build import Periods, RowCount
from glance.ga4.schemas import (
    FlowItem,
    FlowKind,
    FlowPoint,
    FlowRow,
    FlowSite,
    Ga4,
    Ga4Counts,
    Ga4PeriodName,
    Ga4Point,
    Ga4Row,
    Ga4Rows,
    Ga4Site,
    Ga4Totals,
    RowKind,
)
from glance.ga4_data import NOT_SET, USERS_DAILY_TOTAL, hours_between
from glance.ids import selected_sites
from glance.jst import JST, day_start
from glance.page_titles import page_titles
from glance.periods import CompareName, Range
from glance.report import Bucket

SOURCE_MEDIUM = " / "  # 参照元/メディアの名前（google / organic）。GA4 の表示と同じ形

SessionModel = type[Ga4DailyTotal] | type[Ga4DailyAudience] | type[Ga4DailyUtmDevice]  # セッション・PV・時間を持つ日ごとの表
LandingModel = SessionModel | type[Ga4DailyEvent]  # ランディングページを持つ表
LanguageModel = LandingModel | type[Ga4DailyPage] | type[Ga4Users]  # 言語を持つ日ごとの表


@dataclass(frozen=True)
class _Site:
    site_id: int
    name: str


@dataclass(frozen=True)
class _Scope:
    """数を足す範囲。サイトと、言語のフィルター（当たる言語）と「ランディングページなしを除く」。"""

    site_ids: list[int]
    languages: list[str]
    exclude_no_landing: bool

    def only(self, site_ids: list[int]) -> "_Scope":
        return replace(self, site_ids=site_ids)

    def by_language(self, model: LanguageModel, r: Range) -> list[ColumnElement[bool]]:
        """日ごとの表の、期間 r の行。言語だけで絞る（閲覧ページ・ユーザー数は、ランディングページを持たない）。"""
        return [model.site_id.in_(self.site_ids), model.date.between(r.start, r.end), model.language.in_(self.languages)]

    def daily(self, model: LandingModel, r: Range) -> list[ColumnElement[bool]]:
        """ランディングページを持つ日ごとの表の、期間 r の行。"""
        conditions = self.by_language(model, r)
        if self.exclude_no_landing:
            conditions.append(model.landing_page != NOT_SET)
        return conditions

    def hourly(self, r: Range) -> list[ColumnElement[bool]]:
        """1時間ごとの表の、期間 r の行。"""
        conditions = [
            Ga4Hourly.site_id.in_(self.site_ids), *hours_between(r.start, r.end), Ga4Hourly.language.in_(self.languages)
        ]
        if self.exclude_no_landing:
            conditions.append(Ga4Hourly.no_landing.is_(False))
        return conditions


@dataclass(frozen=True)
class _Compare:
    """比べる期間と、比べられるサイト（比べる期間の初日より前から、取り込んだ数字がある）だけの範囲。"""

    scope: _Scope
    r: Range


def _source_medium(model: type[Ga4DailyUtmDevice] | type[Ga4Hourly]) -> ColumnElement[str]:
    return model.source + SOURCE_MEDIUM + model.medium


@dataclass(frozen=True)
class _FlowSource:
    """流入の表の1種類の、数のもとの表と、行の名前（日ごとの表と1時間ごとの表）。"""

    model: type[Ga4DailyAudience] | type[Ga4DailyUtmDevice]
    daily: ColumnElement[str]
    hourly: ColumnElement[str]


FLOW_SOURCES: dict[FlowKind, _FlowSource] = {
    "channel": _FlowSource(Ga4DailyAudience, Ga4DailyAudience.channel, Ga4Hourly.channel),
    "source_medium": _FlowSource(Ga4DailyUtmDevice, _source_medium(Ga4DailyUtmDevice), _source_medium(Ga4Hourly)),
}


async def _context(
    db: AsyncSession,
    tenant_id: int,
    period: Ga4PeriodName,
    compare: CompareName,
    now: datetime,
    start: date | None,
    end: date | None,
) -> tuple[list[_Site], Periods]:
    found = await db.execute(
        select(Site.id, Site.name)
        .join(Connection, (Connection.site_id == Site.id) & (Connection.source == "ga4"))
        .where(Site.tenant_id == tenant_id, Connection.target.is_not(None))
        .order_by(Site.sort_order, Site.id)
    )
    sites = [_Site(site_id, name) for site_id, name in found]
    latest = await db.scalar(select(func.max(Ga4DailyTotal.date)).where(Ga4DailyTotal.site_id.in_([s.site_id for s in sites])))
    return sites, build.periods(period, compare, now, latest, start, end)


async def _fetched_at(db: AsyncSession, site_ids: list[int], today: date) -> datetime | None:
    """今日の数字を取り込んだ時刻（全体の表を今日まで取れた、いちばん新しい回の始まり）。まだ今日の分が無ければ None。"""
    at = await db.scalar(
        select(func.max(SyncRun.started_at)).where(
            SyncRun.site_id.in_(site_ids), SyncRun.table_name == Ga4DailyTotal.__tablename__, SyncRun.end_date >= today
        )
    )
    return at.astimezone(JST) if at else None


async def _languages(db: AsyncSession, site_ids: list[int], ranges: Sequence[Range]) -> list[str]:
    """期間（比べる期間も）に出てくる言語。セッションの多い順。"""
    sessions = func.sum(Ga4DailyTotal.sessions)
    rows = await db.execute(
        select(Ga4DailyTotal.language, sessions)
        .where(Ga4DailyTotal.site_id.in_(site_ids), or_(*(Ga4DailyTotal.date.between(r.start, r.end) for r in ranges)))
        .group_by(Ga4DailyTotal.language)
        .order_by(sessions.desc(), Ga4DailyTotal.language)
    )
    return [language for language, _ in rows]


async def _scope(db: AsyncSession, site_ids: list[int], p: Periods, language: str, exclude_no_landing: bool) -> _Scope:
    languages = await _languages(db, site_ids, p.ranges)
    return _Scope(site_ids, [lang for lang in languages if build.language_matches(language, lang)], exclude_no_landing)


async def _compare(db: AsyncSession, scope: _Scope, p: Periods) -> _Compare | None:
    """比べる範囲。比べないときは None。GA4 は初めに3ヶ月前の月初からしか取らないので、前年などと比べると、しばらくは
    比べられないサイトがある（0 と比べて「新しい」と出さないため。2026-12-01 のレビュー）。"""
    if p.before is None:
        return None
    first = select(func.min(Ga4DailyTotal.date)).where(Ga4DailyTotal.site_id == Site.id).scalar_subquery()
    found = set(await db.scalars(select(Site.id).where(Site.id.in_(scope.site_ids), first <= p.before.start)))
    return _Compare(scope.only([sid for sid in scope.site_ids if sid in found]), p.before)


def _counts(sessions: int | None, page_views: int | None, seconds: int | None) -> Ga4Counts:
    return Ga4Counts(sessions=int(sessions or 0), page_views=int(page_views or 0), engagement_seconds=int(seconds or 0))


def _sums(model: SessionModel | type[Ga4Hourly]) -> list[ColumnElement[int]]:
    return [func.sum(model.sessions), func.sum(model.page_views), func.sum(model.engagement_seconds)]


async def _buckets(
    db: AsyncSession,
    model: SessionModel,
    scope: _Scope,
    r: Range,
    bucket: Bucket,
    now: datetime,
    daily: list[ColumnElement[bool]],
    hourly: list[ColumnElement[bool]],
) -> dict[int, list[tuple[datetime, Ga4Counts]]]:
    """サイトごとの、区切りごとの数（期間の、今までに始まった全部の区切り。数の無い区切りは 0）。日ごとは model、
    1時間ごとは1時間ごとの表から。daily・hourly は、さらに絞る条件（日ごとの表と1時間ごとの表。流入の中身のチャネルなど）。"""
    found: dict[int, dict[datetime, Ga4Counts]] = defaultdict(dict)
    if bucket == "day":
        days = await db.execute(
            select(model.site_id, model.date, *_sums(model))
            .where(*scope.daily(model, r), *daily)
            .group_by(model.site_id, model.date)
        )
        for site_id, day, s, pv, sec in days:
            found[site_id][day_start(day)] = _counts(s, pv, sec)
    else:
        hours = await db.execute(
            select(Ga4Hourly.site_id, Ga4Hourly.hour, *_sums(Ga4Hourly))
            .where(*scope.hourly(r), *hourly)
            .group_by(Ga4Hourly.site_id, Ga4Hourly.hour)
        )
        for site_id, hour, s, pv, sec in hours:
            found[site_id][hour.astimezone(JST)] = _counts(s, pv, sec)
    starts = build.bucket_starts(r, bucket, now)
    return {sid: [(at, found[sid].get(at, Ga4Counts())) for at in starts] for sid in scope.site_ids}


async def _counts_by(
    db: AsyncSession, model: SessionModel, key: ColumnElement[str], scope: _Scope, r: Range, *conditions: ColumnElement[bool]
) -> list[RowCount]:
    """key ごとの数（セッション・PV・エンゲージメント時間）。"""
    rows = await db.execute(
        select(model.site_id, key, *_sums(model)).where(*scope.daily(model, r), *conditions).group_by(model.site_id, key)
    )
    return [RowCount(site_id, name, int(s or 0), int(pv or 0), int(sec or 0)) for site_id, name, s, pv, sec in rows]


# --- 全サイトの様子 ------------------------------------------------------------------------------


async def _totals(db: AsyncSession, scope: _Scope, r: Range) -> dict[int, Ga4Totals]:
    counts = {
        site_id: _counts(s, pv, sec)
        for site_id, s, pv, sec in await db.execute(
            select(Ga4DailyTotal.site_id, *_sums(Ga4DailyTotal))
            .where(*scope.daily(Ga4DailyTotal, r))
            .group_by(Ga4DailyTotal.site_id)
        )
    }
    # ユーザー数は延べ（日ごとの人数の足し算）。ランディングページを持たないので、言語だけで絞る
    users = dict(
        (
            await db.execute(
                select(Ga4Users.site_id, func.sum(Ga4Users.users))
                .where(*scope.by_language(Ga4Users, r), *USERS_DAILY_TOTAL)
                .group_by(Ga4Users.site_id)
            )
        ).all()
    )
    return {
        sid: Ga4Totals(**counts.get(sid, Ga4Counts()).model_dump(), users=int(users.get(sid) or 0)) for sid in scope.site_ids
    }


def _points(buckets: list[tuple[datetime, Ga4Counts]]) -> list[Ga4Point]:
    return [Ga4Point(time=at, **c.model_dump()) for at, c in buckets]


async def _flows(db: AsyncSession, scope: _Scope, r: Range, kind: FlowKind) -> dict[int, dict[str, Ga4Counts]]:
    """チャネル（オーディエンスの表）・参照元/メディア（UTM×デバイスの表）ごとの、サイトごとの数（scope のどのサイトも入れる）。"""
    fs = FLOW_SOURCES[kind]
    result: dict[int, dict[str, Ga4Counts]] = {sid: {} for sid in scope.site_ids}
    for c in await _counts_by(db, fs.model, fs.daily, scope, r):
        result[c.site_id][c.key] = build.sum_rows([c])
    return result


async def _shares(db: AsyncSession, scope: _Scope, r: Range, column: InstrumentedAttribute[str]) -> dict[int, dict[str, int]]:
    rows = await db.execute(
        select(Ga4DailyAudience.site_id, column, func.sum(Ga4DailyAudience.sessions))
        .where(*scope.daily(Ga4DailyAudience, r))
        .group_by(Ga4DailyAudience.site_id, column)
    )
    result: dict[int, dict[str, int]] = defaultdict(dict)
    for site_id, key, sessions in rows:
        result[site_id][key] = int(sessions or 0)
    return result


async def ga4_report(
    db: AsyncSession,
    tenant_id: int,
    period: Ga4PeriodName,
    compare: CompareName,
    bucket: Bucket,
    language: str,
    exclude_no_landing: bool,
    now: datetime,
    start: date | None,
    end: date | None,
) -> Ga4:
    sites, p = await _context(db, tenant_id, period, compare, now, start, end)
    build.check_bucket(bucket, p)
    site_ids = [s.site_id for s in sites]
    scope = await _scope(db, site_ids, p, language, exclude_no_landing)
    then = await _compare(db, scope, p)
    totals = await _totals(db, scope, p.current)
    series = await _buckets(db, Ga4DailyTotal, scope, p.current, bucket, p.now, [], [])
    before_totals = await _totals(db, then.scope, then.r) if then else {}
    before_series = await _buckets(db, Ga4DailyTotal, then.scope, then.r, bucket, p.now, [], []) if then else {}

    async def flow_rows(kind: FlowKind) -> list[FlowRow]:
        before = await _flows(db, then.scope, then.r, kind) if then else {}
        return build.flow_rows(site_ids, await _flows(db, scope, p.current, kind), before)

    devices = await _shares(db, scope, p.current, Ga4DailyAudience.device)
    visitors = await _shares(db, scope, p.current, Ga4DailyAudience.new_vs_returning)
    return build.overview(
        p,
        bucket,
        await _fetched_at(db, site_ids, p.today),
        await _languages(db, site_ids, [p.current]),
        [
            Ga4Site(
                site_id=s.site_id,
                name=s.name,
                totals=totals[s.site_id],
                compare_totals=before_totals.get(s.site_id),
                series=_points(series[s.site_id]),
                compare_series=_points(before_series[s.site_id]) if s.site_id in before_series else None,
            )
            for s in sites
        ],
        await flow_rows("channel"),
        await flow_rows("source_medium"),
        [build.site_shares(sid, devices.get(sid, {}), visitors.get(sid, {})) for sid in site_ids],
    )


# --- ページ・国・イベントの表 -------------------------------------------------------------------------


async def _values_by(
    db: AsyncSession,
    model: type[Ga4DailyEvent] | type[Ga4DailyPage],
    key: InstrumentedAttribute[str],
    value: InstrumentedAttribute[int],
    conditions: list[ColumnElement[bool]],
) -> list[RowCount]:
    """key ごとの1つの数（イベントの回数・閲覧ページの PV）。"""
    rows = await db.execute(select(model.site_id, key, func.sum(value)).where(*conditions).group_by(model.site_id, key))
    return [RowCount(site_id, name, int(n or 0), None, None) for site_id, name, n in rows]


async def _row_counts(db: AsyncSession, kind: RowKind, scope: _Scope, r: Range) -> list[RowCount]:
    if kind == "landing":
        return await _counts_by(db, Ga4DailyTotal, Ga4DailyTotal.landing_page, scope, r)
    if kind == "country":
        return await _counts_by(db, Ga4DailyAudience, Ga4DailyAudience.country, scope, r)
    if kind == "event":
        return await _values_by(db, Ga4DailyEvent, Ga4DailyEvent.event_name, Ga4DailyEvent.event_count, scope.daily(Ga4DailyEvent, r))
    # 閲覧ページは PV（ランディングページを持たないので、言語だけで絞る）
    return await _values_by(db, Ga4DailyPage, Ga4DailyPage.page, Ga4DailyPage.page_views, scope.by_language(Ga4DailyPage, r))


async def _add_titles(db: AsyncSession, site_ids: list[int], rows: list[Ga4Row]) -> None:
    """表に出す行（上位 TOP 件まで）だけに、ページのタイトルを付ける。"""
    build.add_titles(rows, await page_titles(db, site_ids, build.title_paths(rows)))


async def ga4_rows(
    db: AsyncSession,
    tenant_id: int,
    kind: RowKind,
    wanted: list[int],
    period: Ga4PeriodName,
    compare: CompareName,
    language: str,
    exclude_no_landing: bool,
    now: datetime,
    start: date | None,
    end: date | None,
) -> Ga4Rows | None:
    """表の行。画面で選んだサイト（wanted）だけで作る（上のカードの選択と連動させる。2026-12-01 利用者の依頼）。
    GA4 を紐づけた自分の顧客のサイトでない番号が入っていれば None。"""
    all_sites, p = await _context(db, tenant_id, period, compare, now, start, end)
    sites = selected_sites(all_sites, wanted)
    if sites is None:
        return None
    site_ids = [s.site_id for s in sites]
    scope = await _scope(db, site_ids, p, language, exclude_no_landing)
    then = await _compare(db, scope, p)
    before = build.by_site(then.scope.site_ids, await _row_counts(db, kind, then.scope, then.r)) if then else {}
    result = build.rows(kind, await _row_counts(db, kind, scope, p.current), before)
    if kind in build.TITLED:
        await _add_titles(db, site_ids, result.rows)
    return result


# --- 流入の行を押したときの中身 -----------------------------------------------------------------------


async def ga4_flow(
    db: AsyncSession,
    tenant_id: int,
    kind: FlowKind,
    key: str,
    wanted: list[int],
    period: Ga4PeriodName,
    compare: CompareName,
    bucket: Bucket,
    language: str,
    exclude_no_landing: bool,
    now: datetime,
    start: date | None,
    end: date | None,
) -> FlowItem | None:
    """チャネル・参照元/メディアの中身。画面で選んだサイト（wanted）だけで作る（表と同じサイトの数にするため）。
    期間にセッションが無い・GA4 を紐づけた自分の顧客のサイトでない番号が入っていれば None。"""
    all_sites, p = await _context(db, tenant_id, period, compare, now, start, end)
    build.check_bucket(bucket, p)
    sites = selected_sites(all_sites, wanted)
    if sites is None:
        return None
    site_ids = [s.site_id for s in sites]
    scope = await _scope(db, site_ids, p, language, exclude_no_landing)
    then = await _compare(db, scope, p)
    fs = FLOW_SOURCES[kind]
    named = fs.daily == key

    async def series(s: _Scope, r: Range) -> dict[int, list[FlowPoint]]:
        buckets = await _buckets(db, fs.model, s, r, bucket, p.now, [named], [fs.hourly == key])
        return {sid: [FlowPoint(time=at, sessions=c.sessions) for at, c in points] for sid, points in buckets.items()}

    async def landing(s: _Scope, r: Range) -> dict[int, list[RowCount]]:
        return build.by_site(s.site_ids, await _counts_by(db, fs.model, fs.model.landing_page, s, r, named))

    now_series = await series(scope, p.current)
    before_series = await series(then.scope, then.r) if then else {}
    now = await landing(scope, p.current)
    before = await landing(then.scope, then.r) if then else {}
    item = build.flow_item(
        bucket,
        [
            FlowSite(
                site_id=s.site_id, name=s.name, series=now_series[s.site_id], compare_series=before_series.get(s.site_id)
            )
            for s in sites
        ],
        # 合計は、ランディングページの行を足して出す（同じ表・同じ条件なので、問い合わせを増やさない）
        {sid: build.sum_rows(counts) for sid, counts in now.items()},
        {sid: build.sum_rows(counts) for sid, counts in before.items()},
        [c for counts in now.values() for c in counts],
        before,
    )
    if item is not None:
        await _add_titles(db, site_ids, item.landing)
    return item
