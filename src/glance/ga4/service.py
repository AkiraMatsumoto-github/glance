"""GA4 の画面の数字を、取り込んだ表から集計する（GET /api/ga4…。technical_design.md §6.7）。

応答の形（glance/ga4/schemas.py）と組み立て（glance/ga4/build.py）はデモ（glance/ga4/demo.py）と共通。ここで作るのは数だけ。
- サイトは、GA4 を紐づけた（接続設定の紐づけ先がある）ものだけ。サイトの並び順。
- data_until は、取り込んだ数字がある最終日（今日は途中なので昨日まで）。まだ何も無ければ None（期間は昨日で決める）。
- 言語のフィルターは、期間に出てくる言語から build.language_matches で選んで絞る。「ランディングページなしを除く」は、
  ランディングページを持つ表は landing_page、1時間ごとの表は no_landing で絞る（閲覧ページ・ユーザー数は絞らない）。
- 数のもとの表: カード・推移（日ごと）・ランディングページは全体の表、ユーザー数はユーザー数の表、推移（1時間ごと）は
  1時間ごとの表、チャネル・デバイス・新規/リピーター・国はオーディエンスの表、参照元/メディアは UTM×デバイスの表、
  閲覧ページはページの表、イベントはイベントの表（database_design.md §3）。
"""

from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta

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
)
from glance.ga4 import build
from glance.ga4.build import RowCount
from glance.ga4.schemas import (
    NO_LANDING_PAGE,
    OTHER,
    FlowItem,
    FlowKind,
    FlowPoint,
    FlowRow,
    FlowSite,
    Ga4,
    Ga4Counts,
    Ga4Point,
    Ga4Rows,
    Ga4Site,
    Ga4Totals,
    RowKind,
)
from glance.ids import selected_sites
from glance.jst import JST
from glance.page_titles import page_titles
from glance.periods import CompareName, PeriodName, Range
from glance.report import Bucket

SOURCE_MEDIUM = " / "  # 参照元/メディアの名前（google / organic）。GA4 の表示と同じ形

LandingModel = type[Ga4DailyTotal] | type[Ga4DailyAudience] | type[Ga4DailyUtmDevice] | type[Ga4DailyEvent]


@dataclass(frozen=True)
class _Site:
    site_id: int
    name: str


@dataclass(frozen=True)
class _Filter:
    """言語のフィルター（当たる言語）と「ランディングページなしを除く」。"""

    languages: list[str]
    exclude_no_landing: bool

    def landing(self, model: LandingModel) -> list[ColumnElement[bool]]:
        conditions = [model.language.in_(self.languages)]
        if self.exclude_no_landing:
            conditions.append(model.landing_page != NO_LANDING_PAGE)
        return conditions

    def hourly(self) -> list[ColumnElement[bool]]:
        conditions = [Ga4Hourly.language.in_(self.languages)]
        if self.exclude_no_landing:
            conditions.append(Ga4Hourly.no_landing.is_(False))
        return conditions


async def _sites(db: AsyncSession, tenant_id: int) -> list[_Site]:
    rows = await db.execute(
        select(Site.id, Site.name)
        .join(Connection, (Connection.site_id == Site.id) & (Connection.source == "ga4"))
        .where(Site.tenant_id == tenant_id, Connection.target.is_not(None))
        .order_by(Site.sort_order, Site.id)
    )
    return [_Site(site_id, name) for site_id, name in rows]


async def _until(db: AsyncSession, site_ids: list[int], today: date) -> date | None:
    latest = await db.scalar(select(func.max(Ga4DailyTotal.date)).where(Ga4DailyTotal.site_id.in_(site_ids))) if site_ids else None
    return build.data_until(latest, today)


async def _context(
    db: AsyncSession, tenant_id: int, period: PeriodName, compare: CompareName, today: date, start: date | None, end: date | None
) -> tuple[list[_Site], date | None, Range, Range | None]:
    sites = await _sites(db, tenant_id)
    until = await _until(db, [s.site_id for s in sites], today)
    current, before = build.ranges(period, compare, until or build.default_data_until(today), start, end)
    return sites, until, current, before


async def _languages(db: AsyncSession, site_ids: list[int], ranges: Sequence[Range]) -> list[str]:
    """期間（比べる期間も）に出てくる言語。セッションの多い順。"""
    if not site_ids:
        return []
    sessions = func.sum(Ga4DailyTotal.sessions)
    rows = await db.execute(
        select(Ga4DailyTotal.language, sessions)
        .where(Ga4DailyTotal.site_id.in_(site_ids), or_(*(Ga4DailyTotal.date.between(r.start, r.end) for r in ranges)))
        .group_by(Ga4DailyTotal.language)
        .order_by(sessions.desc(), Ga4DailyTotal.language)
    )
    return [language for language, _ in rows]


def _filter(languages: list[str], choice: str, exclude_no_landing: bool) -> _Filter:
    return _Filter([lang for lang in languages if build.language_matches(choice, lang)], exclude_no_landing)


def _counts(sessions: int | None, page_views: int | None, seconds: int | None) -> Ga4Counts:
    return Ga4Counts(sessions=int(sessions or 0), page_views=int(page_views or 0), engagement_seconds=int(seconds or 0))


def _point(at: datetime, c: Ga4Counts) -> Ga4Point:
    return Ga4Point(time=at, sessions=c.sessions, page_views=c.page_views, engagement_seconds=c.engagement_seconds)


def _sums(model: LandingModel | type[Ga4Hourly]) -> list[ColumnElement[int]]:
    return [func.sum(model.sessions), func.sum(model.page_views), func.sum(model.engagement_seconds)]


# --- 全サイトの様子 ------------------------------------------------------------------------------


async def _totals(db: AsyncSession, site_ids: list[int], r: Range, f: _Filter) -> dict[int, Ga4Totals]:
    counts = {
        site_id: _counts(s, pv, sec)
        for site_id, s, pv, sec in await db.execute(
            select(Ga4DailyTotal.site_id, *_sums(Ga4DailyTotal))
            .where(Ga4DailyTotal.site_id.in_(site_ids), Ga4DailyTotal.date.between(r.start, r.end), *f.landing(Ga4DailyTotal))
            .group_by(Ga4DailyTotal.site_id)
        )
    }
    # ユーザー数は延べ（日ごとの人数の足し算）。ランディングページを持たないので、言語だけで絞る
    users = dict(
        (
            await db.execute(
                select(Ga4Users.site_id, func.sum(Ga4Users.users))
                .where(
                    Ga4Users.site_id.in_(site_ids), Ga4Users.period == "day", Ga4Users.breakdown == "total",
                    Ga4Users.date.between(r.start, r.end), Ga4Users.language.in_(f.languages),
                )
                .group_by(Ga4Users.site_id)
            )
        ).all()
    )
    empty = Ga4Counts()
    result = {}
    for sid in site_ids:
        c = counts.get(sid, empty)
        result[sid] = Ga4Totals(
            sessions=c.sessions, page_views=c.page_views, engagement_seconds=c.engagement_seconds, users=int(users.get(sid) or 0)
        )
    return result


async def _series(db: AsyncSession, site_ids: list[int], r: Range, bucket: Bucket, f: _Filter) -> dict[int, list[Ga4Point]]:
    """サイトごとの、区切りごとの数（期間の全部の区切り。数の無い区切りは 0）。"""
    found: dict[int, dict[datetime, Ga4Counts]] = defaultdict(dict)
    if bucket == "day":
        rows = await db.execute(
            select(Ga4DailyTotal.site_id, Ga4DailyTotal.date, *_sums(Ga4DailyTotal))
            .where(Ga4DailyTotal.site_id.in_(site_ids), Ga4DailyTotal.date.between(r.start, r.end), *f.landing(Ga4DailyTotal))
            .group_by(Ga4DailyTotal.site_id, Ga4DailyTotal.date)
        )
        for site_id, day, s, pv, sec in rows:
            found[site_id][datetime.combine(day, datetime.min.time(), JST)] = _counts(s, pv, sec)
    else:
        rows = await db.execute(
            select(Ga4Hourly.site_id, Ga4Hourly.hour, *_sums(Ga4Hourly))
            .where(Ga4Hourly.site_id.in_(site_ids), *_hours(r), *f.hourly())
            .group_by(Ga4Hourly.site_id, Ga4Hourly.hour)
        )
        for site_id, hour, s, pv, sec in rows:
            found[site_id][hour.astimezone(JST)] = _counts(s, pv, sec)
    starts = build.bucket_starts(r, bucket)
    empty = Ga4Counts()
    return {sid: [_point(at, found[sid].get(at, empty)) for at in starts] for sid in site_ids}


def _hours(r: Range) -> list[ColumnElement[bool]]:
    start = datetime.combine(r.start, datetime.min.time(), JST)
    end = datetime.combine(r.end + timedelta(days=1), datetime.min.time(), JST)
    return [Ga4Hourly.hour >= start, Ga4Hourly.hour < end]


async def _flows(
    db: AsyncSession, site_ids: list[int], r: Range, f: _Filter, kind: FlowKind
) -> dict[int, dict[str, Ga4Counts]]:
    """チャネル（オーディエンスの表）・参照元/メディア（UTM×デバイスの表）ごとの、サイトごとの数。"""
    model, keys = _flow_source(kind)
    rows = await db.execute(
        select(model.site_id, *keys, *_sums(model))
        .where(model.site_id.in_(site_ids), model.date.between(r.start, r.end), *f.landing(model))
        .group_by(model.site_id, *keys)
    )
    result: dict[int, dict[str, Ga4Counts]] = defaultdict(dict)
    for site_id, *rest in rows:
        names, (s, pv, sec) = rest[: len(keys)], rest[len(keys) :]
        result[site_id][SOURCE_MEDIUM.join(names)] = _counts(s, pv, sec)
    return result


def _flow_source(kind: FlowKind) -> tuple[type[Ga4DailyAudience] | type[Ga4DailyUtmDevice], list[InstrumentedAttribute[str]]]:
    if kind == "channel":
        return Ga4DailyAudience, [Ga4DailyAudience.channel]
    return Ga4DailyUtmDevice, [Ga4DailyUtmDevice.source, Ga4DailyUtmDevice.medium]


async def _shares(
    db: AsyncSession, site_ids: list[int], r: Range, f: _Filter, column: InstrumentedAttribute[str]
) -> dict[int, dict[str, int]]:
    rows = await db.execute(
        select(Ga4DailyAudience.site_id, column, func.sum(Ga4DailyAudience.sessions))
        .where(
            Ga4DailyAudience.site_id.in_(site_ids), Ga4DailyAudience.date.between(r.start, r.end), *f.landing(Ga4DailyAudience)
        )
        .group_by(Ga4DailyAudience.site_id, column)
    )
    result: dict[int, dict[str, int]] = defaultdict(dict)
    for site_id, key, sessions in rows:
        result[site_id][key] = int(sessions or 0)
    return result


async def ga4_report(
    db: AsyncSession,
    tenant_id: int,
    period: PeriodName,
    compare: CompareName,
    bucket: Bucket,
    language: str,
    exclude_no_landing: bool,
    today: date,
    start: date | None,
    end: date | None,
) -> Ga4:
    sites, until, current, before = await _context(db, tenant_id, period, compare, today, start, end)
    build.check_bucket(bucket, until or build.default_data_until(today), current, before)
    site_ids = [s.site_id for s in sites]
    periods = [current, *([before] if before else [])]
    all_languages = await _languages(db, site_ids, periods)
    f = _filter(all_languages, language, exclude_no_landing)
    totals = await _totals(db, site_ids, current, f) if site_ids else {}
    compare_totals = await _totals(db, site_ids, before, f) if site_ids and before else None
    series = await _series(db, site_ids, current, bucket, f) if site_ids else {}
    compare_series = await _series(db, site_ids, before, bucket, f) if site_ids and before else None

    async def flow_rows(kind: FlowKind) -> list[FlowRow]:
        now = await _flows(db, site_ids, current, f, kind) if site_ids else {}
        then = await _flows(db, site_ids, before, f, kind) if site_ids and before else None
        return build.flow_rows(site_ids, now, then)

    devices = await _shares(db, site_ids, current, f, Ga4DailyAudience.device) if site_ids else {}
    visitors = await _shares(db, site_ids, current, f, Ga4DailyAudience.new_vs_returning) if site_ids else {}
    return build.overview(
        current,
        before,
        bucket,
        until,
        today,
        await _languages(db, site_ids, [current]),
        [
            Ga4Site(
                site_id=s.site_id,
                name=s.name,
                totals=totals[s.site_id],
                compare_totals=compare_totals[s.site_id] if compare_totals is not None else None,
                series=series[s.site_id],
                compare_series=compare_series[s.site_id] if compare_series is not None else None,
            )
            for s in sites
        ],
        await flow_rows("channel"),
        await flow_rows("source_medium"),
        [build.site_shares(sid, devices.get(sid, {}), visitors.get(sid, {})) for sid in site_ids],
    )


# --- ページ・国・イベントの表 -------------------------------------------------------------------------


async def _landing_counts(
    db: AsyncSession, model: LandingModel, site_ids: list[int], r: Range, f: _Filter, *conditions: ColumnElement[bool]
) -> list[RowCount]:
    """ランディングページごとの数（セッション・PV・エンゲージメント時間）。"""
    rows = await db.execute(
        select(model.site_id, model.landing_page, *_sums(model))
        .where(model.site_id.in_(site_ids), model.date.between(r.start, r.end), *f.landing(model), *conditions)
        .group_by(model.site_id, model.landing_page)
    )
    return [RowCount(site_id, page, None, int(s or 0), int(pv or 0), int(sec or 0)) for site_id, page, s, pv, sec in rows]


async def _row_counts(db: AsyncSession, kind: RowKind, site_ids: list[int], r: Range, f: _Filter) -> list[RowCount]:
    if kind == "landing":
        return await _landing_counts(db, Ga4DailyTotal, site_ids, r, f)
    if kind == "country":
        rows = await db.execute(
            select(Ga4DailyAudience.site_id, Ga4DailyAudience.country, *_sums(Ga4DailyAudience))
            .where(
                Ga4DailyAudience.site_id.in_(site_ids), Ga4DailyAudience.date.between(r.start, r.end),
                *f.landing(Ga4DailyAudience),
            )
            .group_by(Ga4DailyAudience.site_id, Ga4DailyAudience.country)
        )
        return [RowCount(site_id, key, None, int(s or 0), int(pv or 0), int(sec or 0)) for site_id, key, s, pv, sec in rows]
    if kind == "event":
        rows = await db.execute(
            select(Ga4DailyEvent.site_id, Ga4DailyEvent.event_name, func.sum(Ga4DailyEvent.event_count))
            .where(Ga4DailyEvent.site_id.in_(site_ids), Ga4DailyEvent.date.between(r.start, r.end), *f.landing(Ga4DailyEvent))
            .group_by(Ga4DailyEvent.site_id, Ga4DailyEvent.event_name)
        )
        return [RowCount(site_id, key, None, int(n or 0), None, None) for site_id, key, n in rows]
    # 閲覧ページは PV（ランディングページを持たないので、言語だけで絞る）
    rows = await db.execute(
        select(Ga4DailyPage.site_id, Ga4DailyPage.page, func.sum(Ga4DailyPage.page_views))
        .where(
            Ga4DailyPage.site_id.in_(site_ids), Ga4DailyPage.date.between(r.start, r.end),
            Ga4DailyPage.language.in_(f.languages),
        )
        .group_by(Ga4DailyPage.site_id, Ga4DailyPage.page)
    )
    return [RowCount(site_id, key, None, int(n or 0), None, None) for site_id, key, n in rows]


async def _with_titles(db: AsyncSession, site_ids: list[int], counts: list[RowCount]) -> list[RowCount]:
    titles = await page_titles(db, site_ids, {c.key for c in counts if c.key not in (OTHER, NO_LANDING_PAGE)})
    for c in counts:
        c.title = titles.get((c.site_id, c.key))
    return counts


async def ga4_rows(
    db: AsyncSession,
    tenant_id: int,
    kind: RowKind,
    site_id: int | None,
    period: PeriodName,
    compare: CompareName,
    language: str,
    exclude_no_landing: bool,
    today: date,
    start: date | None,
    end: date | None,
) -> Ga4Rows | None:
    """表の行。site_id が None なら全サイト。GA4 を紐づけた自分の顧客のサイトでなければ None。"""
    sites, _until, current, before = await _context(db, tenant_id, period, compare, today, start, end)
    site_ids = [s.site_id for s in sites]
    if site_id is not None:
        if site_id not in site_ids:
            return None
        site_ids = [site_id]
    f = _filter(await _languages(db, site_ids, [current, *([before] if before else [])]), language, exclude_no_landing)
    counts = await _row_counts(db, kind, site_ids, current, f) if site_ids else []
    if kind in ("landing", "page"):
        counts = await _with_titles(db, site_ids, counts)
    then = (
        {(c.site_id, c.key): c.value for c in await _row_counts(db, kind, site_ids, before, f)} if site_ids and before else None
    )
    return build.rows(kind, counts, then)


# --- 流入の行を押したときの中身 -----------------------------------------------------------------------


def _flow_conditions(kind: FlowKind, key: str) -> tuple[list[ColumnElement[bool]], list[ColumnElement[bool]]] | None:
    """チャネル・参照元/メディアの名前で絞る条件（日ごとの表と、1時間ごとの表）。参照元/メディアの形でなければ None。"""
    if kind == "channel":
        return [Ga4DailyAudience.channel == key], [Ga4Hourly.channel == key]
    if SOURCE_MEDIUM not in key:
        return None
    source, medium = key.rsplit(SOURCE_MEDIUM, 1)
    return (
        [Ga4DailyUtmDevice.source == source, Ga4DailyUtmDevice.medium == medium],
        [Ga4Hourly.source == source, Ga4Hourly.medium == medium],
    )


async def ga4_flow(
    db: AsyncSession,
    tenant_id: int,
    kind: FlowKind,
    key: str,
    wanted: list[int],
    period: PeriodName,
    compare: CompareName,
    bucket: Bucket,
    language: str,
    exclude_no_landing: bool,
    today: date,
    start: date | None,
    end: date | None,
) -> FlowItem | None:
    """チャネル・参照元/メディアの中身。画面で選んだサイト（wanted）だけで作る（表と同じサイトの数にするため）。
    期間にセッションが無い・GA4 を紐づけた自分の顧客のサイトでない番号が入っていれば None。"""
    all_sites, until, current, before = await _context(db, tenant_id, period, compare, today, start, end)
    build.check_bucket(bucket, until or build.default_data_until(today), current, before)
    sites = selected_sites(all_sites, wanted)
    if sites is None:
        return None
    site_ids = [s.site_id for s in sites]
    model, _keys = _flow_source(kind)
    found = _flow_conditions(kind, key)
    if not site_ids or found is None:
        return None
    conditions, hourly_conditions = found
    f = _filter(await _languages(db, site_ids, [current, *([before] if before else [])]), language, exclude_no_landing)

    async def totals(r: Range) -> list[Ga4Counts]:
        rows = await db.execute(
            select(*_sums(model)).where(model.site_id.in_(site_ids), model.date.between(r.start, r.end), *f.landing(model), *conditions)
        )
        return [_counts(*row) for row in rows]

    async def series(r: Range) -> dict[int, list[FlowPoint]]:
        found: dict[int, dict[datetime, int]] = defaultdict(dict)
        if bucket == "day":
            rows = await db.execute(
                select(model.site_id, model.date, func.sum(model.sessions))
                .where(model.site_id.in_(site_ids), model.date.between(r.start, r.end), *f.landing(model), *conditions)
                .group_by(model.site_id, model.date)
            )
            for site_id, day, n in rows:
                found[site_id][datetime.combine(day, datetime.min.time(), JST)] = int(n or 0)
        else:
            rows = await db.execute(
                select(Ga4Hourly.site_id, Ga4Hourly.hour, func.sum(Ga4Hourly.sessions))
                .where(Ga4Hourly.site_id.in_(site_ids), *_hours(r), *f.hourly(), *hourly_conditions)
                .group_by(Ga4Hourly.site_id, Ga4Hourly.hour)
            )
            for site_id, hour, n in rows:
                found[site_id][hour.astimezone(JST)] = int(n or 0)
        starts = build.bucket_starts(r, bucket)
        return {sid: [FlowPoint(time=at, sessions=found[sid].get(at, 0)) for at in starts] for sid in site_ids}

    now_series = await series(current)
    before_series = await series(before) if before else None
    landing = await _with_titles(db, site_ids, await _landing_counts(db, model, site_ids, current, f, *conditions))
    landing_before = (
        {(c.site_id, c.key): c.value for c in await _landing_counts(db, model, site_ids, before, f, *conditions)}
        if before
        else None
    )
    return build.flow_item(
        bucket,
        [
            FlowSite(
                site_id=s.site_id,
                name=s.name,
                series=now_series[s.site_id],
                compare_series=before_series[s.site_id] if before_series is not None else None,
            )
            for s in sites
        ],
        await totals(current),
        await totals(before) if before else None,
        landing,
        landing_before,
    )
