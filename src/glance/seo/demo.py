"""SEO の画面のデモ用のダミーの数字（screen_design.md §6・§7、technical_design.md §6.3）。

応答の形（glance/seo/schemas.py）は、本物の GET /api/seo（glance/seo/service.py）と同じ。数字はサイト・日付・期間から決まり、
同じ条件なら同じ数字になる。DB・Google・Bing・利用者のデータには触れない。
"""

import random
from dataclasses import dataclass
from datetime import date
from typing import Any

from glance.demo_data import TOPICS, demo_pages
from glance.periods import CompareName, PeriodName, Range, resolve_compare, resolve_period, shift_range
from glance.report import TOP, Span
from glance.seo.periods import Engine, Surface, default_data_until
from glance.seo.schemas import (
    CrawlDay,
    IndexDay,
    Seo,
    SeoDay,
    SeoDiscover,
    SeoIndex,
    SeoPage,
    SeoQuery,
    SeoSite,
    SeoTotals,
)


@dataclass(frozen=True)
class DemoSite:
    site_id: int
    name: str
    impressions: int  # Google の1日あたりの表示回数の目安
    ctr: float
    position: float
    indexed: int  # Bing のインデックス数の目安
    sitemap: int  # サイトマップの URL 数
    shown: float  # サイトマップのうち、28日間に検索に出るページの割合の目安（Google）
    discover: float  # Discover に出た日の表示回数の、検索に対する割合の目安（0 なら Discover に出ない）


SITES = [
    # Bing のインデックス数は、日がたつほど増える（2026年の終わりに約1.26倍）。サイトマップの URL より少なくなるようにする
    DemoSite(1, "デモサイト A", 11000, 0.026, 11.8, 2600, 3400, 0.82, 0.5),
    DemoSite(2, "デモサイト B", 3000, 0.024, 17.9, 800, 1100, 0.64, 0.3),
    DemoSite(3, "デモサイト C", 1500, 0.017, 20.4, 900, 1400, 0.47, 0),
    DemoSite(4, "デモサイト D", 450, 0.018, 24.8, 250, 420, 0.31, 0),
    DemoSite(5, "デモサイト E", 1300, 0.036, 11.5, 2000, 2600, 0.76, 0.2),
]

BING_SCALE = 0.09  # Bing の表示回数は Google のおよそ1割
# Discover は、出ない日が多く、たまに急に増える（日の割合と、急に増えた日の倍率）
DISCOVER_SHOWN_DAYS = 0.5
DISCOVER_SPIKE_DAYS = 0.08
DISCOVER_SPIKE = 6
DISCOVER_CTR = 0.06
DISCOVER_PAGES = 12  # 期間中に Discover に出るページの数

_QUERY_FORMS = ["{t} とは", "{t}", "{t} 比較", "{t} メリット", "{t} 費用", "{t} 事例", "{t} 課題"]

def _discover_day(site: DemoSite, d: date) -> SeoDay:
    rng = random.Random(f"{site.site_id}:discover:{d.isoformat()}")
    luck = rng.random()
    scale = DISCOVER_SPIKE if luck < DISCOVER_SPIKE_DAYS else 1 if luck < DISCOVER_SHOWN_DAYS else 0
    impressions = round(site.impressions * site.discover * scale * rng.uniform(0.3, 1.2))
    return SeoDay(date=d, clicks=round(impressions * DISCOVER_CTR * rng.uniform(0.7, 1.3)), impressions=impressions, position=None)


def _daily(site: DemoSite, engine: Engine, d: date) -> SeoDay:
    rng = random.Random(f"{site.site_id}:{engine}:{d.isoformat()}")
    weekday = d.weekday()
    if engine == "google":
        week = 0.75 if weekday >= 5 else 1.0
        scale = 1.0
    else:
        week = 0.65 if weekday in (4, 5) else 1.0  # Bing は金・土が低い
        scale = BING_SCALE
    trend = 1 + 0.0012 * (d - date(2026, 1, 1)).days
    impressions = round(site.impressions * scale * week * trend * rng.uniform(0.85, 1.15))
    ctr = site.ctr * (1.1 if engine == "bing" else 1.0) * rng.uniform(0.85, 1.15)
    return SeoDay(
        date=d,
        clicks=round(impressions * ctr),
        impressions=impressions,
        position=round(site.position * rng.uniform(0.93, 1.07), 1) if engine == "google" else None,
    )


def _totals(daily: list[SeoDay], surface: Surface) -> SeoTotals:
    clicks = sum(r.clicks for r in daily)
    impressions = sum(r.impressions for r in daily)
    position = None
    if surface == "google" and impressions:
        # 掲載順位は表示回数の重みつき平均（database_design.md §6）
        position = round(sum((r.position or 0) * r.impressions for r in daily) / impressions, 1)
    return SeoTotals(clicks=clicks, impressions=impressions, position=position)


@dataclass(frozen=True)
class _Item:
    key: str  # クエリか、ページのパス
    title: str | None
    clicks: int
    impressions: int
    position: float | None


def _items(site: DemoSite, surface: Surface, kind: str, r: Range, total_clicks: int) -> list[_Item]:
    """クエリかページの一覧（クリックの多い順）。数字は期間ごとの揺れを入れて、比べる期間との差が自然に出るようにする。"""
    base_rng = random.Random(f"{site.site_id}:{kind}")
    if kind == "query":
        names = [form.format(t=t) for t, _ in TOPICS for form in _QUERY_FORMS]
    else:
        names = [f"{title}\t{path}" for title, path in demo_pages(site.name)]
    base_rng.shuffle(names)
    names = names[:DISCOVER_PAGES if surface == "discover" else 140]
    # クエリの表は、伏せられたクエリなどを含まないので、サイト全体より小さい。Discover の合計は、ページを足したもの
    share = 0.55 if kind == "query" else 1.0 if surface == "discover" else 0.9
    weights = [1 / (i + 1) ** 0.9 for i in range(len(names))]
    scale = total_clicks * share / sum(weights)
    items = []
    for i, name in enumerate(names):
        rng = random.Random(f"{site.site_id}:{surface}:{kind}:{name}:{r.start}:{r.end}")
        clicks = round(weights[i] * scale * rng.uniform(0.6, 1.4))
        ctr = max(0.005, 0.12 / (1 + i * 0.08)) * rng.uniform(0.8, 1.2)
        impressions = max(clicks, round(clicks / ctr)) if clicks else rng.randint(5, 80)
        position: float | None
        if surface == "discover":
            if not clicks:
                continue
            position = None
        elif surface == "google":
            position = round(min(60.0, 1.5 + i * 0.35 * rng.uniform(0.7, 1.3)), 1)
        else:
            position = round(min(40.0, 2 + i * 0.3), 1)
        if kind == "query":
            items.append(_Item(name, None, clicks, impressions, position))
        else:
            title, path = name.split("\t")
            items.append(_Item(path, title, clicks, impressions, position))
    items.sort(key=lambda x: x.clicks, reverse=True)
    return items


def _ranking(
    site: DemoSite, surface: Surface, kind: str, current: Range, previous: Range | None,
    totals: SeoTotals, compare_totals: SeoTotals | None,
) -> list[SeoQuery | SeoPage]:
    """上位100件と、比べる期間のクリック（比べる期間に無いものは 0。本物と同じ）。"""
    before = None
    if previous is not None and compare_totals is not None:
        before = {item.key: item.clicks for item in _items(site, surface, kind, previous, compare_totals.clicks)}
    result: list[SeoQuery | SeoPage] = []
    for item in _items(site, surface, kind, current, totals.clicks)[:TOP]:
        metrics: dict[str, Any] = {
            "clicks": item.clicks,
            "impressions": item.impressions,
            "position": item.position,
            "compare_clicks": before.get(item.key, 0) if before is not None else None,
        }
        result.append(
            SeoQuery(query=item.key, **metrics) if kind == "query" else SeoPage(title=item.title, path=item.key, **metrics)
        )
    return result


def _discover(site: DemoSite, current: Range, previous: Range | None) -> SeoDiscover:
    daily = [_discover_day(site, d) for d in current.dates()]
    totals = _totals(daily, "discover")
    compare_daily = [_discover_day(site, d) for d in previous.dates()] if previous else None
    compare_totals = _totals(compare_daily, "discover") if compare_daily is not None else None
    return SeoDiscover(
        totals=totals,
        compare_totals=compare_totals,
        daily=daily,
        compare_daily=compare_daily,
        pages=_ranking(site, "discover", "page", current, previous, totals, compare_totals),
    )


def _crawl(site: DemoSite, r: Range) -> list[CrawlDay]:
    rows = []
    for d in r.dates():
        rng = random.Random(f"{site.site_id}:crawl:{d.isoformat()}")
        growth = 1 + 0.0008 * (d - date(2026, 1, 1)).days
        rows.append(
            CrawlDay(
                date=d,
                crawled=round(site.indexed * 0.15 * rng.uniform(0.5, 1.5)),
                # インデックス数はその日の在庫（足してはいけない）
                indexed=round(site.indexed * growth * rng.uniform(0.98, 1.02)),
                errors=rng.choice([0, 0, 0, 1, 1, 2, 3, 5]),
            )
        )
    return rows


def _index(site: DemoSite, engine: Engine, r: Range, until: date) -> SeoIndex:
    if engine == "bing":
        # Bing のインデックス数は、クロールの数字の期間の最後の日の値（_crawl と同じ数字）
        indexed = _crawl(site, Range(r.end, r.end))[0].indexed
        return SeoIndex(sitemap_urls=site.sitemap, sitemap_checked_at=until, indexed=indexed, pages_shown=None, daily=None)
    # 期間が長いほど、1回でも検索に出るページは多い。日ごとは、その日に出たページ数
    share = min(0.98, site.shown * (r.days / 28) ** 0.25)
    shown = round(site.sitemap * share)
    daily = []
    for d in r.dates():
        rng = random.Random(f"{site.site_id}:index:{d.isoformat()}")
        week = 0.8 if d.weekday() >= 5 else 1.0
        daily.append(IndexDay(date=d, pages=round(site.sitemap * site.shown * 0.45 * week * rng.uniform(0.9, 1.1))))
    return SeoIndex(
        sitemap_urls=site.sitemap,
        sitemap_checked_at=until,
        indexed=shown,
        pages_shown=shown + round(site.sitemap * 0.02),  # サイトマップに無いのに出たページも少しある
        daily=daily,
    )


def demo_seo(
    engine: Engine,
    period: PeriodName,
    compare: CompareName,
    shift: int,
    today: date,
    start: date | None = None,
    end: date | None = None,
) -> Seo:
    until = default_data_until(engine, today)
    current = shift_range(period, resolve_period(period, until, start, end), shift, until)
    previous = resolve_compare(compare, period, current)
    sites = []
    for site in SITES:
        daily = [_daily(site, engine, d) for d in current.dates()]
        totals = _totals(daily, engine)
        compare_daily = [_daily(site, engine, d) for d in previous.dates()] if previous else None
        compare_totals = _totals(compare_daily, engine) if compare_daily is not None else None
        sites.append(
            SeoSite(
                site_id=site.site_id,
                name=site.name,
                totals=totals,
                compare_totals=compare_totals,
                daily=daily,
                compare_daily=compare_daily,
                # Bing のクエリは今は取らない（data_sources.md §4）
                queries=_ranking(site, engine, "query", current, previous, totals, compare_totals) if engine == "google" else [],
                pages=_ranking(site, engine, "page", current, previous, totals, compare_totals),
                crawl=_crawl(site, current) if engine == "bing" else None,
                index=_index(site, engine, current, until),
                discover=_discover(site, current, previous) if engine == "google" else None,
            )
        )
    return Seo(
        engine=engine,
        period=Span.of(current),
        compare=Span.of(previous) if previous else None,
        data_until=until,
        sites=sites,
    )
