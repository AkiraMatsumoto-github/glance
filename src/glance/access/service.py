"""本物のアクセスの数（GET /api/access…。technical_design.md §6.6、screen_design.md §9）。

Cloudflare から取り込んで貯めた数（glance/sync/cloudflare.py、database_design.md §10）を DB から取る。
期間は glance/access/periods.py、応答の組み立てはデモと共通の glance/access/build.py（ここは数を取るだけ）。
- 直近24時間は1時間ごとの表、7日・30日は1日ごとの表から取る
- 出すのは、ログインした人の顧客のサイトのうち、Cloudflare を紐づけたものだけ
- UA から運営会社を引くのは、取り込んだ Radar のボットの一覧（radar_bots）
ページ・UA×ページは、区切りごとに多い順の上位だけを持つので、行の中身の「来たページ」「来た UA」は上位の分だけ。
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime

from sqlalchemy import ColumnElement, and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from glance.access import build
from glance.access.bots import BotMatcher, RadarBot, short_name
from glance.access.build import AgentCount, CrawlerMember
from glance.access.periods import Window, windows
from glance.access.schemas import (
    Access,
    AccessCompare,
    AccessCrawlers,
    AccessItem,
    AccessPeriod,
    AccessPoint,
    AccessSiteDetail,
    AccessTotals,
    CrawlerItem,
    ItemKind,
    ItemPage,
    ItemPoint,
    ItemTotals,
    PageRow,
    SecurityAction,
    SiteRef,
)
from glance.db.models import (
    CfAction,
    CfAgent,
    CfAgentStat,
    CfCrossStat,
    CfPageStat,
    CfPath,
    CfSiteStat,
    Connection,
    Site,
    SyncRun,
)
from glance.db.models import RadarBot as RadarBotRow
from glance.ids import parse_id, selected_sites
from glance.jst import JST
from glance.sync.cloudflare import HOUR_TABLE

StatModel = type[CfAgentStat] | type[CfPageStat]  # ステータス・対応ごとの数を持つ表
BucketModel = type[CfSiteStat] | type[CfAgentStat] | type[CfPageStat] | type[CfCrossStat]
ACTIONS: dict[int, SecurityAction] = {CfAction.BLOCK: "block", CfAction.CHALLENGE: "challenge"}
StatusRows = list[tuple[int, SecurityAction | None, int]]


def _in(model: BucketModel, w: Window) -> list[ColumnElement[bool]]:
    """期間の区切りの行（その粒度の表の、期間の最初から最後の区切りまで）。"""
    return [model.granularity == w.bucket, model.at >= w.buckets[0], model.at <= w.buckets[-1]]


def _sums(model: StatModel) -> list[ColumnElement[int]]:
    """回数と、ステータス・対応ごとの回数（名前は AgentCount・ItemTotals の項目に合わせる）。"""

    def where(condition: ColumnElement[bool]) -> ColumnElement[int]:
        return func.coalesce(func.sum(model.requests).filter(condition), 0)

    return [
        func.coalesce(func.sum(model.requests), 0).label("requests"),
        where(model.status == 403).label("status_403"),
        where(model.status == 404).label("status_404"),
        where(model.status.between(400, 499)).label("status_4xx"),
        where(model.action == CfAction.BLOCK).label("blocked"),
        where(model.action == CfAction.CHALLENGE).label("challenged"),
    ]


def _verified(value: str) -> str | None:
    return value or None


# --- 共通 -------------------------------------------------------------------------------------


async def linked_sites(db: AsyncSession, tenant_id: int) -> list[SiteRef]:
    """Cloudflare を紐づけたサイト（サイトの並び順）。"""
    rows = await db.execute(
        select(Site.id, Site.name)
        .join(Connection, and_(Connection.site_id == Site.id, Connection.source == "cloudflare"))
        .where(Site.tenant_id == tenant_id)
        .order_by(Site.sort_order, Site.id)
    )
    return [SiteRef(site_id=site_id, name=name) for site_id, name in rows]


async def _linked_site(db: AsyncSession, tenant_id: int, site_id: int) -> SiteRef | None:
    return next((s for s in await linked_sites(db, tenant_id) if s.site_id == site_id), None)


@dataclass
class _MatcherCache:
    """一覧を取り直すまで、同じ照合（と、照合が覚えた結果）を使う。"""

    fetched: datetime | None = None
    matcher: BotMatcher | None = None


_matcher_cache = _MatcherCache()


async def radar_matcher(db: AsyncSession) -> BotMatcher:
    fetched = await db.scalar(select(func.max(RadarBotRow.fetched_at)))
    if _matcher_cache.matcher is None or _matcher_cache.fetched != fetched:
        rows = await db.scalars(select(RadarBotRow))
        _matcher_cache.matcher = BotMatcher(RadarBot(r.name, r.operator, tuple(r.patterns)) for r in rows)
        _matcher_cache.fetched = fetched
    return _matcher_cache.matcher


async def fetched_at(db: AsyncSession, site_ids: list[int]) -> datetime | None:
    """いちばん新しく取り込んだ時刻（1時間ごとの数を取った時刻）。まだ取っていなければ None。"""
    at = await db.scalar(
        select(func.max(SyncRun.started_at)).where(
            SyncRun.site_id.in_(site_ids), SyncRun.source == "cloudflare", SyncRun.table_name == HOUR_TABLE, SyncRun.ok
        )
    )
    return at.astimezone(JST) if at else None


async def _agent_counts(db: AsyncSession, site_ids: list[int], w: Window) -> list[AgentCount]:
    """サイト×UA の期間の数（全部）。"""
    rows = (
        await db.execute(
            select(CfAgentStat.site_id, CfAgentStat.agent_id, *_sums(CfAgentStat))
            .where(CfAgentStat.site_id.in_(site_ids), *_in(CfAgentStat, w))
            .group_by(CfAgentStat.site_id, CfAgentStat.agent_id)
        )
    ).all()
    agents = await _agents(db, {r.agent_id for r in rows})
    return [
        AgentCount(
            site_id=r.site_id,
            key=str(r.agent_id),
            user_agent=agents[r.agent_id].user_agent,
            verified=_verified(agents[r.agent_id].verified),
            requests=r.requests,
            status_403=r.status_403,
            status_404=r.status_404,
            blocked=r.blocked,
            challenged=r.challenged,
        )
        for r in rows
    ]


async def _agents(db: AsyncSession, ids: Iterable[int]) -> dict[int, CfAgent]:
    ids = list(ids)
    return {a.id: a for a in await db.scalars(select(CfAgent).where(CfAgent.id.in_(ids)))} if ids else {}


# --- 全サイトの様子 ------------------------------------------------------------------------------


async def _site_series(db: AsyncSession, site_ids: list[int], w: Window) -> dict[int, list[AccessPoint]]:
    points = {site_id: build.empty_series(w) for site_id in site_ids}
    for r in await db.scalars(select(CfSiteStat).where(CfSiteStat.site_id.in_(site_ids), *_in(CfSiteStat, w))):
        point = points[r.site_id].get(w.bucket_of(r.at))
        if point is not None:
            build.add_totals(
                point,
                AccessTotals(
                    requests=r.requests,
                    verified_bots=r.verified_bots,
                    status_4xx=r.status_4xx,
                    status_5xx=r.status_5xx,
                    blocked=r.blocked,
                    challenged=r.challenged,
                ),
            )
    return {site_id: list(p.values()) for site_id, p in points.items()}


async def access_overview(
    db: AsyncSession, tenant_id: int, period: AccessPeriod, compare: AccessCompare, shift: int, now: datetime
) -> Access:
    w, before = windows(period, compare, shift, now)
    sites = await linked_sites(db, tenant_id)
    ids = [s.site_id for s in sites]
    return build.overview(
        w,
        before,
        sites,
        await _site_series(db, ids, w),
        await _site_series(db, ids, before) if before else None,
        await fetched_at(db, ids),
    )


# --- 1つのサイトの表 ----------------------------------------------------------------------------


async def access_site(
    db: AsyncSession, tenant_id: int, site_id: int, period: AccessPeriod, compare: AccessCompare, shift: int, now: datetime
) -> AccessSiteDetail | None:
    site = await _linked_site(db, tenant_id, site_id)
    if site is None:
        return None
    w, before = windows(period, compare, shift, now)
    compared = {a.key: a.requests for a in await _agent_counts(db, [site.site_id], before)} if before else None
    pages = await db.execute(
        select(CfPath.path, *_sums(CfPageStat))
        .join(CfPath, CfPath.id == CfPageStat.path_id)
        .where(CfPageStat.site_id == site.site_id, *_in(CfPageStat, w))
        .group_by(CfPath.path)
    )
    return build.site_detail(
        await _agent_counts(db, [site.site_id], w),
        compared,
        [PageRow(path=p.path, requests=p.requests, status_403=p.status_403, status_404=p.status_404) for p in pages],
    )


# --- 行を押したときの中身 -------------------------------------------------------------------------


async def _item_counts(
    db: AsyncSession, model: StatModel, where: list[ColumnElement[bool]], w: Window, before: Window | None
) -> tuple[ItemTotals, int | None, list[ItemPoint], StatusRows]:
    """UA・ページの行の、合計・比べる期間の回数・推移・返したステータス（UA は UA ごとの表、ページはページごとの表から）。"""
    total = (await db.execute(select(*_sums(model)).where(*where, *_in(model, w)))).one()
    compared = None
    if before is not None:
        compared = await db.scalar(select(func.coalesce(func.sum(model.requests), 0)).where(*where, *_in(model, before)))
    series = build.item_series(
        w, await db.execute(select(model.at, func.sum(model.requests)).where(*where, *_in(model, w)).group_by(model.at))
    )
    statuses = await db.execute(
        select(model.status, model.action, func.sum(model.requests))
        .where(*where, *_in(model, w))
        .group_by(model.status, model.action)
    )
    totals = ItemTotals(requests=total.requests, status_4xx=total.status_4xx, blocked=total.blocked, challenged=total.challenged)
    return totals, compared, series, [(status, ACTIONS.get(action), n) for status, action, n in statuses]


async def _agent_item(db: AsyncSession, site: SiteRef, value: str, w: Window, before: Window | None) -> AccessItem | None:
    agent_id = parse_id(value)
    agent = await db.get(CfAgent, agent_id) if agent_id is not None else None
    if agent is None:
        return None
    totals, compared, series, statuses = await _item_counts(
        db, CfAgentStat, [CfAgentStat.site_id == site.site_id, CfAgentStat.agent_id == agent.id], w, before
    )
    pages = await db.execute(
        select(CfPath.path, CfCrossStat.status, func.sum(CfCrossStat.requests))
        .join(CfPath, CfPath.id == CfCrossStat.path_id)
        .where(CfCrossStat.site_id == site.site_id, CfCrossStat.agent_id == agent.id, *_in(CfCrossStat, w))
        .group_by(CfPath.path, CfCrossStat.status)
    )
    return build.item(
        short_name(agent.user_agent),
        _verified(agent.verified),
        totals,
        compared,
        series,
        statuses,
        [],
        [ItemPage(path=path, status=status, requests=n) for path, status, n in pages],
    )


async def _page_item(db: AsyncSession, site: SiteRef, value: str, w: Window, before: Window | None) -> AccessItem | None:
    path_id = await db.scalar(select(CfPath.id).where(CfPath.path == value))
    if path_id is None:
        return None
    totals, compared, series, statuses = await _item_counts(
        db, CfPageStat, [CfPageStat.site_id == site.site_id, CfPageStat.path_id == path_id], w, before
    )
    rows = (
        await db.execute(
            select(CfCrossStat.agent_id, func.sum(CfCrossStat.requests))
            .where(CfCrossStat.site_id == site.site_id, CfCrossStat.path_id == path_id, *_in(CfCrossStat, w))
            .group_by(CfCrossStat.agent_id)
        )
    ).all()
    agents = await _agents(db, (agent_id for agent_id, _ in rows))
    return build.item(
        value,
        None,
        totals,
        compared,
        series,
        statuses,
        [
            build.item_agent(str(agent_id), agents[agent_id].user_agent, _verified(agents[agent_id].verified), n)
            for agent_id, n in rows
        ],
        [],
    )


async def access_item(
    db: AsyncSession,
    tenant_id: int,
    site_id: int,
    kind: ItemKind,
    value: str,
    period: AccessPeriod,
    compare: AccessCompare,
    shift: int,
    now: datetime,
) -> AccessItem | None:
    site = await _linked_site(db, tenant_id, site_id)
    if site is None:
        return None
    w, before = windows(period, compare, shift, now)
    if kind == "agent":
        return await _agent_item(db, site, value, w, before)
    return await _page_item(db, site, value, w, before)


# --- クローラー（UA を Radar のボットの一覧で運営会社にまとめたもの）-------------------------------------------


async def _crawler_groups(
    db: AsyncSession, site_ids: list[int], w: Window, before: Window | None
) -> tuple[dict[str, list[CrawlerMember]], dict[str, list[CrawlerMember]] | None]:
    matcher = await radar_matcher(db)
    groups = build.crawler_groups(await _agent_counts(db, site_ids, w), matcher)
    previous = build.crawler_groups(await _agent_counts(db, site_ids, before), matcher) if before else None
    return groups, previous


async def access_crawlers(
    db: AsyncSession, tenant_id: int, period: AccessPeriod, compare: AccessCompare, shift: int, now: datetime
) -> AccessCrawlers:
    w, before = windows(period, compare, shift, now)
    sites = await linked_sites(db, tenant_id)
    groups, previous = await _crawler_groups(db, [s.site_id for s in sites], w, before)
    return build.crawlers(sites, groups, previous)


async def _crawler_series(db: AsyncSession, sites: list[SiteRef], w: Window, members: list[CrawlerMember]) -> dict[int, list[ItemPoint]]:
    """サイト×このクローラーの推移。"""
    rows = (
        await db.execute(
            select(CfAgentStat.site_id, CfAgentStat.at, func.sum(CfAgentStat.requests))
            .where(
                CfAgentStat.site_id.in_([s.site_id for s in sites]),
                CfAgentStat.agent_id.in_({int(m.agent.key) for m in members}),
                *_in(CfAgentStat, w),
            )
            .group_by(CfAgentStat.site_id, CfAgentStat.at)
        )
    ).all()
    return {s.site_id: build.item_series(w, ((at, n) for site_id, at, n in rows if site_id == s.site_id)) for s in sites}


async def access_crawler(
    db: AsyncSession,
    tenant_id: int,
    key: str,
    site_ids: list[int],
    period: AccessPeriod,
    compare: AccessCompare,
    shift: int,
    now: datetime,
) -> CrawlerItem | None:
    """クローラーの行の中身。画面で選んだサイト（site_ids）だけで作る（表と同じサイトの数にするため）。
    紐づけていないサイト・ほかの顧客のサイトが入っていれば None（無いのと同じ）。"""
    w, before = windows(period, compare, shift, now)
    sites = selected_sites(await linked_sites(db, tenant_id), site_ids)
    if sites is None:
        return None
    ids = [s.site_id for s in sites]
    groups, previous = await _crawler_groups(db, ids, w, before)
    every = groups.get(key)
    if not every:
        return None
    then = previous.get(key, []) if previous is not None else None
    statuses = await db.execute(
        select(CfAgentStat.status, CfAgentStat.action, func.sum(CfAgentStat.requests))
        .where(CfAgentStat.site_id.in_(ids), CfAgentStat.agent_id.in_({int(m.agent.key) for m in every}), *_in(CfAgentStat, w))
        .group_by(CfAgentStat.status, CfAgentStat.action)
    )
    return build.crawler(
        key,
        w,
        sites,
        every,
        then,
        [(status, ACTIONS.get(action), n) for status, action, n in statuses],
        await _crawler_series(db, sites, w, every),
        await _crawler_series(db, sites, before, then) if before is not None and then is not None else None,
    )
