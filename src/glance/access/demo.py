"""アクセスの画面のデモ用のダミーの数字（screen_design.md §9、technical_design.md §6.6）。

応答の形（glance/access/schemas.py）は、本物を作るときと同じ。数字はサイトと時刻（1時間ごと）から決まり、同じ時刻なら
同じ数字になる（期間は今からさかのぼるので、時間がたつと動く）。DB・Cloudflare・利用者のデータには触れない。
IP は、説明用に取っておかれたアドレス（192.0.2.0/24・198.51.100.0/24・203.0.113.0/24・2001:db8::/32）だけを使う。

怪しいかどうかは人が判断する（2026-11-29 利用者の決定）ので、判断の材料になる場面を、今からさかのぼった時間に仕込む:
- デモサイト A: 9〜1時間前に、python-requests が無いページを探り回る（404 の急増）。Googlebot と名乗るのに Cloudflare の
  確認が無い IP。チャレンジを通ってふつうに見た IP と、チャレンジで諦めた IP（UA なし）
- デモサイト B: 20〜18時間前に、curl が無いページを探り回る
- どのサイトも、GPTBot は自分で作ったルールでブロックしている（本物のページに 403）
"""

import random
from collections import defaultdict
from functools import lru_cache
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from glance.access.bots import OTHER_KEY, OTHER_TITLE, crawler_key, demo_matcher, with_bots
from glance.access.schemas import (
    TOP,
    Access,
    AccessCrawlers,
    AccessCompare,
    AccessItem,
    AccessPeriod,
    AccessPoint,
    AccessSite,
    AccessSiteDetail,
    AccessSpan,
    AccessTotals,
    AgentRow,
    Bucket,
    CrawlerAgent,
    CrawlerCounts,
    CrawlerItem,
    CrawlerRow,
    CrawlerSite,
    CrawlerSiteSeries,
    IpRow,
    ItemAgent,
    ItemIp,
    ItemPage,
    ItemPoint,
    PageRow,
    SiteRef,
    StatusCount,
    StatusRun,
)

JST = ZoneInfo("Asia/Tokyo")
HOUR = timedelta(hours=1)
# 期間の長さ。比べる期間は、この長さだけ前にずらす（30日は日ごとにそろう）
PERIOD_SHIFT = {"last_24_hours": timedelta(hours=24), "last_7_days": timedelta(days=7), "last_30_days": timedelta(days=30)}


@dataclass(frozen=True)
class DemoSite:
    site_id: int
    name: str
    per_hour: int  # 人とボットの、1時間あたりのリクエストの目安（昼の多い時間）


SITES = [
    DemoSite(1, "デモサイト A", 4200),
    DemoSite(2, "デモサイト B", 1600),
    DemoSite(3, "デモサイト C", 900),
    DemoSite(4, "デモサイト D", 280),
    DemoSite(5, "デモサイト E", 1100),
]
SITE_BY_ID = {s.site_id: s for s in SITES}

# 時刻（日本時間の時）ごとの多さ。昼に多く、明け方に少ない
DIURNAL = [0.35, 0.3, 0.27, 0.25, 0.25, 0.3, 0.42, 0.6, 0.78, 0.9, 0.96, 1.0,
           0.97, 1.0, 0.98, 0.95, 0.9, 0.86, 0.82, 0.8, 0.76, 0.68, 0.56, 0.44]


@dataclass(frozen=True)
class Agent:
    key: str
    name: str
    user_agent: str
    verified: str | None  # Cloudflare の verifiedBotCategory（英語のまま。画面が日本語にする）
    share: float  # ふだんのリクエストに占める割合（探り回るものは 0。actors で足す）
    not_found: float = 0.0  # 404 になる割合
    blocked: bool = False  # 自分で作ったルールで、全部ブロックしている（403）
    ips: tuple[tuple[str, str, float], ...] = ()  # 主な IP（IP・国・この名前のリクエストに占める割合）


_CHROME = "Mozilla/5.0 ({os}) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/145.0.0.0 {tail}"
AGENTS = [
    # 人（ブラウザ）。IP はばらばらなので、多いものを少しだけ出す
    Agent("chrome-win", "Chrome 145 / Windows", _CHROME.format(os="Windows NT 10.0; Win64; x64", tail="Safari/537.36"),
          None, 0.24, 0.006, ips=(("192.0.2.11", "JP", 0.002), ("192.0.2.12", "JP", 0.0017), ("2001:db8:ab::21", "JP", 0.0015))),
    Agent("safari-ios", "Safari 18 / iOS",
          "Mozilla/5.0 (iPhone; CPU iPhone OS 18_6 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.6 "
          "Mobile/15E148 Safari/604.1", None, 0.16, 0.006, ips=(("2001:db8:ab::35", "JP", 0.002), ("192.0.2.14", "JP", 0.0016))),
    Agent("chrome-android", "Chrome 145 / Android", _CHROME.format(os="Linux; Android 10; K", tail="Mobile Safari/537.36"),
          None, 0.09, 0.006, ips=(("192.0.2.17", "JP", 0.002),)),
    Agent("chrome-mac", "Chrome 145 / macOS", _CHROME.format(os="Macintosh; Intel Mac OS X 10_15_7", tail="Safari/537.36"),
          None, 0.06, 0.006, ips=(("192.0.2.19", "JP", 0.0025),)),
    Agent("edge-win", "Edge 145 / Windows",
          _CHROME.format(os="Windows NT 10.0; Win64; x64", tail="Safari/537.36 Edg/145.0.0.0"), None, 0.05, 0.006),
    # Cloudflare が確かめたボット
    Agent("googlebot", "Googlebot/2.1", "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)",
          "Search Engine Crawler", 0.14, 0.004, ips=(("2001:db8:4860:4801::2a", "US", 0.35), ("2001:db8:4860:4801::4c", "US", 0.25))),
    Agent("bingbot", "bingbot/2.0",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; bingbot/2.0; +http://www.bing.com/bingbot.htm) "
          "Chrome/116.0.1938.76 Safari/537.36", "Search Engine Crawler", 0.06, 0.004, ips=(("192.0.2.157", "US", 0.5),)),
    Agent("gptbot", "GPTBot/1.3",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; GPTBot/1.3; +https://openai.com/gptbot",
          "AI Crawler", 0.04, blocked=True, ips=(("198.51.100.33", "US", 0.6),)),
    Agent("googlebot-image", "Googlebot-Image/1.0", "Googlebot-Image/1.0", "Search Engine Crawler", 0.01, 0.004),
    Agent("googleother", "GoogleOther", "Mozilla/5.0 (compatible; GoogleOther)", "Search Engine Crawler", 0.006, 0.004),
    Agent("oai-searchbot", "OAI-SearchBot/1.3",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; OAI-SearchBot/1.3; +https://openai.com/searchbot",
          "AI Search", 0.008, 0.002),
    Agent("chatgpt-user", "ChatGPT-User/1.0",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; ChatGPT-User/1.0; +https://openai.com/bot",
          "AI Assistant", 0.004),
    Agent("claude-searchbot", "Claude-SearchBot/1.0",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; Claude-SearchBot/1.0; +Claude-SearchBot@anthropic.com)",
          "AI Search", 0.005, 0.002),
    Agent("claudebot", "ClaudeBot/1.0",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; ClaudeBot/1.0; +claudebot@anthropic.com)",
          "AI Crawler", 0.03, 0.003, ips=(("198.51.100.61", "US", 0.7),)),
    Agent("perplexitybot", "PerplexityBot/1.0",
          "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko; compatible; PerplexityBot/1.0; +https://perplexity.ai/perplexitybot)",
          "AI Search", 0.015, 0.002, ips=(("192.0.2.90", "US", 0.8),)),
    Agent("semrushbot", "SemrushBot/7", "Mozilla/5.0 (compatible; SemrushBot/7~bl; +http://www.semrush.com/bot.html)",
          "Search Engine Optimization", 0.02, 0.01, ips=(("203.0.113.140", "DE", 0.9),)),
    Agent("ahrefsbot", "AhrefsBot/7.0", "Mozilla/5.0 (compatible; AhrefsBot/7.0; +http://ahrefs.com/robot/)",
          "Search Engine Optimization", 0.015, 0.01, ips=(("203.0.113.201", "SG", 0.9),)),
    Agent("facebook", "facebookexternalhit/1.1", "facebookexternalhit/1.1 (+http://www.facebook.com/externalhit_uatext.php)",
          "Page Preview", 0.008),
    Agent("slack", "Slackbot-LinkExpanding 1.0", "Slackbot-LinkExpanding 1.0 (+https://api.slack.com/robots)", "Page Preview", 0.004),
    # 確認の無いもの（探り回るもの・名乗りだけのもの）。ふだんは来ず、actors で足す
    Agent("googlebot-unverified", "Googlebot/2.1", "Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)", None, 0),
    Agent("python-requests", "python-requests/2.32.3", "python-requests/2.32.3", None, 0),
    Agent("curl", "curl/8.5.0", "curl/8.5.0", None, 0),
    Agent("no-ua", "（UA なし）", "", None, 0),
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
    """仕込んだ場面の送り元（1つの IP）。hours は来た時間（今の時の何時間前から、何時間前の手前まで）。"""

    site_id: int
    ip: str
    country: str
    agent: str
    hours: tuple[int, int]
    per_hour: int
    paths: tuple[tuple[str, int], ...]  # 行き先と返したステータス。リクエストは均等に分ける
    challenged: int = 0  # 初めの何回にチャレンジを出したか（403）。全部なら、チャレンジで諦めた


_PROBE_PATHS = tuple((p, 404) for p, _ in PROBES)
ACTORS = [
    Actor(1, "203.0.113.24", "US", "python-requests", (9, 1), 2400, _PROBE_PATHS),
    Actor(1, "198.51.100.7", "SG", "googlebot-unverified", (30, 0), 95,
          (("/glossary/wms", 200), ("/news/2024-problem-trend", 200), ("/wp-login.php", 404), ("/.env", 404))),
    Actor(1, "192.0.2.45", "JP", "chrome-win", (6, 5), 300,
          (("/", 200), ("/glossary/wms", 200), ("/tools/automated-warehouse", 200), ("/case/joint-delivery", 200)), challenged=20),
    Actor(1, "2001:db8:5::3a", "DE", "no-ua", (14, 13), 120, (("/", 403),), challenged=120),
    Actor(2, "203.0.113.88", "CN", "curl", (20, 18), 210, _PROBE_PATHS),
]


# --- 期間 -------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Window:
    hours: list[datetime]  # 期間の1時間ごとの始まり（最後は今の時。途中まで）
    bucket: Bucket
    start: datetime
    end: datetime  # 今


def _window(period: AccessPeriod, now: datetime) -> Window:
    now_hour = now.replace(minute=0, second=0, microsecond=0)
    if period == "last_30_days":
        start = (now_hour - timedelta(days=29)).replace(hour=0)
        bucket: Bucket = "day"
    else:
        start = now_hour - PERIOD_SHIFT[period] + HOUR
        bucket = "hour"
    count = int((now_hour - start) / HOUR) + 1
    return Window([start + i * HOUR for i in range(count)], bucket, start, now)


def _shifted(w: Window, shift: timedelta) -> Window:
    return Window([h - shift for h in w.hours], w.bucket, w.start - shift, w.end - shift)


def _buckets(w: Window) -> list[datetime]:
    if w.bucket == "hour":
        return w.hours
    return sorted({h.replace(hour=0) for h in w.hours})


def _bucket_of(w: Window, hour: datetime) -> datetime:
    return hour if w.bucket == "hour" else hour.replace(hour=0)


# --- 1時間ごとの数字 ----------------------------------------------------------------------------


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
        rng = random.Random(f"{actor.ip}:{hour.isoformat()}")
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
        challenged=0,
    )
    for hours in actor_hours:
        a = hours.get(hour)
        if a is None:
            continue
        totals.requests += a.requests
        totals.challenged += a.challenged
        totals.status_4xx += a.challenged + sum(n for (_, status), n in a.by_path.items() if status >= 400)
    return totals


def _add(into: AccessTotals, more: AccessTotals) -> None:
    for name in AccessTotals.model_fields:
        setattr(into, name, getattr(into, name) + getattr(more, name))


def _zero() -> AccessTotals:
    return AccessTotals(requests=0, verified_bots=0, status_4xx=0, status_5xx=0, blocked=0, challenged=0)


def _series(site: DemoSite, w: Window, now: datetime) -> list[AccessPoint]:
    actor_hours = [_actor_hours(a, now) for a in _site_actors(site.site_id)]
    points = {b: AccessPoint(time=b, **_zero().model_dump()) for b in _buckets(w)}
    for hour in w.hours:
        _add(points[_bucket_of(w, hour)], _hour_totals(site, hour, actor_hours))
    return list(points.values())


def _sum(points: Iterable[AccessTotals]) -> AccessTotals:
    total = _zero()
    for p in points:
        _add(total, p)
    return total


# --- 全サイトの様子 ------------------------------------------------------------------------------


def demo_access(period: AccessPeriod, compare: AccessCompare, now: datetime) -> Access:
    w = _window(period, now)
    before = _shifted(w, PERIOD_SHIFT[period]) if compare == "previous_period" else None
    sites = []
    for site in SITES:
        series = _series(site, w, now)
        compare_series = _series(site, before, now) if before else None
        sites.append(
            AccessSite(
                site_id=site.site_id,
                name=site.name,
                totals=_sum(series),
                compare_totals=_sum(compare_series) if compare_series is not None else None,
                series=series,
                compare_series=compare_series,
            )
        )
    return Access(
        period=AccessSpan(start=w.start, end=w.end),
        compare=AccessSpan(start=before.start, end=before.end) if before else None,
        bucket=w.bucket,
        fetched_at=now,
        sites=sites,
    )


# --- 1つのサイトの表 ----------------------------------------------------------------------------


def _base_sum(site: DemoSite, w: Window) -> int:
    return sum(_base(site, h) for h in w.hours)


def _share_per_hour(site: DemoSite, w: Window, share: float) -> dict[datetime, int]:
    """ふだんのリクエストのうち、ある割合の分（名前ごと・IP ごと）。表と行の中身で数がそろうよう、1時間ごとに丸める。"""
    return {h: round(_base(site, h) * share) for h in w.hours}


def _share_sum(site: DemoSite, w: Window | None, share: float) -> int:
    return sum(_share_per_hour(site, w, share).values()) if w else 0


def _actor_sum(actor: Actor, w: Window, now: datetime) -> ActorHour:
    total = ActorHour()
    for hour, a in _actor_hours(actor, now).items():
        if hour in w.hours:
            total.requests += a.requests
            total.challenged += a.challenged
            for key, n in a.by_path.items():
                total.by_path[key] = total.by_path.get(key, 0) + n
    return total


@dataclass
class Counts:
    requests: int = 0
    compare: int = 0
    status_403: int = 0
    status_404: int = 0
    blocked: int = 0
    challenged: int = 0


def _agent_counts(agent: Agent, requests: int) -> Counts:
    return Counts(
        requests=requests,
        status_403=requests if agent.blocked else 0,
        status_404=round(requests * agent.not_found),
        blocked=requests if agent.blocked else 0,
    )


def _add_actor(c: Counts, a: ActorHour) -> None:
    c.requests += a.requests
    c.challenged += a.challenged
    c.status_403 += a.challenged + sum(n for (_, status), n in a.by_path.items() if status == 403)
    c.status_404 += sum(n for (_, status), n in a.by_path.items() if status == 404)


@dataclass
class PageInfo:
    """ページごとの数。表と、押したときの中身の両方で使う（1時間ごとに丸めて足すので、どちらも同じ数になる）。"""

    per_hour: dict[datetime, int] = field(default_factory=lambda: defaultdict(int))
    statuses: dict[tuple[int, str | None], int] = field(default_factory=lambda: defaultdict(int))
    agents: dict[str, int] = field(default_factory=lambda: defaultdict(int))  # 名前の印 → 回数
    ips: dict[str, tuple[str, int]] = field(default_factory=dict)  # IP → （国、回数）
    other_ips: int = 0  # 一覧に出さない、少しずつ来る IP の数の目安

    @property
    def requests(self) -> int:
        return sum(self.per_hour.values())

    def count(self, status: int, action: str | None = "any") -> int:
        return sum(n for (s, a), n in self.statuses.items() if s == status and (action == "any" or a == action))

    def ip_count(self) -> int:
        return self.other_ips + sum(1 for ip in self.ips if ip in _ACTOR_IPS)

    def add(self, hour: datetime, status: int, action: str | None, n: int, agent: str, ip: tuple[str, str] | None = None) -> None:
        self.per_hour[hour] += n
        self.statuses[(status, action)] += n
        self.agents[agent] += n
        if ip:
            country, before = self.ips.get(ip[0], (ip[1], 0))
            self.ips[ip[0]] = (country, before + n)


_ACTOR_IPS = {a.ip for a in ACTORS}


def _pages(site: DemoSite, w: Window, now: datetime) -> dict[str, PageInfo]:
    """ページごとの数。本物のページはふだんのリクエスト（GPTBot はブロック）、無いページは 404 を返した分と、仕込んだ場面。"""
    agent_total = {a.key: _share_sum(site, w, a.share) for a in AGENTS if a.share}
    ip_total = {ip: (a.key, country, _share_sum(site, w, a.share * share)) for a in AGENTS for ip, country, share in a.ips}
    pages: dict[str, PageInfo] = {}
    for path, share in PAGES:
        info = pages[path] = PageInfo()
        for hour in w.hours:
            base = _base(site, hour)
            n = round(base * share)
            blocked = min(n, round(base * BLOCKED_SHARE * share))
            info.per_hour[hour] += n
            info.statuses[(200, None)] += n - blocked
            info.statuses[(403, "block")] += blocked
        for key, total in agent_total.items():
            info.agents[key] += round(total * share)
        for ip, (_, country, total) in ip_total.items():
            info.ips[ip] = (country, round(total * share))
        info.other_ips = max(1, round(info.requests / 25))
    for path, share in PROBES:
        info = pages[path] = PageInfo()
        for hour in w.hours:
            n = round(_base(site, hour) * NOT_FOUND_SHARE * share)
            info.per_hour[hour] += n
            info.statuses[(404, None)] += n
        for a in AGENTS:
            if a.share and a.not_found:
                info.agents[a.key] += round(agent_total[a.key] * a.not_found * share)
        info.other_ips = max(1, round(info.requests / 12))
    for actor in _site_actors(site.site_id):
        for hour, a in _actor_hours(actor, now).items():
            if hour not in w.hours:
                continue
            ip = (actor.ip, actor.country)
            for (path, status), n in a.by_path.items():
                pages.setdefault(path, PageInfo()).add(hour, status, None, n, actor.agent, ip)
            if a.challenged:
                pages.setdefault(actor.paths[0][0], PageInfo()).add(hour, 403, "challenge", a.challenged, actor.agent, ip)
    return pages


def _agent_rows(site: DemoSite, w: Window, before: Window | None, now: datetime) -> list[AgentRow]:
    """UA ごとの行（多い順、全部）。Radar のボットの一覧で、ボットと運営会社も入れる。"""
    actors = [(a, _actor_sum(a, w, now), _actor_sum(a, before, now) if before else ActorHour()) for a in _site_actors(site.site_id)]
    agent_counts: dict[str, Counts] = {}
    for agent in AGENTS:
        c = _agent_counts(agent, _share_sum(site, w, agent.share))
        c.compare = _share_sum(site, before, agent.share)
        agent_counts[agent.key] = c
    for actor, now_sum, before_sum in actors:
        c = agent_counts[actor.agent]
        _add_actor(c, now_sum)
        c.compare += before_sum.requests
    agents = [
        AgentRow(
            key=a.key, name=a.name, user_agent=a.user_agent, verified=a.verified, bot=None, operator=None, requests=c.requests,
            compare_requests=c.compare if before else None, status_403=c.status_403, status_404=c.status_404,
            blocked=c.blocked, challenged=c.challenged,
        )
        for a in AGENTS
        if (c := agent_counts[a.key]).requests > 0
    ]
    return with_bots(sorted(agents, key=lambda r: -r.requests), demo_matcher())


def demo_access_site(site_id: int, period: AccessPeriod, compare: AccessCompare, now: datetime) -> AccessSiteDetail | None:
    site = SITE_BY_ID.get(site_id)
    if site is None:
        return None
    w = _window(period, now)
    before = _shifted(w, PERIOD_SHIFT[period]) if compare == "previous_period" else None
    actors = [(a, _actor_sum(a, w, now), _actor_sum(a, before, now) if before else ActorHour()) for a in _site_actors(site_id)]
    agents = _agent_rows(site, w, before, now)

    # IP ごと
    ips: list[IpRow] = []
    for agent in AGENTS:
        for ip, country, share in agent.ips:
            c = _agent_counts(agent, _share_sum(site, w, agent.share * share))
            rng = random.Random(f"{site_id}:{ip}")
            ips.append(
                IpRow(
                    ip=ip, country=country, requests=c.requests,
                    compare_requests=_share_sum(site, before, agent.share * share) if before else None,
                    agent=agent.name, agent_verified=agent.verified, status_404=c.status_404, blocked=c.blocked,
                    challenged=0, last_seen=now - timedelta(minutes=rng.randint(1, 25)),
                )
            )
    for actor, now_sum, before_sum in actors:
        if now_sum.requests == 0:
            continue
        c = Counts()
        _add_actor(c, now_sum)
        agent = AGENT_BY_KEY[actor.agent]
        ips.append(
            IpRow(
                ip=actor.ip, country=actor.country, requests=c.requests,
                compare_requests=before_sum.requests if before else None, agent=agent.name,
                agent_verified=agent.verified, status_404=c.status_404, blocked=0, challenged=c.challenged,
                last_seen=_actor_last_seen(actor, now),
            )
        )
    ips = [r for r in ips if r.requests > 0]

    # ページごと
    pages = [
        PageRow(path=path, requests=info.requests, status_403=info.count(403), status_404=info.count(404), ips=info.ip_count())
        for path, info in _pages(site, w, now).items()
    ]

    # 多い順に TOP 件まで
    return AccessSiteDetail(
        site_id=site_id,
        name=site.name,
        agents=agents[:TOP],
        ips=sorted(ips, key=lambda r: -r.requests)[:TOP],
        pages=sorted((r for r in pages if r.requests > 0), key=lambda r: -r.requests)[:TOP],
    )


def _actor_last_seen(actor: Actor, now: datetime) -> datetime:
    now_hour = now.replace(minute=0, second=0, microsecond=0)
    _, end = actor.hours
    # 来た時間の終わりの少し前。end が 0（今も来ている）なら、今の数分前
    return now - timedelta(minutes=3) if end == 0 else now_hour - end * HOUR - timedelta(minutes=2)


# --- 行を押したときの中身 -------------------------------------------------------------------------


def _item_series(w: Window, per_hour: dict[datetime, int]) -> list[ItemPoint]:
    points = {b: 0 for b in _buckets(w)}
    for hour, n in per_hour.items():
        if hour in w.hours:
            points[_bucket_of(w, hour)] += n
    return [ItemPoint(time=t, requests=n) for t, n in points.items()]


def _spread_pages(requests: int, status: int, top: int = 10) -> list[ItemPage]:
    rows = [ItemPage(path=path, status=status, requests=round(requests * share / PAGE_SHARE)) for path, share in PAGES]
    return sorted((r for r in rows if r.requests > 0), key=lambda r: -r.requests)[:top]


def _totals_of(c: Counts, verified: bool) -> AccessTotals:
    return AccessTotals(
        requests=c.requests,
        verified_bots=c.requests if verified else 0,
        status_4xx=c.status_403 + c.status_404,
        status_5xx=0,
        blocked=c.blocked,
        challenged=c.challenged,
    )


def _regular_ip_item(site: DemoSite, agent: Agent, ip: str, country: str, share: float, w: Window, before: Window | None,
                     now: datetime) -> AccessItem:
    per_hour = _share_per_hour(site, w, agent.share * share)
    c = _agent_counts(agent, sum(per_hour.values()))
    rng = random.Random(f"{site.site_id}:{ip}")
    first = w.start + timedelta(minutes=rng.randint(0, 40))
    last = now - timedelta(minutes=rng.randint(1, 25))
    status = 403 if agent.blocked else 200
    runs = [StatusRun(start=first, end=last, status=status, action="block" if agent.blocked else None,
                      count=c.requests - c.status_404)]
    if c.status_404:
        runs.append(StatusRun(start=first, end=last, status=404, action=None, count=c.status_404))
    return AccessItem(
        kind="ip", value=ip, title=f"{ip}（{country}）", verified=None, totals=_totals_of(c, agent.verified is not None),
        compare_requests=_share_sum(site, before, agent.share * share) if before else None,
        first_seen=first, last_seen=last, series=_item_series(w, per_hour), runs=runs,
        agents=[ItemAgent(key=agent.key, name=agent.name, user_agent=agent.user_agent, verified=agent.verified, requests=c.requests)],
        ips=[], pages=_spread_pages(c.requests, status), statuses=[],
    )


def _actor_item(actor: Actor, w: Window, before: Window | None, now: datetime) -> AccessItem | None:
    hours = {h: a for h, a in _actor_hours(actor, now).items() if h in w.hours}
    if not hours:
        return None
    c = Counts()
    total = ActorHour()
    for a in hours.values():
        _add_actor(c, a)
        total.requests += a.requests
        total.challenged += a.challenged
        for key, n in a.by_path.items():
            total.by_path[key] = total.by_path.get(key, 0) + n
    agent = AGENT_BY_KEY[actor.agent]
    first = min(hours) + timedelta(minutes=2)
    last = _actor_last_seen(actor, now)

    # 時刻順のまとめ。チャレンジを出した後、ふつうに見られたか（通ったか）・来なくなったか（諦めたか）を見られるように
    runs: list[StatusRun] = []
    rest_start = first
    if total.challenged:
        all_challenged = total.challenged == total.requests
        end = last if all_challenged else first + timedelta(minutes=8)
        runs.append(StatusRun(start=first, end=end, status=403, action="challenge", count=total.challenged))
        rest_start = end + timedelta(minutes=1)
    by_status: dict[int, int] = defaultdict(int)
    for (_, status), n in total.by_path.items():
        by_status[status] += n
    for status, n in sorted(by_status.items()):
        if n:
            runs.append(StatusRun(start=rest_start, end=last, status=status, action=None, count=n))

    pages = [ItemPage(path=path, status=status, requests=n) for (path, status), n in total.by_path.items() if n]
    if total.challenged:
        pages.append(ItemPage(path=actor.paths[0][0], status=403, requests=total.challenged))
    before_requests = sum(a.requests for h, a in _actor_hours(actor, now).items() if before and h in before.hours)
    return AccessItem(
        kind="ip", value=actor.ip, title=f"{actor.ip}（{actor.country}）", verified=None, totals=_totals_of(c, False),
        compare_requests=before_requests if before else None, first_seen=first, last_seen=last,
        series=_item_series(w, {h: a.requests for h, a in hours.items()}), runs=runs,
        agents=[ItemAgent(key=agent.key, name=agent.name, user_agent=agent.user_agent, verified=agent.verified, requests=c.requests)],
        ips=[], pages=sorted(pages, key=lambda p: -p.requests)[:10], statuses=[],
    )


def _agent_item(site: DemoSite, agent: Agent, w: Window, before: Window | None, now: datetime) -> AccessItem | None:
    per_hour = _share_per_hour(site, w, agent.share)
    actors = [a for a in _site_actors(site.site_id) if a.agent == agent.key]
    ip_rows: list[ItemIp] = []
    pages: dict[tuple[str, int], int] = defaultdict(int)
    c = _agent_counts(agent, sum(per_hour.values()))
    for page in _spread_pages(c.requests, 403 if agent.blocked else 200, top=len(PAGES)):
        pages[(page.path, page.status)] += page.requests
    for ip, country, share in agent.ips:
        ip_rows.append(ItemIp(ip=ip, country=country, requests=_share_sum(site, w, agent.share * share)))
    compare = _share_sum(site, before, agent.share) if before else None
    first, last = w.start, now
    for actor in actors:
        hours = {h: a for h, a in _actor_hours(actor, now).items() if h in w.hours}
        for hour, a in hours.items():
            per_hour[hour] = per_hour.get(hour, 0) + a.requests
            _add_actor(c, a)
            for key, n in a.by_path.items():
                pages[key] += n
            if a.challenged:
                pages[(actor.paths[0][0], 403)] += a.challenged
        n = sum(a.requests for a in hours.values())
        if n:
            ip_rows.append(ItemIp(ip=actor.ip, country=actor.country, requests=n))
        if compare is not None and before is not None:
            compare += sum(a.requests for h, a in _actor_hours(actor, now).items() if h in before.hours)
        if agent.share == 0 and hours:
            first, last = min(hours) + timedelta(minutes=2), _actor_last_seen(actor, now)
    if c.requests == 0:
        return None
    return AccessItem(
        kind="agent", value=agent.key, title=agent.name, verified=agent.verified, totals=_totals_of(c, agent.verified is not None),
        compare_requests=compare, first_seen=first, last_seen=last, series=_item_series(w, per_hour), runs=[], agents=[],
        ips=sorted((r for r in ip_rows if r.requests > 0), key=lambda r: -r.requests)[:20],
        pages=sorted((ItemPage(path=p, status=s, requests=n) for (p, s), n in pages.items() if n), key=lambda r: -r.requests)[:10],
        statuses=[],
    )


def _page_item(site: DemoSite, path: str, w: Window, before: Window | None, now: datetime) -> AccessItem | None:
    info = _pages(site, w, now).get(path)
    if info is None or info.requests == 0:
        return None
    before_info = _pages(site, before, now).get(path) if before else None
    hours = [h for h, n in info.per_hour.items() if n]
    now_hour = now.replace(minute=0, second=0, microsecond=0)
    last = now - timedelta(minutes=1) if max(hours) == now_hour else max(hours) + timedelta(minutes=59)
    totals = AccessTotals(
        requests=info.requests,
        verified_bots=sum(n for key, n in info.agents.items() if AGENT_BY_KEY[key].verified),
        status_4xx=info.count(403) + info.count(404),
        status_5xx=0,
        blocked=info.count(403, "block"),
        challenged=info.count(403, "challenge"),
    )
    agents = [
        ItemAgent(key=key, name=a.name, user_agent=a.user_agent, verified=a.verified, requests=n)
        for key, n in info.agents.items()
        if n and (a := AGENT_BY_KEY[key])
    ]
    return AccessItem(
        kind="page", value=path, title=path, verified=None, totals=totals,
        compare_requests=(before_info.requests if before_info else 0) if before else None,
        first_seen=min(hours) + timedelta(minutes=1), last_seen=last, series=_item_series(w, info.per_hour), runs=[],
        statuses=sorted((StatusCount(status=st, action=act, count=n) for (st, act), n in info.statuses.items() if n),
                        key=lambda r: -r.count),
        agents=sorted(agents, key=lambda r: -r.requests)[:10],
        ips=sorted((ItemIp(ip=ip, country=c, requests=n) for ip, (c, n) in info.ips.items() if n), key=lambda r: -r.requests)[:20],
        pages=[],
    )


def demo_access_item(
    site_id: int, kind: str, value: str, period: AccessPeriod, compare: AccessCompare, now: datetime
) -> AccessItem | None:
    site = SITE_BY_ID.get(site_id)
    if site is None:
        return None
    w = _window(period, now)
    before = _shifted(w, PERIOD_SHIFT[period]) if compare == "previous_period" else None
    if kind == "agent":
        agent = AGENT_BY_KEY.get(value)
        return _agent_item(site, agent, w, before, now) if agent else None
    if kind == "page":
        return _page_item(site, value, w, before, now)
    for actor in _site_actors(site_id):
        if actor.ip == value:
            return _actor_item(actor, w, before, now)
    for agent in AGENTS:
        for ip, country, share in agent.ips:
            if ip == value:
                return _regular_ip_item(site, agent, ip, country, share, w, before, now)
    return None


# --- クローラー（UA を Radar のボットの一覧で運営会社にまとめたもの）-------------------------------------------


def _agent_crawler(agent: Agent) -> str | None:
    bot = demo_matcher().match(agent.user_agent)
    return crawler_key(bot.operator if bot else None, agent.verified)


def _counts_of(rows: Iterable[AgentRow]) -> CrawlerCounts:
    rows = list(rows)
    return CrawlerCounts(
        requests=sum(r.requests for r in rows),
        unverified_requests=sum(r.requests for r in rows if r.verified is None),
        blocked=sum(r.blocked for r in rows),
        challenged=sum(r.challenged for r in rows),
    )


def _crawler_rows(w: Window, before: Window | None, now: datetime) -> dict[str, dict[int, list[AgentRow]]]:
    """クローラーの行の印 → サイト → そのサイトの、このクローラーの UA の行。"""
    groups: dict[str, dict[int, list[AgentRow]]] = {}
    for site in SITES:
        for row in _agent_rows(site, w, before, now):
            key = crawler_key(row.operator, row.verified)
            if key is not None:
                groups.setdefault(key, {}).setdefault(site.site_id, []).append(row)
    return groups


def _bot_names(rows: Iterable[AgentRow]) -> list[str]:
    totals: dict[str, int] = defaultdict(int)
    for r in rows:
        totals[r.bot or r.name] += r.requests
    return [name for name, _ in sorted(totals.items(), key=lambda x: -x[1])]


def demo_access_crawlers(period: AccessPeriod, compare: AccessCompare, now: datetime) -> AccessCrawlers:
    w = _window(period, now)
    before = _shifted(w, PERIOD_SHIFT[period]) if compare == "previous_period" else None
    rows = []
    # 比べる期間の数は、比べる期間を今の期間として数え直す（指標ごとに比べるため）
    previous = _crawler_rows(before, None, now) if before else None
    for key, by_site in _crawler_rows(w, before, now).items():
        every = [r for site_rows in by_site.values() for r in site_rows]
        then = [r for site_rows in (previous or {}).get(key, {}).values() for r in site_rows]
        rows.append(
            CrawlerRow(
                key=key,
                operator=None if key == OTHER_KEY else key,
                bots=_bot_names(every),
                totals=_counts_of(every),
                compare_totals=_counts_of(then) if previous is not None else None,
                sites=[CrawlerSite(site_id=s.site_id, **_counts_of(by_site.get(s.site_id, [])).model_dump()) for s in SITES],
            )
        )
    return AccessCrawlers(
        sites=[SiteRef(site_id=s.site_id, name=s.name) for s in SITES],
        crawlers=sorted(rows, key=lambda r: (r.key == OTHER_KEY, -r.totals.requests)),
    )


def _crawler_per_hour(site: DemoSite, key: str, w: Window, now: datetime) -> dict[datetime, int]:
    """サイト×クローラーの1時間ごとの数（UA の行と同じく、1時間ごとに丸めて足す）。"""
    per_hour: dict[datetime, int] = defaultdict(int)
    agents = {a.key for a in AGENTS if _agent_crawler(a) == key}
    for agent in AGENTS:
        if agent.key in agents and agent.share:
            for hour, n in _share_per_hour(site, w, agent.share).items():
                per_hour[hour] += n
    for actor in _site_actors(site.site_id):
        if actor.agent in agents:
            for hour, a in _actor_hours(actor, now).items():
                if hour in w.hours:
                    per_hour[hour] += a.requests
    return per_hour


def demo_access_crawler(key: str, period: AccessPeriod, compare: AccessCompare, now: datetime) -> CrawlerItem | None:
    w = _window(period, now)
    before = _shifted(w, PERIOD_SHIFT[period]) if compare == "previous_period" else None
    by_site = _crawler_rows(w, before, now).get(key)
    if not by_site:
        return None
    every = [r for site_rows in by_site.values() for r in site_rows]
    totals = _counts_of(every)
    # 返したステータスの内訳。ブロック・チャレンジ・404 と、残りはふつうに返した（200）
    statuses = {(403, "block"): totals.blocked, (403, "challenge"): totals.challenged,
                (404, None): sum(r.status_404 for r in every)}
    statuses[(403, None)] = sum(r.status_403 for r in every) - totals.blocked - totals.challenged
    statuses[(200, None)] = totals.requests - sum(statuses.values())
    agents: dict[str, CrawlerAgent] = {}
    for r in every:
        a = agents.setdefault(r.key, CrawlerAgent(name=r.name, user_agent=r.user_agent, verified=r.verified, requests=0))
        a.requests += r.requests
    sites = []
    for site in SITES:
        per_hour = _crawler_per_hour(site, key, w, now)
        sites.append(
            CrawlerSiteSeries(
                site_id=site.site_id,
                name=site.name,
                requests=sum(r.requests for r in by_site.get(site.site_id, [])),
                series=_item_series(w, per_hour),
                compare_series=_item_series(before, _crawler_per_hour(site, key, before, now)) if before else None,
            )
        )
    return CrawlerItem(
        key=key,
        operator=None if key == OTHER_KEY else key,
        title=OTHER_TITLE if key == OTHER_KEY else key,
        bots=_bot_names(every),
        totals=totals,
        compare_requests=sum(r.compare_requests or 0 for r in every) if before else None,
        bucket=w.bucket,
        sites=sites,
        statuses=sorted((StatusCount(status=st, action=act, count=n) for (st, act), n in statuses.items() if n > 0),
                        key=lambda r: -r.count),
        agents=sorted(agents.values(), key=lambda a: -a.requests),
    )
