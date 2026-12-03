"""アクセスの画面のデモ用のダミーの数字（screen_design.md §9、technical_design.md §6.6）。

ここで作るのは数だけで、期間（glance/access/periods.py）と応答の組み立て（glance/access/build.py）は本物と共通。
数字はサイトと時刻（1時間ごと）から決まり、同じ時刻なら同じ数字になる（期間は今からさかのぼるので、時間がたつと動く）。
DB・Cloudflare・利用者のデータには触れない。IP は取らない（2026-11-29 利用者の決定）。

怪しいかどうかは人が判断する（2026-11-29 利用者の決定）ので、判断の材料になる場面を、今からさかのぼった時間に仕込む:
- デモサイト A: 9〜1時間前に、python-requests が無いページを探り回る（404 の急増）。Googlebot と名乗るのにボット判定の
  無い送り元。チャレンジの後にふつうに見たブラウザと、チャレンジで諦めた送り元（UA なし）
- デモサイト B: 20〜18時間前に、curl が無いページを探り回る
- どのサイトも、GPTBot は自分で作ったルールでブロックしている（本物のページに 403）
"""

import math
import random
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from functools import lru_cache

from glance.access import build
from glance.access.bots import demo_matcher, short_name
from glance.access.build import AgentCount, CrawlerMember
from glance.access.periods import HOUR, Window, windows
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
from glance.demo_data import DIURNAL
from glance.google.fake import DEMO_SITES
from glance.ids import selected_sites


@dataclass(frozen=True)
class DemoSite:
    site_id: int
    name: str
    per_hour: int  # 人とボットの、1時間あたりのリクエストの目安（昼の多い時間）


# サイトの名前は、ほかのデモと同じ「デモサイト A〜E」（glance/google/fake.py）。ID はサイト設定のデモと同じ並び
_PER_HOUR = [4200, 1600, 900, 280, 1100]
SITES = [DemoSite(i + 1, name, n) for i, ((_, name), n) in enumerate(zip(DEMO_SITES, _PER_HOUR, strict=True))]
SITE_BY_ID = {s.site_id: s for s in SITES}


def _refs(sites: list[DemoSite]) -> list[SiteRef]:
    return [SiteRef(site_id=s.site_id, name=s.name) for s in sites]


SITE_REFS = _refs(SITES)


@dataclass(frozen=True)
class Agent:
    key: str  # 行の印（本物は UA の番号）
    user_agent: str  # 表の名前は UA から作る（short_name）
    verified: str | None  # Cloudflare の verifiedBotCategory（英語のまま。画面が日本語にする）
    share: float  # ふだんのリクエストに占める割合（探り回るものは 0。actors で足す）
    not_found: float = 0.0  # 404 になる割合
    blocked: bool = False  # 自分で作ったルールで、全部ブロックしている（403）


_CHROME = "Mozilla/5.0 ({os}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 {tail}"
AGENTS = [
    # 人（ブラウザ）
    Agent("chrome-win", _CHROME.format(os="Windows NT 10.0; Win64; x64", tail="Safari/537.36"),
          None, 0.24, 0.006),
    Agent("safari-ios",
          "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 "
          "Mobile/15E148 Safari/604.1", None, 0.16, 0.006),
    Agent("chrome-android", _CHROME.format(os="Linux; Android 10; K", tail="Mobile Safari/537.36"),
          None, 0.09, 0.006),
    Agent("chrome-mac", _CHROME.format(os="Macintosh; Intel Mac OS X 10_15_7", tail="Safari/537.36"),
          None, 0.06, 0.006),
    Agent("edge-win",
          _CHROME.format(os="Windows NT 10.0; Win64; x64", tail="Safari/537.36 Edg/145.0.0.0"), None, 0.05, 0.006),
    # Cloudflare が確かめたボット
    Agent("googlebot", "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
          "Search Engine Crawler", 0.14, 0.004),
    Agent("bingbot",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm) "
          "Chrome/116.0.1938.76 Safari/537.36", "Search Engine Crawler", 0.06, 0.004),
    Agent("gptbot",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; GPTBot/1.3; +https://openai.com/gptbot",
          "AI Crawler", 0.04, blocked=True),
    Agent("googlebot-image", "Googlebot-Image/1.0", "Search Engine Crawler", 0.01, 0.004),
    Agent("googleother", "Mozilla/5.0 (compatible; GoogleOther)", "Search Engine Crawler", 0.006, 0.004),
    Agent("oai-searchbot",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; OAI-SearchBot/1.3; +https://openai.com/searchbot",
          "AI Search", 0.008, 0.002),
    Agent("chatgpt-user",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; ChatGPT-User/1.0; +https://openai.com/bot",
          "AI Assistant", 0.004),
    Agent("claude-searchbot",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Claude-SearchBot/1.0; +Claude-SearchBot@anthropic.com)",
          "AI Search", 0.005, 0.002),
    Agent("claudebot",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",
          "AI Crawler", 0.03, 0.003),
    Agent("perplexitybot",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)",
          "AI Search", 0.015, 0.002),
    Agent("semrushbot", "Mozilla/5.0 (compatible; SemrushBot/7~bl; +http://www.semrush.com/bot.html)",
          "Search Engine Optimization", 0.02, 0.01),
    Agent("ahrefsbot", "Mozilla/5.0 (compatible; AhrefsBot/7.0; +http://ahrefs.com/robot/)",
          "Search Engine Optimization", 0.015, 0.01),
    Agent("facebook", "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
          "Page Preview", 0.008),
    Agent("slack", "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)", "Page Preview", 0.004),
    # 確認の無いもの（探り回るもの・名乗りだけのもの）。ふだんは来ず、actors で足す
    Agent("googlebot-unverified", "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)", None, 0),
    Agent("python-requests", "python-requests/2.32.3", None, 0),
    Agent("curl", "curl/8.5.0", None, 0),
    Agent("no-ua", "", None, 0),
]
AGENT_BY_KEY = {a.key: a for a in AGENTS}
VERIFIED_SHARE = sum(a.share for a in AGENTS if a.verified)
BLOCKED_SHARE = sum(a.share for a in AGENTS if a.blocked)
NOT_FOUND_SHARE = sum(a.share * a.not_found for a in AGENTS)

# 本物のページ（画像などのファイルも Cloudflare には1回と数えられる）と、無いページを探るアクセスの行き先
PAGES = [
    ("/", 0.12), ("/assets/app.js", 0.1), ("/assets/app.css", 0.1), ("/glossary/wms", 0.07),
    ("/news/2024-problem-trend", 0.06), ("/glossary/amr", 0.05), ("/tools/automated-warehouse", 0.05),
    ("/favicon.ico", 0.04), ("/case/joint-delivery", 0.04), ("/glossary/3pl", 0.04), ("/news/logistics-dx-trend", 0.03),
    ("/tools/wms", 0.03), ("/glossary/picking", 0.03),
]
PAGE_SHARE = sum(s for _, s in PAGES)
PROBES = [("/wp-login.php", 0.3), ("/.env", 0.2), ("/xmlrpc.php", 0.15), ("/wp-admin/", 0.15), ("/.git/config", 0.1), ("/admin.php", 0.1)]


@dataclass(frozen=True)
class Actor:
    """仕込んだ場面の送り元。hours は来た時間（今の時の何時間前から、何時間前の手前まで）。name は数字を決める種にだけ使う。"""

    site_id: int
    name: str
    agent: str
    hours: tuple[int, int]
    per_hour: int
    paths: tuple[tuple[str, int], ...]  # 行き先と返したステータス。リクエストは均等に分ける
    challenged: int = 0  # 初めの何回にチャレンジを出したか（403）。全部なら、チャレンジで諦めた


_PROBE_PATHS = tuple((p, 404) for p, _ in PROBES)
ACTORS = [
    Actor(1, "scanner-a", "python-requests", (9, 1), 2400, _PROBE_PATHS),
    Actor(1, "fake-googlebot", "googlebot-unverified", (30, 0), 95,
          (("/glossary/wms", 200), ("/news/2024-problem-trend", 200), ("/wp-login.php", 404), ("/.env", 404))),
    Actor(1, "passed-challenge", "chrome-win", (6, 5), 300,
          (("/", 200), ("/glossary/wms", 200), ("/tools/automated-warehouse", 200), ("/case/joint-delivery", 200)), challenged=20),
    Actor(1, "gave-up-challenge", "no-ua", (14, 13), 120, (("/", 403),), challenged=120),
    Actor(2, "scanner-b", "curl", (20, 18), 210, _PROBE_PATHS),
]



# --- 1時間ごとの数字 ----------------------------------------------------------------------------


def _hours(w: Window) -> list[datetime]:
    """期間の1時間ごとの始まり（終わりの時刻より前に始まるもの。今で終わる期間は、最後が今の時で、途中まで）。"""
    return [w.start + i * HOUR for i in range(math.ceil((w.end - w.start) / HOUR))]


@lru_cache(maxsize=20_000)
def _base(site: DemoSite, hour: datetime) -> int:
    """仕込んだ場面を除いた、ふだんのリクエスト（人と、確かめたボット）。"""
    rng = random.Random(f"{site.site_id}:{hour.isoformat()}")
    week = 0.8 if hour.weekday() >= 5 else 1.0
    return round(site.per_hour * DIURNAL[hour.hour] * week * rng.uniform(0.9, 1.1))


def _server_errors(site: DemoSite, hour: datetime) -> int:
    rng = random.Random(f"5xx:{site.site_id}:{hour.isoformat()}")
    return rng.choice([0] * 40 + [1, 1, 2, 3])


@dataclass
class ActorHour:
    requests: int = 0
    challenged: int = 0
    by_path: dict[tuple[str, int], int] = field(default_factory=dict)


def _actor_hours(actor: Actor, now: datetime) -> dict[datetime, ActorHour]:
    """来た時間の1時間ごとの数字。チャレンジは、初めの時間にまとめて出す（全部なら、来た時間に均等に）。"""
    now_hour = now.replace(minute=0, second=0, microsecond=0)
    begin, end = actor.hours
    result: dict[datetime, ActorHour] = {}
    left = actor.challenged
    for k in range(begin, end, -1):
        hour = now_hour - k * HOUR
        rng = random.Random(f"{actor.name}:{hour.isoformat()}")
        requests = round(actor.per_hour * rng.uniform(0.9, 1.1))
        all_challenged = actor.challenged >= actor.per_hour
        challenged = requests if all_challenged else min(left, requests)
        left -= challenged
        rest = requests - challenged
        by_path: dict[tuple[str, int], int] = {}
        for i, path in enumerate(actor.paths):
            by_path[path] = rest // len(actor.paths) + (1 if i < rest % len(actor.paths) else 0)
        result[hour] = ActorHour(requests, challenged, by_path)
    return result


def _site_actors(site_id: int) -> list[Actor]:
    return [a for a in ACTORS if a.site_id == site_id]


def _hour_totals(site: DemoSite, hour: datetime, actor_hours: list[dict[datetime, ActorHour]]) -> AccessTotals:
    base = _base(site, hour)
    blocked = round(base * BLOCKED_SHARE)
    totals = AccessTotals(
        requests=base,
        verified_bots=round(base * VERIFIED_SHARE),
        status_4xx=round(base * NOT_FOUND_SHARE) + blocked,
        status_5xx=_server_errors(site, hour),
        blocked=blocked,
    )
    for hours in actor_hours:
        a = hours.get(hour)
        if a is None:
            continue
        totals.requests += a.requests
        totals.challenged += a.challenged
        totals.status_4xx += a.challenged + sum(n for (_, status), n in a.by_path.items() if status >= 400)
    return totals


# --- 全サイトの様子 ------------------------------------------------------------------------------


def _series(site: DemoSite, w: Window, now: datetime) -> list[AccessPoint]:
    actor_hours = [_actor_hours(a, now) for a in _site_actors(site.site_id)]
    points = build.empty_series(w)
    for hour in _hours(w):
        build.add_totals(points[w.bucket_of(hour)], _hour_totals(site, hour, actor_hours))
    return list(points.values())


def demo_access(period: AccessPeriod, compare: AccessCompare, shift: int, now: datetime) -> Access:
    w, before = windows(period, compare, shift, now)
    return build.overview(
        w,
        before,
        SITE_REFS,
        {s.site_id: _series(s, w, now) for s in SITES},
        {s.site_id: _series(s, before, now) for s in SITES} if before else None,
        now,
    )


# --- 1つのサイトの表 ----------------------------------------------------------------------------


def _share_per_hour(site: DemoSite, hours: list[datetime], share: float) -> dict[datetime, int]:
    """ふだんのリクエストのうち、ある割合の分（UA ごと）。表と行の中身で数がそろうよう、1時間ごとに丸める。"""
    return {h: round(_base(site, h) * share) for h in hours}


def _actor_sum(actor: Actor, hours: set[datetime], now: datetime) -> ActorHour:
    total = ActorHour()
    for hour, a in _actor_hours(actor, now).items():
        if hour in hours:
            total.requests += a.requests
            total.challenged += a.challenged
            for key, n in a.by_path.items():
                total.by_path[key] = total.by_path.get(key, 0) + n
    return total


def _agent_counts(site: DemoSite, w: Window, now: datetime) -> list[AgentCount]:
    """サイト×UA の期間の数（来たものだけ）。"""
    hours = _hours(w)
    counts: dict[str, AgentCount] = {}
    for agent in AGENTS:
        requests = sum(_share_per_hour(site, hours, agent.share).values())
        counts[agent.key] = AgentCount(
            site_id=site.site_id,
            key=agent.key,
            user_agent=agent.user_agent,
            verified=agent.verified,
            requests=requests,
            status_403=requests if agent.blocked else 0,
            status_404=round(requests * agent.not_found),
            blocked=requests if agent.blocked else 0,
        )
    hour_set = set(hours)
    for actor in _site_actors(site.site_id):
        a, c = _actor_sum(actor, hour_set, now), counts[actor.agent]
        c.requests += a.requests
        c.challenged += a.challenged
        c.status_403 += a.challenged + sum(n for (_, status), n in a.by_path.items() if status == 403)
        c.status_404 += sum(n for (_, status), n in a.by_path.items() if status == 404)
    return [c for c in counts.values() if c.requests > 0]


@dataclass
class PageInfo:
    """ページごとの数。表と、押したときの中身の両方で使う（1時間ごとに丸めて足すので、どちらも同じ数になる）。"""

    per_hour: dict[datetime, int] = field(default_factory=lambda: defaultdict(int))
    statuses: dict[tuple[int, SecurityAction | None], int] = field(default_factory=lambda: defaultdict(int))
    agents: dict[str, int] = field(default_factory=lambda: defaultdict(int))  # UA の行の印 → 回数

    @property
    def requests(self) -> int:
        return sum(self.per_hour.values())

    def count(self, status: int, action: SecurityAction | None | bool = True) -> int:
        """そのステータスの回数。action が True なら対応を問わない。"""
        return sum(n for (s, a), n in self.statuses.items() if s == status and (action is True or a == action))

    def add(self, hour: datetime, status: int, action: SecurityAction | None, n: int, agent: str) -> None:
        self.per_hour[hour] += n
        self.statuses[(status, action)] += n
        self.agents[agent] += n


def _pages(site: DemoSite, w: Window, now: datetime) -> dict[str, PageInfo]:
    """ページごとの数。本物のページはふだんのリクエスト（GPTBot はブロック）、無いページは 404 を返した分と、仕込んだ場面。"""
    hours = _hours(w)
    agent_total = {a.key: sum(_share_per_hour(site, hours, a.share).values()) for a in AGENTS if a.share}
    pages: dict[str, PageInfo] = {}
    for path, share in PAGES:
        info = pages[path] = PageInfo()
        for hour in hours:
            base = _base(site, hour)
            n = round(base * share)
            blocked = min(n, round(base * BLOCKED_SHARE * share))
            info.per_hour[hour] += n
            info.statuses[(200, None)] += n - blocked
            info.statuses[(403, "block")] += blocked
        for key, total in agent_total.items():
            info.agents[key] += round(total * share)
    for path, share in PROBES:
        info = pages[path] = PageInfo()
        for hour in hours:
            n = round(_base(site, hour) * NOT_FOUND_SHARE * share)
            info.per_hour[hour] += n
            info.statuses[(404, None)] += n
        for a in AGENTS:
            if a.share and a.not_found:
                info.agents[a.key] += round(agent_total[a.key] * a.not_found * share)
    hour_set = set(hours)
    for actor in _site_actors(site.site_id):
        for hour, a in _actor_hours(actor, now).items():
            if hour not in hour_set:
                continue
            for (path, status), n in a.by_path.items():
                pages.setdefault(path, PageInfo()).add(hour, status, None, n, actor.agent)
            if a.challenged:
                pages.setdefault(actor.paths[0][0], PageInfo()).add(hour, 403, "challenge", a.challenged, actor.agent)
    return pages


def demo_access_site(
    site_id: int, period: AccessPeriod, compare: AccessCompare, shift: int, now: datetime
) -> AccessSiteDetail | None:
    site = SITE_BY_ID.get(site_id)
    if site is None:
        return None
    w, before = windows(period, compare, shift, now)
    pages = [
        PageRow(path=path, requests=info.requests, status_403=info.count(403), status_404=info.count(404))
        for path, info in _pages(site, w, now).items()
    ]
    compared = {a.key: a.requests for a in _agent_counts(site, before, now)} if before else None
    return build.site_detail(_agent_counts(site, w, now), compared, pages)


# --- 行を押したときの中身 -------------------------------------------------------------------------


def _status_rows(a: AgentCount) -> list[tuple[int, SecurityAction | None, int]]:
    """返したステータスの内訳。ブロック・チャレンジ・404 と、ほかの 403、残りはふつうに返した（200）。"""
    rows: list[tuple[int, SecurityAction | None, int]] = [
        (403, "block", a.blocked),
        (403, "challenge", a.challenged),
        (404, None, a.status_404),
        (403, None, a.status_403 - a.blocked - a.challenged),
    ]
    return [*rows, (200, None, a.requests - sum(n for _, _, n in rows))]


def _agent_item(site: DemoSite, agent: Agent, w: Window, before: Window | None, now: datetime) -> AccessItem | None:
    count = next((c for c in _agent_counts(site, w, now) if c.key == agent.key), None)
    if count is None:
        return None
    hours = _hours(w)
    hour_set = set(hours)
    per_hour = _share_per_hour(site, hours, agent.share)
    # ふだんの分は本物のページに割り振る（ブロックしている UA は 403）。仕込んだ場面は、行き先とチャレンジのページ
    status = 403 if agent.blocked else 200
    usual = sum(per_hour.values())
    pages: dict[tuple[str, int], int] = {(path, status): round(usual * share / PAGE_SHARE) for path, share in PAGES}
    for actor in _site_actors(site.site_id):
        if actor.agent != agent.key:
            continue
        for hour, a in _actor_hours(actor, now).items():
            if hour not in hour_set:
                continue
            per_hour[hour] = per_hour.get(hour, 0) + a.requests
            for key, n in a.by_path.items():
                pages[key] = pages.get(key, 0) + n
            if a.challenged:
                key = (actor.paths[0][0], 403)
                pages[key] = pages.get(key, 0) + a.challenged
    compared = next((c.requests for c in _agent_counts(site, before, now) if c.key == agent.key), 0) if before else None
    return build.item(
        short_name(agent.user_agent),
        agent.verified,
        ItemTotals(
            requests=count.requests,
            status_4xx=count.status_403 + count.status_404,
            blocked=count.blocked,
            challenged=count.challenged,
        ),
        compared,
        build.item_series(w, per_hour.items()),
        _status_rows(count),
        [],
        [ItemPage(path=path, status=s, requests=n) for (path, s), n in pages.items()],
    )


def _page_item(site: DemoSite, path: str, w: Window, before: Window | None, now: datetime) -> AccessItem | None:
    info = _pages(site, w, now).get(path)
    if info is None:
        return None
    before_info = _pages(site, before, now).get(path) if before else None
    return build.item(
        path,
        None,
        ItemTotals(
            requests=info.requests,
            status_4xx=info.count(403) + info.count(404),
            blocked=info.count(403, "block"),
            challenged=info.count(403, "challenge"),
        ),
        (before_info.requests if before_info else 0) if before else None,
        build.item_series(w, info.per_hour.items()),
        [(s, a, n) for (s, a), n in info.statuses.items()],
        [
            build.item_agent(key, AGENT_BY_KEY[key].user_agent, AGENT_BY_KEY[key].verified, n)
            for key, n in info.agents.items()
        ],
        [],
    )


def demo_access_item(
    site_id: int, kind: ItemKind, value: str, period: AccessPeriod, compare: AccessCompare, shift: int, now: datetime
) -> AccessItem | None:
    site = SITE_BY_ID.get(site_id)
    if site is None:
        return None
    w, before = windows(period, compare, shift, now)
    if kind == "agent":
        agent = AGENT_BY_KEY.get(value)
        return _agent_item(site, agent, w, before, now) if agent else None
    return _page_item(site, value, w, before, now)


# --- クローラー（UA を Radar のボットの一覧で運営会社にまとめたもの）-------------------------------------------


def _crawler_groups(sites: list[DemoSite], w: Window, now: datetime) -> dict[str, list[CrawlerMember]]:
    return build.crawler_groups((a for s in sites for a in _agent_counts(s, w, now)), demo_matcher())


def demo_access_crawlers(period: AccessPeriod, compare: AccessCompare, shift: int, now: datetime) -> AccessCrawlers:
    w, before = windows(period, compare, shift, now)
    return build.crawlers(SITE_REFS, _crawler_groups(SITES, w, now), _crawler_groups(SITES, before, now) if before else None)


def _crawler_series(sites: list[DemoSite], w: Window, members: list[CrawlerMember], now: datetime) -> dict[int, list[ItemPoint]]:
    """サイト×クローラーの推移（UA の行と同じく、1時間ごとに丸めて足す）。"""
    keys = {m.agent.key for m in members}
    hours = _hours(w)
    hour_set = set(hours)
    series = {}
    for site in sites:
        per_hour: dict[datetime, int] = defaultdict(int)
        for agent in AGENTS:
            if agent.key in keys and agent.share:
                for hour, n in _share_per_hour(site, hours, agent.share).items():
                    per_hour[hour] += n
        for actor in _site_actors(site.site_id):
            if actor.agent in keys:
                for hour, a in _actor_hours(actor, now).items():
                    if hour in hour_set:
                        per_hour[hour] += a.requests
        series[site.site_id] = build.item_series(w, per_hour.items())
    return series


def demo_access_crawler(
    key: str, site_ids: list[int], period: AccessPeriod, compare: AccessCompare, shift: int, now: datetime
) -> CrawlerItem | None:
    """クローラーの行の中身。画面で選んだサイト（site_ids）だけで作る（本物と同じ。glance/access/service.py）。"""
    w, before = windows(period, compare, shift, now)
    sites = selected_sites(SITES, site_ids)
    if sites is None:
        return None
    every = _crawler_groups(sites, w, now).get(key)
    if not every:
        return None
    then = _crawler_groups(sites, before, now).get(key, []) if before else None
    return build.crawler(
        key,
        w,
        _refs(sites),
        every,
        then,
        [row for m in every for row in _status_rows(m.agent)],
        _crawler_series(sites, w, every, now),
        _crawler_series(sites, before, then, now) if before is not None and then is not None else None,
    )
