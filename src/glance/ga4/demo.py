"""GA4 の画面のデモ用のダミーの数字（screen_design.md §6・§10、technical_design.md §6.7）。

ここで作るのは数だけで、期間（glance/periods.py）と応答の組み立て（glance/ga4/build.py）は本物と共通。
数字はサイト・日付から決まり、同じ条件なら同じ数字になる。言語のフィルターと「ランディングページなしを除く」は、
言語・ランディングページなしの割合で数を減らして表す。今日は、今までの時間の分だけ（本物と同じく途中の数）。
DB・Google・利用者のデータには触れない。
"""

import random
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from glance.demo_data import DIURNAL, demo_pages
from glance.ga4 import build
from glance.ga4.build import Periods, RowCount, language_matches
from glance.ga4.schemas import (
    FlowItem,
    Ga4PeriodName,
    FlowKind,
    FlowPoint,
    FlowRow,
    FlowSite,
    Ga4,
    Ga4Point,
    Ga4Rows,
    Ga4Site,
    Ga4Totals,
    RowKind,
    Ga4Counts,
    SiteShares,
)
from glance.ga4_data import NOT_SET, OTHER
from glance.google.fake import DEMO_SITES
from glance.ids import selected_sites
from glance.jst import HOURS_PER_DAY
from glance.periods import CompareName, Range
from glance.report import Bucket


@dataclass(frozen=True)
class DemoSite:
    site_id: int
    name: str
    sessions: int  # 平日の1日のセッションの目安（言語・ランディングページで絞る前）


# サイトの名前は、ほかのデモと同じ「デモサイト A〜E」（glance/google/fake.py）。ID はサイト設定のデモと同じ並び
_SESSIONS = [1500, 3600, 900, 420, 60]
SITES = [DemoSite(i + 1, name, n) for i, ((_, name), n) in enumerate(zip(DEMO_SITES, _SESSIONS, strict=True))]
SITE_BY_ID = {s.site_id: s for s in SITES}
# ページのタイトル（サイト, パス）。本物と同じく、表に出す行だけに付ける
TITLES = {(s.site_id, path): title for s in SITES for title, path in demo_pages(s.name)}

# 言語（GA4 の値のまま）と、セッションに占める割合。日本語以外には、GA4 が除かないボットが多い
LANGUAGES = [("Japanese", 0.70), ("English", 0.12), ("Chinese", 0.09), ("Korean", 0.03), ("(other)", 0.06)]
NO_LANDING = 0.10  # ランディングページなし（ページを見ていない）セッションの割合
LANDING_OTHER = 0.08  # 取り込みで上位300に入らなかったランディングページ・閲覧ページの割合（OTHER）

ENGAGEMENT_SECONDS = 62  # セッションあたりのエンゲージメント時間（秒）の目安（サイト・日ごとに RATE_JITTER だけ動かす）
RATE_JITTER = 0.1  # 割合（セッションあたりの PV・時間など）のばらつき（±）
PAGES_PER_SESSION = 1.25
USERS_PER_SESSION = 0.85
WEEKEND = 0.7  # 土日の多さ（平日に比べて）
TREND_FROM = date(2026, 1, 1)
TREND_PER_DAY = 0.001  # 日がたつほど少しずつ増える
JITTER = 0.15  # 日ごとのばらつき（±）
SHARE_JITTER = 0.3  # サイトごとの割合のばらつき（±）

AI_ASSISTANT_FROM = date(2026, 5, 13)  # GA4 の既定のチャネルに AI Assistant が加わった日。それより前は Referral に数えられた
# チャネル・参照元/メディアの名前・割合・セッションあたりの PV・セッションあたりのエンゲージメント時間（秒）
Flow = tuple[str, float, float, float]
CHANNELS: list[Flow] = [
    ("Organic Search", 0.70, 1.28, 68),
    ("Direct", 0.11, 1.35, 74),
    ("Referral", 0.05, 1.42, 81),
    ("AI Assistant", 0.045, 1.60, 112),
    ("Organic Social", 0.03, 1.12, 31),
    ("Unassigned", 0.065, 1.0, 6),
]
SOURCES: list[Flow] = [
    ("google / organic", 0.50, 1.29, 69), ("(direct) / (none)", 0.11, 1.35, 74), ("bing / organic", 0.07, 1.25, 63),
    ("yahoo / organic", 0.05, 1.22, 58), ("chatgpt.com / referral", 0.035, 1.62, 115),
    ("x.com / referral", 0.02, 1.08, 24), ("t.co / referral", 0.015, 1.06, 21), ("note.com / referral", 0.015, 1.30, 66),
    ("duckduckgo / organic", 0.015, 1.27, 66), ("newsletter / email", 0.03, 1.55, 95),
    ("perplexity.ai / referral", 0.01, 1.70, 121), ("gemini.google.com / referral", 0.008, 1.58, 104),
    ("copilot.microsoft.com / referral", 0.004, 1.52, 98), ("b.hatena.ne.jp / referral", 0.01, 1.35, 52),
    ("news.yahoo.co.jp / referral", 0.008, 1.15, 38), ("facebook.com / referral", 0.006, 1.10, 29),
    ("linkedin.com / referral", 0.004, 1.40, 70), ("baidu / organic", 0.004, 1.0, 8),
    ("(not set) / (not set)", 0.03, 1.0, 6),
]
DEVICES = [("desktop", 0.55), ("mobile", 0.40), ("tablet", 0.05)]
VISITORS = [("new", 0.72), ("returning", 0.28)]
COUNTRIES = [  # 国のコード（GA4 の countryId）と割合。名前は画面で付ける
    ("JP", 0.80), ("US", 0.07), ("CN", 0.05), ("KR", 0.02), ("TW", 0.02), ("SG", 0.01), ("DE", 0.01), ("GB", 0.01), ("VN", 0.01),
]
EVENTS = [  # イベント名と、セッションあたりの回数
    ("page_view", 1.25), ("session_start", 1.0), ("user_engagement", 0.72), ("first_visit", 0.70), ("scroll", 0.48),
    ("click", 0.10), ("file_download", 0.02), ("form_submit", 0.012),
]
PAGE_PAGES = (1.0, 1.8)  # ランディングページごとの、セッションあたりの PV の幅
PAGE_SECONDS = (20, 130)  # ランディングページごとの、セッションあたりのエンゲージメント時間（秒）の幅
GROWTH = (0.85, 1.15)  # 行ごと・期間ごとの増え方の幅（増えた順で並べ替えると順番が変わるように）


@dataclass(frozen=True)
class Conditions:
    """デモの数を決める条件。言語のフィルター・「ランディングページなしを除く」と、今の時刻（今日は、今までの時間の分だけ）。"""

    language: str  # build.language_matches の choice
    exclude_no_landing: bool
    now: datetime  # 日本時間

    def share(self) -> float:
        """フィルターで残るセッションの割合。"""
        language = sum(share for name, share in LANGUAGES if language_matches(self.language, name))
        return language * (1 - NO_LANDING if self.exclude_no_landing else 1)

    def _hours(self, d: date) -> int:
        """その日の、今までに始まった時間の数（今日のほかは丸1日）。"""
        return self.now.hour + 1 if d == self.now.date() else HOURS_PER_DAY

    def sessions(self, site: DemoSite, d: date) -> float:
        """その日の、絞ったあとのセッション（今日は、今までの時間の分）。"""
        return _day_sessions(site, d) * self.share() * sum(DIURNAL[: self._hours(d)]) / sum(DIURNAL)

    def hour_share(self, at: datetime) -> float:
        """その日の数のうち、その時間（at）の分の割合。"""
        return DIURNAL[at.hour] / sum(DIURNAL[: self._hours(at.date())])


def _day_sessions(site: DemoSite, d: date) -> float:
    """絞る前の、その日のセッション。"""
    rng = random.Random(f"ga4:{site.site_id}:{d.isoformat()}")
    week = WEEKEND if d.weekday() >= 5 else 1.0
    trend = 1 + TREND_PER_DAY * (d - TREND_FROM).days
    return site.sessions * week * trend * rng.uniform(1 - JITTER, 1 + JITTER)


def _sessions(site: DemoSite, r: Range, f: Conditions) -> float:
    return sum(f.sessions(site, d) for d in r.dates())


def _jitter(seed: str, base: float) -> float:
    """割合を、seed ごとに少しずつ動かす。"""
    return base * random.Random(seed).uniform(1 - RATE_JITTER, 1 + RATE_JITTER)


def _site_rate(site: DemoSite, name: str, d: date, base: float) -> float:
    """サイトごとに違う割合を、さらに日ごとに少しずつ動かす（期間で均しても、サイトの差が残るように）。"""
    return _jitter(f"ga4:{name}:{site.site_id}:{d.isoformat()}", _jitter(f"ga4:{name}:{site.site_id}", base))


def _pages_per_session(site: DemoSite, d: date) -> float:
    """その日の、セッションあたりの PV。"""
    return _site_rate(site, "pages", d, PAGES_PER_SESSION)


def _point(site: DemoSite, at: datetime, sessions: float) -> Ga4Point:
    d = at.date()
    return Ga4Point(
        time=at,
        page_views=round(sessions * _pages_per_session(site, d)),
        sessions=round(sessions),
        engagement_seconds=round(sessions * _seconds(site, d)),
    )


def _series(site: DemoSite, r: Range, bucket: Bucket, f: Conditions) -> list[Ga4Point]:
    starts = build.bucket_starts(r, bucket, f.now)

    def sessions(at: datetime) -> float:
        day = f.sessions(site, at.date())
        return day if bucket == "day" else day * f.hour_share(at)

    return [_point(site, at, sessions(at)) for at in starts]


def _seconds(site: DemoSite, d: date) -> float:
    """その日の、セッションあたりのエンゲージメント時間（秒）。"""
    return _site_rate(site, "seconds", d, ENGAGEMENT_SECONDS)


def _totals(site: DemoSite, r: Range, f: Conditions) -> Ga4Totals:
    days = {d: f.sessions(site, d) for d in r.dates()}
    sessions = sum(days.values())
    return Ga4Totals(
        page_views=round(sum(n * _pages_per_session(site, d) for d, n in days.items())),
        sessions=round(sessions),
        users=round(sessions * USERS_PER_SESSION),
        engagement_seconds=round(sum(n * _seconds(site, d) for d, n in days.items())),
    )


def _site(site: DemoSite, current: Range, before: Range | None, bucket: Bucket, f: Conditions) -> Ga4Site:
    return Ga4Site(
        site_id=site.site_id,
        name=site.name,
        totals=_totals(site, current, f),
        compare_totals=_totals(site, before, f) if before else None,
        series=_series(site, current, bucket, f),
        compare_series=_series(site, before, bucket, f) if before else None,
    )


def _channel_name(channel: str, d: date) -> str:
    """その日の GA4 でのチャネルの名前（AI Assistant が加わる前は Referral）。"""
    return "Referral" if channel == "AI Assistant" and d < AI_ASSISTANT_FROM else channel


def _source_name(source: str, _d: date) -> str:
    return source


@dataclass(frozen=True)
class FlowSet:
    """流入の表の1種類（チャネル・参照元/メディア）のダミーの元。"""

    kind: FlowKind
    flows: list[Flow]
    name: Callable[[str, date], str]  # その日の GA4 での名前


FLOW_SETS: dict[FlowKind, FlowSet] = {
    "channel": FlowSet("channel", CHANNELS, _channel_name),
    "source_medium": FlowSet("source_medium", SOURCES, _source_name),
}


def _flow_day(site: DemoSite, d: date, f: Conditions, fs: FlowSet) -> dict[str, Ga4Counts]:
    """その日の、チャネル・参照元/メディアごとの数。割合は、サイト・日ごとに少しずつ動かす。"""
    sessions = f.sessions(site, d)
    counts: dict[str, Ga4Counts] = defaultdict(Ga4Counts)
    for key, share, pages, seconds in fs.flows:
        n = sessions * _jitter(f"ga4:{fs.kind}:{site.site_id}:{key}:{d.isoformat()}", share)
        build.add_counts(
            counts[fs.name(key, d)],
            Ga4Counts(
                sessions=round(n),
                page_views=round(n * pages),
                engagement_seconds=round(n * _jitter(f"ga4:{fs.kind}-seconds:{site.site_id}:{key}:{d.isoformat()}", seconds)),
            ),
        )
    return counts


def _flows(site: DemoSite, r: Range, f: Conditions, fs: FlowSet) -> dict[str, Ga4Counts]:
    """期間の、チャネル・参照元/メディアごとの数。"""
    counts: dict[str, Ga4Counts] = defaultdict(Ga4Counts)
    for d in r.dates():
        for key, day in _flow_day(site, d, f, fs).items():
            build.add_counts(counts[key], day)
    return counts


def _flow_rows(r: Range, before: Range | None, f: Conditions, fs: FlowSet) -> list[FlowRow]:
    return build.flow_rows(
        [s.site_id for s in SITES],
        {s.site_id: _flows(s, r, f, fs) for s in SITES},
        {s.site_id: _flows(s, before, f, fs) for s in SITES} if before else {},
    )


def _flow_series(site: DemoSite, r: Range, bucket: Bucket, f: Conditions, fs: FlowSet, key: str) -> list[FlowPoint]:
    """1つのチャネル・参照元/メディアの、区切りごとのセッション。1時間ごとは、その日の数を時刻ごとの多さで分ける。"""
    days = {d: _flow_day(site, d, f, fs).get(key, Ga4Counts()).sessions for d in r.dates()}
    return [
        FlowPoint(time=at, sessions=days[at.date()] if bucket == "day" else round(days[at.date()] * f.hour_share(at)))
        for at in build.bucket_starts(r, bucket, f.now)
    ]


def _split(site: DemoSite, name: str, sessions: float, shares: list[tuple[str, float]]) -> dict[str, int]:
    """セッションを、サイトごとに少しずつ違う割合で分ける。"""
    rng = random.Random(f"ga4:{name}:{site.site_id}")
    weights = {key: share * rng.uniform(1 - SHARE_JITTER, 1 + SHARE_JITTER) for key, share in shares}
    total = sum(weights.values())
    return {key: round(sessions * w / total) for key, w in weights.items()}


def _site_shares(site: DemoSite, r: Range, f: Conditions) -> SiteShares:
    sessions = _sessions(site, r, f)
    return build.site_shares(site.site_id, _split(site, "device", sessions, DEVICES), _split(site, "visitor", sessions, VISITORS))


def _periods(period: Ga4PeriodName, compare: CompareName, now: datetime, start: date | None, end: date | None) -> Periods:
    """デモは、いつも昨日まで（と今日の今まで）数字がある。"""
    return build.periods(period, compare, now, build.default_data_until(now.date()), start, end)


def demo_ga4(
    period: Ga4PeriodName,
    compare: CompareName,
    bucket: Bucket,
    language: str,
    exclude_no_landing: bool,
    now: datetime,
    start: date | None,
    end: date | None,
) -> Ga4:
    p = _periods(period, compare, now, start, end)
    build.check_bucket(bucket, p)
    f = Conditions(language, exclude_no_landing, now)
    return build.overview(
        p,
        bucket,
        now,  # デモは、いつも今取り込んだ形
        [name for name, _ in LANGUAGES],
        [_site(s, p.current, p.before, bucket, f) for s in SITES],
        _flow_rows(p.current, p.before, f, FLOW_SETS["channel"]),
        _flow_rows(p.current, p.before, f, FLOW_SETS["source_medium"]),
        [_site_shares(s, p.current, f) for s in SITES],
    )


# --- ページ・国・イベントの表 -------------------------------------------------------------------------


@dataclass(frozen=True)
class _Item:
    key: str
    weight: float  # 期間のセッション（閲覧ページは PV、イベントは回数）に占める割合
    pages: float | None  # セッションあたりの PV（ランディングページ・国だけ）
    seconds: float | None  # セッションあたりのエンゲージメント時間（秒）（ランディングページ・国だけ）


def _pages(site: DemoSite, kind: RowKind, f: Conditions) -> list[_Item]:
    """ランディングページ・閲覧ページ。上のページほど多い（1/順位）。"""
    pages = demo_pages(site.name)
    landing = kind == "landing"
    # 「ランディングページなしを除く」を外したランディングページは、ページを見ていないセッションの1行がある
    no_landing = landing and not f.exclude_no_landing
    with_page = 1 - NO_LANDING if no_landing else 1.0
    raw = [1 / (i + 1) for i in range(len(pages))]
    rng = random.Random(f"ga4:pages:{site.site_id}")
    items = [
        _Item(
            path,
            with_page * (1 - LANDING_OTHER) * w / sum(raw),
            rng.uniform(*PAGE_PAGES) if landing else None,
            rng.uniform(*PAGE_SECONDS) if landing else None,
        )
        for (_title, path), w in zip(pages, raw, strict=True)
    ]
    items.append(
        _Item(OTHER, with_page * LANDING_OTHER, PAGES_PER_SESSION if landing else None, ENGAGEMENT_SECONDS if landing else None)
    )
    if no_landing:
        items.append(_Item(NOT_SET, NO_LANDING, 0.0, 0.0))  # ページを見ていないので、PV も時間も無い
    return items


def _items(site: DemoSite, kind: RowKind, f: Conditions) -> list[_Item]:
    if kind in ("landing", "page"):
        return _pages(site, kind, f)
    if kind == "country":
        return [
            _Item(
                code,
                share,
                _jitter(f"ga4:country-pages:{site.site_id}:{code}", PAGES_PER_SESSION),
                _jitter(f"ga4:country-seconds:{site.site_id}:{code}", ENGAGEMENT_SECONDS),
            )
            for code, share in COUNTRIES
        ]
    return [_Item(name, per_session, None, None) for name, per_session in EVENTS]


def _counts(site: DemoSite, kind: RowKind, r: Range, f: Conditions) -> list[RowCount]:
    """サイト全体の表の行。"""
    return _split_rows(site, kind, r, f, _sessions(site, r, f) * (PAGES_PER_SESSION if kind == "page" else 1), "")


def _split_rows(site: DemoSite, kind: RowKind, r: Range, f: Conditions, base: float, seed: str) -> list[RowCount]:
    """base（期間のセッション・PV・回数）を、表の行に分ける。増え方は seed（流入の名前など）ごとに少しずつ違う。"""
    out = []
    for item in _items(site, kind, f):
        growth = random.Random(f"ga4:growth:{seed}:{site.site_id}:{item.key}:{r.start.isoformat()}").uniform(*GROWTH)
        value = base * item.weight * growth
        out.append(
            RowCount(
                site_id=site.site_id,
                key=item.key,
                value=round(value),
                page_views=round(value * item.pages) if item.pages is not None else None,
                engagement_seconds=round(value * item.seconds) if item.seconds is not None else None,
            )
        )
    return out


def demo_ga4_rows(
    kind: RowKind,
    site_id: int | None,
    period: Ga4PeriodName,
    compare: CompareName,
    language: str,
    exclude_no_landing: bool,
    now: datetime,
    start: date | None,
    end: date | None,
) -> Ga4Rows | None:
    """表の行。site_id が None なら全サイト。無いサイトは None。"""
    if site_id is None:
        sites = SITES
    elif site_id in SITE_BY_ID:
        sites = [SITE_BY_ID[site_id]]
    else:
        return None
    p = _periods(period, compare, now, start, end)
    f = Conditions(language, exclude_no_landing, now)
    before = p.before
    then = {s.site_id: _counts(s, kind, before, f) for s in sites} if before else {}
    result = build.rows(kind, [c for s in sites for c in _counts(s, kind, p.current, f)], then)
    if kind in build.TITLED:
        build.add_titles(result.rows, TITLES)
    return result


# --- 流入の行を押したときの中身 -----------------------------------------------------------------------


def demo_ga4_flow(
    kind: FlowKind,
    key: str,
    site_ids: list[int],
    period: Ga4PeriodName,
    compare: CompareName,
    bucket: Bucket,
    language: str,
    exclude_no_landing: bool,
    now: datetime,
    start: date | None,
    end: date | None,
) -> FlowItem | None:
    """チャネル・参照元/メディアの中身（サイトごとの推移と、そこから入ったランディングページ）。画面で選んだサイト（site_ids）
    だけで作る（表と同じサイトの数にするため）。期間に無い・無いサイトが入っていれば None。"""
    p = _periods(period, compare, now, start, end)
    build.check_bucket(bucket, p)
    sites = selected_sites(SITES, site_ids)
    if sites is None:
        return None
    f = Conditions(language, exclude_no_landing, now)
    fs = FLOW_SETS[kind]
    current, before = p.current, p.before
    counts = {s.site_id: _flows(s, current, f, fs).get(key, Ga4Counts()) for s in sites}
    then = {s.site_id: _flows(s, before, f, fs).get(key, Ga4Counts()) for s in sites} if before else {}
    series = [
        FlowSite(
            site_id=s.site_id,
            name=s.name,
            series=_flow_series(s, current, bucket, f, fs, key),
            compare_series=_flow_series(s, before, bucket, f, fs, key) if before else None,
        )
        for s in sites
    ]
    landing = [c for s in sites for c in _split_rows(s, "landing", current, f, counts[s.site_id].sessions, key)]
    landing_before = (
        {s.site_id: _split_rows(s, "landing", before, f, then[s.site_id].sessions, key) for s in sites} if before else {}
    )
    item = build.flow_item(bucket, series, counts, then, landing, landing_before)
    if item is not None:
        build.add_titles(item.landing, TITLES)
    return item
