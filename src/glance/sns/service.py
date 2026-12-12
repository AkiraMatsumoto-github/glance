"""SNS の画面の本物（GET /api/sns・GET /api/sns/posts/item。sns_design.md §3・§5）。

取り込んだ投稿（buffer_posts。glance/sync/buffer.py）と、記事への流入（GA4 の UTM の表 ga4_utm_device）から作る。
組み立て（期間で切る・合計・日ごと・並べ方・件数）は、デモと共通の glance/sns/build.py。
出すサイトは、Buffer を紐づけたサイトだけ（ログイン中の利用者の顧客のもの）。
"""

from collections import defaultdict
from datetime import date, timedelta

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from glance.db.models import BufferPost, Connection, Ga4DailyUtmDevice, Site, SyncRun
from glance.jst import JST, day_start
from glance.periods import CompareName, PeriodName, Range
from glance.sns.build import (
    UTM_MEDIUM,
    PostRow,
    SiteInfo,
    build_post_item,
    build_sns,
    default_data_until,
    inflow_range,
    resolve_periods,
)
from glance.sns.schemas import InflowDay, Network, NetworkFilter, Sns, SnsPostItem
from glance.sync.buffer import TABLE

# 投稿の記事への流入を GA4 の UTM の表で探すキー（サイト・utm_source・ランディングページ）と、流入の数（キー → 日 → セッション）
InflowKey = tuple[int, str, str]
Inflow = dict[InflowKey, dict[date, int]]
# 流入を探すキーと、数える日
InflowWindow = tuple[InflowKey, Range]
NETWORKS: dict[str, Network] = {"x": "x", "threads": "threads"}  # 取り込んだ投稿の SNS（glance/sync/buffer.py が書く値）


def _jst_date(post: BufferPost) -> date:
    return post.sent_at.astimezone(JST).date()


async def _sites(db: AsyncSession, tenant_id: int) -> tuple[list[SiteInfo], set[int]]:
    """Buffer を紐づけたサイト（設定の並び順）と、そのうち GA4 も紐づけたサイト（記事への流入を数えられる）。"""
    linked = (
        await db.execute(
            select(Site.id, Site.name)
            .join(Connection, Connection.site_id == Site.id)
            .where(Site.tenant_id == tenant_id, Connection.source == "buffer")
            .order_by(Site.sort_order, Site.id)
        )
    ).all()
    ids = [site_id for site_id, _ in linked]
    ga4 = set(await db.scalars(select(Connection.site_id).where(Connection.site_id.in_(ids), Connection.source == "ga4")))
    return [SiteInfo(site_id, name) for site_id, name in linked], ga4


async def _data_until(db: AsyncSession, site_ids: list[int]) -> date | None:
    """数字がある最終日。最後に成功した取り込みの日の前日（Buffer は数字を1日1回読むので、取り込んだ日の前日までを出す）。
    取り込みが止まっていれば、止まった日で終わる（止まった後の日を、投稿0として出さない）。まだ1度も取り込めていなければ None
    （画面は「まだ取り込んでいない」と出す）。"""
    fetched = await db.scalar(
        select(func.max(SyncRun.end_date)).where(SyncRun.site_id.in_(site_ids), SyncRun.table_name == TABLE, SyncRun.ok)
    )
    return default_data_until(fetched) if fetched else None


def _inflow_key(post: BufferPost, ga4_sites: set[int]) -> InflowKey | None:
    """投稿の記事への流入を探すキー。UTM が無い・GA4 を紐づけていなければ None。
    GA4 のランディングページ（landingPage）は末尾の / を付けずに返す（記事の URL が /2026/12/09/post-1/ でも
    /2026/12/09/post-1。2026-12-12 に本物の GA4 で確かめた）ので、投稿のパスの末尾の / を外して合わせる。"""
    if post.site_id not in ga4_sites or not post.utm_source or not post.path:
        return None
    return post.site_id, post.utm_source, post.path.rstrip("/") or "/"


async def _inflow(db: AsyncSession, windows: list[InflowWindow], until: date) -> Inflow:
    """投稿の記事への GA4 の流入（UTM の付いた投稿の分だけ）。"""
    if not windows:
        return {}
    keys = [key for key, _ in windows]
    rows = await db.execute(
        select(
            Ga4DailyUtmDevice.site_id,
            Ga4DailyUtmDevice.source,
            Ga4DailyUtmDevice.landing_page,
            Ga4DailyUtmDevice.date,
            func.sum(Ga4DailyUtmDevice.sessions),
        )
        .where(
            Ga4DailyUtmDevice.site_id.in_({site_id for site_id, _, _ in keys}),
            Ga4DailyUtmDevice.medium == UTM_MEDIUM,
            Ga4DailyUtmDevice.source.in_({source for _, source, _ in keys}),
            Ga4DailyUtmDevice.landing_page.in_({page for _, _, page in keys}),
            Ga4DailyUtmDevice.date.between(min(days.start for _, days in windows), until),
        )
        .group_by(Ga4DailyUtmDevice.site_id, Ga4DailyUtmDevice.source, Ga4DailyUtmDevice.landing_page, Ga4DailyUtmDevice.date)
    )
    inflow: Inflow = defaultdict(dict)
    for site_id, source, page, day, sessions in rows:
        inflow[(site_id, source, page)][day] = int(sessions)
    return inflow


def _windows(posts: list[BufferPost], ga4_sites: set[int], until: date) -> dict[str, InflowWindow | None]:
    """投稿ごとの、記事への流入を探すキーと数える日。UTM が無い・GA4 を紐づけていなければ None。
    同じ記事を同じ SNS に2回以上送ったときは、次に送った日の前日で切る（その日の流入は、その日までに送った、いちばん新しい
    投稿だけに数える。両方に数えると、合計が GA4 より多くなる。2026-12-09 のレビューの対応）。"""
    windows: dict[str, InflowWindow | None] = {p.post_id: None for p in posts}
    groups: defaultdict[InflowKey, list[BufferPost]] = defaultdict(list)
    for p in posts:
        if key := _inflow_key(p, ga4_sites):
            groups[key].append(p)
    for key, group in groups.items():
        group.sort(key=lambda p: p.sent_at)
        for post, later in zip(group, [*group[1:], None], strict=True):
            window = inflow_range(_jst_date(post), until)
            end = window.end if later is None else min(window.end, _jst_date(later) - timedelta(days=1))
            windows[post.post_id] = (key, Range(window.start, end))
    return windows


def _inflow_days(window: InflowWindow | None, inflow: Inflow) -> list[InflowDay] | None:
    if window is None:
        return None
    key, days = window
    sessions = inflow.get(key, {})
    return [InflowDay(date=d, sessions=sessions.get(d, 0)) for d in days.dates()]


def _row(post: BufferPost, inflow_days: list[InflowDay] | None) -> PostRow:
    return PostRow(
        site_id=post.site_id,
        id=post.post_id,
        network=NETWORKS[post.network],
        sent_at=post.sent_at,
        text=post.text,
        path=post.path,
        url=post.external_link,
        views=post.views,
        reactions=post.reactions,
        comments=post.comments,
        reposts=post.reposts,
        clicks=post.clicks,
        quotes=post.quotes,
        inflow=sum(d.sessions for d in inflow_days) if inflow_days is not None else None,
    )


async def _rows(db: AsyncSession, posts: list[BufferPost], ga4_sites: set[int], until: date) -> dict[str, tuple[PostRow, list[InflowDay] | None]]:
    """投稿ごとの行と、記事への流入の日ごと（投稿の ID ごと）。"""
    windows = _windows(posts, ga4_sites, until)
    inflow = await _inflow(db, [w for w in windows.values() if w], until)
    result = {}
    for post in posts:
        days = _inflow_days(windows[post.post_id], inflow)
        result[post.post_id] = (_row(post, days), days)
    return result


async def sns_report(
    db: AsyncSession,
    tenant_id: int,
    network: NetworkFilter,
    period: PeriodName,
    compare: CompareName,
    shift: int,
    today: date,
    start: date | None = None,
    end: date | None = None,
) -> Sns:
    sites, ga4_sites = await _sites(db, tenant_id)
    ids = [s.site_id for s in sites]
    until = await _data_until(db, ids)
    last = until or default_data_until(today)
    current, previous = resolve_periods(period, compare, shift, last, start, end)
    first = min(current.start, previous.start) if previous else current.start
    # 期間の後に同じ記事を送った投稿も読む（流入を数える日を、次に送った日で切るため）
    posts = list(
        await db.scalars(
            select(BufferPost).where(
                BufferPost.site_id.in_(ids),
                BufferPost.sent_at >= day_start(first),
                BufferPost.sent_at < day_start(max(last, current.end) + timedelta(days=1)),
            )
        )
    )
    rows = [row for row, _ in (await _rows(db, posts, ga4_sites, last)).values()]
    return build_sns(network, sites, rows, current, previous, until)


async def sns_post(db: AsyncSession, tenant_id: int, post_id: str, today: date) -> SnsPostItem | None:
    """投稿の中身。ほかの顧客の投稿・Buffer の紐づけを外したサイトの投稿は、無いのと同じに扱う。
    投稿の ID は、顧客の中で重ならない（同じ Buffer の組織は、1つのサイトにしか紐づけられない。glance/sites/links.py）。"""
    sites, ga4_sites = await _sites(db, tenant_id)
    by_id = {s.site_id: s for s in sites}
    post = await db.scalar(select(BufferPost).where(BufferPost.post_id == post_id, BufferPost.site_id.in_(list(by_id))))
    if post is None:
        return None
    until = await _data_until(db, [post.site_id]) or default_data_until(today)
    # 同じ記事（同じパス）の投稿。もう片方の SNS の投稿を探し、流入を数える日を、次に送った日で切る
    same = [post]
    if post.path is not None:
        same = list(await db.scalars(select(BufferPost).where(BufferPost.site_id == post.site_id, BufferPost.path == post.path)))
    rows = await _rows(db, same, ga4_sites, until)
    row, days = rows[post.post_id]
    return build_post_item(by_id[post.site_id], row, days, [r for r, _ in rows.values()])
