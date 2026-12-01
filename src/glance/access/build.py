"""アクセスの画面の応答の組み立て（本物 service.py とデモ demo.py で共通。technical_design.md §6.6）。

本物とデモで違うのは、数をどこから取るか（DB に貯めた数か、ダミーか）だけ。区切りへの割り振り・合計・並べ方・件数の切り方・
クローラー（運営会社）へのまとめ方は、ここで決める（glance/CLAUDE.md「コードの書き方」。2026-11-29 レビューの対応。
初めは本物とデモで別々に書いていて、並べ方や件数の切り方が食い違っていた）。
"""

from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import datetime

from glance.access.bots import OTHER_KEY, OTHER_TITLE, BotMatcher, crawler_key, short_name
from glance.access.periods import Window
from glance.access.schemas import (
    ITEM_TOP,
    Access,
    AccessCrawlers,
    AccessItem,
    AccessPoint,
    AccessSite,
    AccessSiteDetail,
    AccessTotals,
    AgentRow,
    CrawlerAgent,
    CrawlerCounts,
    CrawlerItem,
    CrawlerRow,
    CrawlerSite,
    CrawlerSiteSeries,
    ItemAgent,
    ItemPage,
    ItemPoint,
    ItemTotals,
    PageRow,
    SecurityAction,
    SiteRef,
    StatusCount,
)
from glance.report import TOP


@dataclass
class AgentCount:
    """1つのサイト×UA（ボット判定ごと）の、期間の数。key は行の印（本物は UA の番号、デモは UA の呼び名）。"""

    site_id: int
    key: str
    user_agent: str
    verified: str | None
    requests: int = 0
    status_403: int = 0
    status_404: int = 0
    blocked: int = 0
    challenged: int = 0


# --- 全サイトの様子 ------------------------------------------------------------------------------


def add_totals(into: AccessTotals, more: AccessTotals) -> None:
    into.requests += more.requests
    into.verified_bots += more.verified_bots
    into.status_4xx += more.status_4xx
    into.status_5xx += more.status_5xx
    into.blocked += more.blocked
    into.challenged += more.challenged


def sum_totals(points: Iterable[AccessTotals]) -> AccessTotals:
    total = AccessTotals()
    for p in points:
        add_totals(total, p)
    return total


def empty_series(w: Window) -> dict[datetime, AccessPoint]:
    """期間の全部の区切り（数は 0）。区切りの始まりから引く。"""
    return {b: AccessPoint(time=b) for b in w.buckets}


def overview(
    w: Window,
    before: Window | None,
    sites: list[SiteRef],
    series: Mapping[int, list[AccessPoint]],
    compare_series: Mapping[int, list[AccessPoint]] | None,
    fetched_at: datetime | None,
) -> Access:
    return Access(
        period=w.span(),
        compare=before.span() if before else None,
        bucket=w.bucket,
        fetched_at=fetched_at,
        sites=[
            AccessSite(
                site_id=s.site_id,
                name=s.name,
                totals=sum_totals(series[s.site_id]),
                compare_totals=sum_totals(compare_series[s.site_id]) if compare_series is not None else None,
                series=series[s.site_id],
                compare_series=compare_series[s.site_id] if compare_series is not None else None,
            )
            for s in sites
        ],
    )


# --- 1つのサイトの表 ----------------------------------------------------------------------------


def site_detail(agents: Iterable[AgentCount], compare: Mapping[str, int] | None, pages: Iterable[PageRow]) -> AccessSiteDetail:
    """UA とページの表。どちらも多い順に TOP 件まで。compare は比べる期間の UA ごとの回数（比べないときは None）。"""
    top = sorted(agents, key=lambda a: (-a.requests, a.key))[:TOP]
    return AccessSiteDetail(
        agents=[
            AgentRow(
                key=a.key,
                name=short_name(a.user_agent),
                user_agent=a.user_agent,
                verified=a.verified,
                requests=a.requests,
                compare_requests=compare.get(a.key, 0) if compare is not None else None,
                status_403=a.status_403,
                status_404=a.status_404,
                blocked=a.blocked,
                challenged=a.challenged,
            )
            for a in top
        ],
        pages=sorted((p for p in pages if p.requests > 0), key=lambda p: (-p.requests, p.path))[:TOP],
    )


# --- 行を押したときの中身 -------------------------------------------------------------------------


def item_series(w: Window, rows: Iterable[tuple[datetime, int]]) -> list[ItemPoint]:
    """（時刻, 回数）を区切りに割り振る。期間の外の時刻は数えない。"""
    points = dict.fromkeys(w.buckets, 0)
    for at, n in rows:
        bucket = w.bucket_of(at)
        if bucket in points:
            points[bucket] += n
    return [ItemPoint(time=t, requests=n) for t, n in points.items()]


def statuses(rows: Iterable[tuple[int, SecurityAction | None, int]]) -> list[StatusCount]:
    """返したステータスの内訳（ステータス・対応ごとに足し、多い順）。"""
    counts: dict[tuple[int, SecurityAction | None], int] = defaultdict(int)
    for status, action, n in rows:
        counts[(status, action)] += n
    return sorted(
        (StatusCount(status=s, action=a, count=n) for (s, a), n in counts.items() if n > 0), key=lambda r: (-r.count, r.status)
    )


def item_agent(key: str, user_agent: str, verified: str | None, requests: int) -> ItemAgent:
    return ItemAgent(key=key, name=short_name(user_agent), user_agent=user_agent, verified=verified, requests=requests)


def item(
    title: str,
    verified: str | None,
    totals: ItemTotals,
    compare_requests: int | None,
    series: list[ItemPoint],
    status_rows: Iterable[tuple[int, SecurityAction | None, int]],
    agents: Iterable[ItemAgent],
    pages: Iterable[ItemPage],
) -> AccessItem | None:
    """行の中身。期間に1回も来ていなければ None。来た UA・ページは多い順に ITEM_TOP 件まで。"""
    seen = [p.time for p in series if p.requests > 0]
    if totals.requests == 0 or not seen:
        return None
    return AccessItem(
        title=title,
        verified=verified,
        totals=totals,
        compare_requests=compare_requests,
        first_seen=seen[0],
        last_seen=seen[-1],
        series=series,
        statuses=statuses(status_rows),
        agents=sorted((a for a in agents if a.requests > 0), key=lambda a: (-a.requests, a.key))[:ITEM_TOP],
        pages=sorted((p for p in pages if p.requests > 0), key=lambda p: (-p.requests, p.path))[:ITEM_TOP],
    )


# --- クローラー（UA を Radar のボットの一覧で運営会社にまとめたもの）-------------------------------------------


@dataclass
class CrawlerMember:
    agent: AgentCount
    bot: str | None  # Radar の一覧で合ったボットの名前（一覧に無いボットは None）


def crawler_groups(agents: Iterable[AgentCount], matcher: BotMatcher) -> dict[str, list[CrawlerMember]]:
    """クローラーの行の印 → そのクローラーの、サイト×UA の数。人のブラウザと道具（判定も一覧も無いもの）は入れない。"""
    groups: dict[str, list[CrawlerMember]] = {}
    for a in agents:
        bot = matcher.match(a.user_agent)
        key = crawler_key(bot.operator if bot else None, a.verified)
        if key is not None:
            groups.setdefault(key, []).append(CrawlerMember(a, bot.name if bot else None))
    return groups


def crawler_title(key: str) -> str:
    return OTHER_TITLE if key == OTHER_KEY else key


def _counts(members: Iterable[CrawlerMember]) -> CrawlerCounts:
    counts = CrawlerCounts()
    for m in members:
        counts.requests += m.agent.requests
        counts.unverified_requests += m.agent.requests if m.agent.verified is None else 0
        counts.blocked += m.agent.blocked
        counts.challenged += m.agent.challenged
    return counts


def _bot_names(members: Iterable[CrawlerMember]) -> list[str]:
    """ボットの名前（多い順）。一覧に無いボットは UA の短い名前。"""
    totals: dict[str, int] = defaultdict(int)
    for m in members:
        totals[m.bot or short_name(m.agent.user_agent)] += m.agent.requests
    return [name for name, _ in sorted(totals.items(), key=lambda x: (-x[1], x[0]))]


def crawlers(
    sites: list[SiteRef], groups: Mapping[str, list[CrawlerMember]], previous: Mapping[str, list[CrawlerMember]] | None
) -> AccessCrawlers:
    """クローラーの表。全サイトのリクエストの多い順で、一覧に無いボットは最後。previous は比べる期間のまとめ（比べないときは None）。
    数はサイトごとに返し、合計と「前と比べて」は画面が選んだサイトから出す（2026-11-30 利用者の依頼。初めは全サイトの合計を返していた）。"""

    def site_counts(members: Iterable[CrawlerMember], site_id: int) -> CrawlerCounts:
        return _counts(m for m in members if m.agent.site_id == site_id)

    rows = [
        CrawlerRow(
            key=key,
            title=crawler_title(key),
            bots=_bot_names(every),
            sites=[
                CrawlerSite(
                    site_id=s.site_id,
                    **site_counts(every, s.site_id).model_dump(),
                    compare=site_counts(previous.get(key, []), s.site_id) if previous is not None else None,
                )
                for s in sites
            ],
        )
        for key, every in groups.items()
    ]
    return AccessCrawlers(
        sites=sites, crawlers=sorted(rows, key=lambda r: (r.key == OTHER_KEY, -sum(s.requests for s in r.sites), r.key))
    )


def crawler(
    key: str,
    w: Window,
    sites: list[SiteRef],
    every: list[CrawlerMember],
    then: list[CrawlerMember] | None,
    status_rows: Iterable[tuple[int, SecurityAction | None, int]],
    series: Mapping[int, list[ItemPoint]],
    compare_series: Mapping[int, list[ItemPoint]] | None,
) -> CrawlerItem:
    """クローラーの行の中身。then は比べる期間の、このクローラーのサイト×UA（比べないときは None）。"""
    agents: dict[str, CrawlerAgent] = {}
    for m in every:
        a = agents.setdefault(
            m.agent.key,
            CrawlerAgent(name=short_name(m.agent.user_agent), user_agent=m.agent.user_agent, verified=m.agent.verified, requests=0),
        )
        a.requests += m.agent.requests
    return CrawlerItem(
        title=crawler_title(key),
        bots=_bot_names(every),
        totals=_counts(every),
        compare_requests=_counts(then).requests if then is not None else None,
        bucket=w.bucket,
        sites=[
            CrawlerSiteSeries(
                site_id=s.site_id,
                name=s.name,
                requests=sum(m.agent.requests for m in every if m.agent.site_id == s.site_id),
                series=series[s.site_id],
                compare_series=compare_series[s.site_id] if compare_series is not None else None,
            )
            for s in sites
        ],
        statuses=statuses(status_rows),
        agents=sorted(agents.values(), key=lambda a: (-a.requests, a.name))[:TOP],
    )
