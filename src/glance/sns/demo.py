"""SNS の画面のデモ用のダミーの投稿（sns_design.md §3、screen_design.md §6）。

数字の大きさと、SNS ごとに返る指標の違いは、2026-12-09 に Buffer の API で読んだ LogiShift の投稿に合わせた。
X はインプレッションとクリック、Threads は閲覧数と引用が返る。1投稿あたりの表示は数十で、いいね・返信・リポストはごく少ない。
投稿はサイトと日から決まり、同じ条件なら同じ投稿・数字になる。DB・Buffer・GA4・利用者のデータには触れない。
"""

import random
import re
from dataclasses import dataclass
from datetime import date, datetime, time

from glance.demo_data import TOPICS
from glance.jst import JST
from glance.periods import CompareName, PeriodName
from glance.sns.build import PostRow, SiteInfo, build_post_item, build_sns, default_data_until, inflow_range, resolve_periods
from glance.sns.schemas import InflowDay, Network, NetworkFilter, Sns, SnsPostItem


@dataclass(frozen=True)
class DemoSnsSite:
    info: SiteInfo
    networks: tuple[Network, ...]  # 組織の中の SNS（記事ごとに、どれにも1件ずつ送る）
    domain: str
    articles: float  # 平日の1日あたりの記事の本数（記事ごとに、組織のどの SNS にも1件ずつ送る）
    views: dict[Network, float]  # 1投稿あたりの表示の目安（数字が伸びきった後）
    reaction_rate: float  # 表示あたりのいいね
    click_rate: float  # X の表示あたりのクリック
    ga4: bool  # GA4 を連携しているか（記事への流入を数えられるか）


SITES = [
    # A は LogiShift に近い大きさ（記事が多く、1投稿の表示は数十）
    DemoSnsSite(SiteInfo(1, "デモサイト A"), ("x", "threads"), "demo-a.example", 10, {"x": 35, "threads": 60}, 0.005, 0.025, True),
    # B は記事が少なく、表示が多い
    DemoSnsSite(SiteInfo(2, "デモサイト B"), ("x", "threads"), "demo-b.example", 3, {"x": 240, "threads": 150}, 0.015, 0.02, True),
    # C は X だけで、GA4 を連携していない（記事への流入は「—」）
    DemoSnsSite(SiteInfo(3, "デモサイト C"), ("x",), "demo-c.example", 2, {"x": 90}, 0.01, 0.03, False),
]

WEEKEND = 0.35  # 土日の記事の本数（平日に対する割合）
FIRST_HOUR, LAST_HOUR = 7, 21  # 送る時刻（日本時間の時）の範囲
# 送ってからの日数ごとの伸び。送った日は伸びきった数の6割ほどで、4日ほどで伸びきる
GROWTH_START, GROWTH_PER_DAY = 0.6, 0.1
INFLOW_DECAY = 0.5  # 記事への流入の、1日ごとの減り方（送った日がいちばん多い）
INFLOW_PER_CLICK = 0.7  # X のクリックのうち、記事に着いてセッションになる割合
THREADS_INFLOW_RATE = 0.012  # Threads の表示あたりの、記事への流入
# いいねに対する返信・リポスト・引用の多さ
COMMENT_RATE, REPOST_RATE, QUOTE_RATE = 0.15, 0.2, 0.05

_SUMMARIES = [
    "{t}の導入が、中堅の企業にも広がっています。\n費用と効果の目安を、最新の事例からまとめました。",
    "{t}について、国の新しい方針が示されました。\n対象となる事業者と、始まる時期を整理します。",
    "{t}の市場は、前の年より伸びています。\n伸びている分野と、主な企業の動きを紹介します。",
    "{t}で人手不足に対応した事例です。\n作業の時間がどれだけ減ったかを、数字で紹介します。",
    "{t}の基本と、導入で気をつける点をまとめました。",
]

_ID = re.compile(r"(\d+)-(\d{8})-(\d+)-(x|threads)")


def _post_id(site_id: int, d: date, article: int, network: Network) -> str:
    return f"{site_id}-{d:%Y%m%d}-{article}-{network}"


def _inflow_days(seed: str, expected: float, sent: date, until: date) -> list[InflowDay]:
    """記事への流入の日ごとの数（数える日は本物と同じ inflow_range）。expected は、数える日が全部そろったときの合計の目安。"""
    rng = random.Random(f"{seed}:inflow")
    return [
        InflowDay(date=d, sessions=round(expected * (1 - INFLOW_DECAY) * INFLOW_DECAY**i * rng.uniform(0.6, 1.4)))
        for i, d in enumerate(inflow_range(sent, until).dates())
    ]


def _count(rng: random.Random, mean: float) -> int:
    """平均が mean になる回数。小数の分は、その確率で1つ足す（四捨五入だと、1投稿あたり1未満の数がいつも0になるため）。"""
    whole = int(mean)
    return whole + (1 if rng.random() < mean - whole else 0)


def _expected_inflow(network: Network, views: int, clicks: int | None) -> float:
    if network == "x":
        return (clicks or 0) * INFLOW_PER_CLICK
    return views * THREADS_INFLOW_RATE


def _day_posts(site: DemoSnsSite, d: date, until: date) -> list[PostRow]:
    """その日に送った投稿（記事ごとに、組織のどの SNS にも1件ずつ。本文は URL の UTM だけが違う）。"""
    rng = random.Random(f"sns:{site.info.site_id}:{d.isoformat()}")
    week = WEEKEND if d.weekday() >= 5 else 1.0
    # 同じ日の記事は、別々の話題（パスが重ならず、「同じ記事のもう片方の投稿」が別の記事を指さない）
    count = min(len(TOPICS), max(0, round(site.articles * week * rng.uniform(0.6, 1.4))))
    age = (until - d).days + 1  # 数字を最後に読んだ日（データのある最終日）に、送ってから何日たっているか
    growth = min(1.0, GROWTH_START + GROWTH_PER_DAY * age)
    rows = []
    for article, (topic, slug) in enumerate(rng.sample(TOPICS, count)):
        summary = rng.choice(_SUMMARIES).format(t=topic)
        path = f"/{d:%Y/%m/%d}/{slug}/"
        sent_at = datetime.combine(d, time(rng.randint(FIRST_HOUR, LAST_HOUR), rng.randint(0, 59)), JST)
        popularity = rng.lognormvariate(0, 0.6)  # 記事ごとの当たり外れ（どの SNS でも同じ向き）
        for network in site.networks:
            post_id = _post_id(site.info.site_id, d, article, network)
            prng = random.Random(post_id)
            views = round(site.views[network] * popularity * growth * prng.uniform(0.7, 1.3))
            react = views * site.reaction_rate
            clicks = _count(prng, views * site.click_rate * prng.uniform(0.3, 1.7)) if network == "x" else None
            inflow = None
            if site.ga4:
                expected = _expected_inflow(network, views, clicks)
                inflow = sum(day.sessions for day in _inflow_days(post_id, expected, d, until))
            tag = topic.replace(" ", "")
            rows.append(
                PostRow(
                    site_id=site.info.site_id,
                    id=post_id,
                    network=network,
                    sent_at=sent_at,
                    text=f"{summary}\n\nリンク: https://{site.domain}{path}?utm_source={network}&utm_medium=social\n\n#{tag} #物流",
                    path=path,
                    url=None,
                    views=views,
                    reactions=_count(prng, react * prng.uniform(0, 2)),
                    comments=_count(prng, react * COMMENT_RATE * prng.uniform(0, 2)),
                    reposts=_count(prng, react * REPOST_RATE * prng.uniform(0, 2)),
                    clicks=clicks,
                    quotes=_count(prng, react * QUOTE_RATE * prng.uniform(0, 2)) if network == "threads" else None,
                    inflow=inflow,
                )
            )
    return rows


def demo_sns(
    network: NetworkFilter,
    period: PeriodName,
    compare: CompareName,
    shift: int,
    now: datetime,
    start: date | None = None,
    end: date | None = None,
) -> Sns:
    until = default_data_until(now.astimezone(JST).date())
    current, previous = resolve_periods(period, compare, shift, until, start, end)
    days = current.dates() + (previous.dates() if previous else [])
    rows = [row for site in SITES for d in days for row in _day_posts(site, d, until)]
    return build_sns(network, [site.info for site in SITES], rows, current, previous, until)


def demo_sns_post(post_id: str, now: datetime) -> SnsPostItem | None:
    """投稿の中身。ID はデモの投稿の形（サイト-日-何本目-SNS）。合わなければ None。"""
    match = _ID.fullmatch(post_id)
    if match is None:
        return None
    site = next((s for s in SITES if s.info.site_id == int(match[1])), None)
    try:
        d = datetime.strptime(match[2], "%Y%m%d").date()
    except ValueError:
        return None
    until = default_data_until(now.astimezone(JST).date())
    if site is None or d > until:
        return None
    posts = _day_posts(site, d, until)
    row = next((p for p in posts if p.id == post_id), None)
    if row is None:
        return None
    inflow_daily = None
    if row.inflow is not None:
        expected = _expected_inflow(row.network, row.views, row.clicks)
        inflow_daily = _inflow_days(row.id, expected, d, until)
    return build_post_item(site.info, row, inflow_daily, posts)
