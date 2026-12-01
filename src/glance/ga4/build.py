"""GA4 の画面の応答の組み立て（本物とデモ demo.py で共通。technical_design.md §6.7）。

本物とデモで違うのは、数をどこから取るか（取り込んだ表か、ダミーか）だけ。言語のフィルターの当て方・区切り・合計・並べ方・
件数の切り方は、ここで決める（glance/CLAUDE.md「コードの書き方」）。
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta

from glance.ga4.schemas import (
    HOURLY_DAYS,
    OTHER,
    FlowItem,
    FlowRow,
    FlowSite,
    Ga4,
    Ga4Row,
    Ga4Rows,
    Ga4Site,
    Ga4Counts,
    SiteCounts,
    RowKind,
    Share,
    SiteShares,
)
from glance.jst import JST
from glance.periods import CompareName, PeriodError, PeriodName, Range, resolve_compare, resolve_period
from glance.report import TOP, Bucket, Span

JAPANESE = "Japanese"  # GA4 の言語（language）の、日本語の値
HOURS_PER_DAY = 24


def language_matches(choice: str, language: str) -> bool:
    """言語のフィルター（画面全体）に当たるか。

    choice は all（すべて）・japanese（日本語）・not_japanese（日本語以外）か、GA4 の言語の名前（English など。その言語だけ）。
    """
    if choice == "all":
        return True
    if choice == "japanese":
        return language == JAPANESE
    if choice == "not_japanese":
        return language != JAPANESE
    return language == choice


def ranges(
    period: PeriodName, compare: CompareName, data_until: date, start: date | None, end: date | None
) -> tuple[Range, Range | None]:
    """期間と比べる期間（SEO と同じ解釈。glance/periods.py）。"""
    current = resolve_period(period, data_until, start, end)
    return current, resolve_compare(compare, period, current)


def default_data_until(today: date) -> date:
    """数字がある最終日の既定（前日。今日は途中なので、期間には入れない）。デモはいつもこれ。"""
    return today - timedelta(days=1)


def data_until(latest: date | None, today: date) -> date | None:
    """取り込んだ数字がある最終日（今日の数字は途中なので、昨日まで）。まだ何も無ければ None。"""
    return None if latest is None else min(latest, default_data_until(today))


def hourly_from(data_until: date) -> date:
    """1時間ごとの数字がある最初の日（1時間ごとの表は、直近 HOURLY_DAYS 日だけ持つ）。"""
    return data_until - timedelta(days=HOURLY_DAYS - 1)


def check_bucket(bucket: Bucket, data_until: date, current: Range, before: Range | None) -> None:
    """1時間ごとは、期間も比べる期間も hourly_from から後のときだけ。"""
    if bucket == "day":
        return
    earliest = hourly_from(data_until)
    if current.start < earliest or (before is not None and before.start < earliest):
        raise PeriodError(f"1時間ごとは、比べる期間も含めて直近{HOURLY_DAYS}日の中で選んでください")


def bucket_starts(r: Range, bucket: Bucket) -> list[datetime]:
    """期間の区切りの始まり（日本時間）。"""
    if bucket == "day":
        return [datetime.combine(d, time(), JST) for d in r.dates()]
    return [datetime.combine(d, time(hour), JST) for d in r.dates() for hour in range(HOURS_PER_DAY)]


def overview(
    current: Range,
    before: Range | None,
    bucket: Bucket,
    data_until: date | None,
    today: date,
    languages: list[str],
    sites: list[Ga4Site],
    channels: list[FlowRow],
    source_medium: list[FlowRow],
    shares: list[SiteShares],
) -> Ga4:
    return Ga4(
        period=Span.of(current),
        compare=Span.of(before) if before else None,
        bucket=bucket,
        data_until=data_until,
        hourly_from=hourly_from(data_until or default_data_until(today)),
        languages=languages,
        sites=sites,
        channels=channels,
        source_medium=source_medium,
        shares=shares,
    )


# --- 流入の表（チャネル・参照元/メディア）---------------------------------------------------------------


def add_counts(into: Ga4Counts, more: Ga4Counts) -> None:
    into.sessions += more.sessions
    into.page_views += more.page_views
    into.engagement_seconds += more.engagement_seconds


def _sum_counts(items: Iterable[Ga4Counts]) -> Ga4Counts:
    total = Ga4Counts()
    for c in items:
        add_counts(total, c)
    return total


def flow_rows(
    site_ids: list[int],
    now: Mapping[int, Mapping[str, Ga4Counts]],
    before: Mapping[int, Mapping[str, Ga4Counts]] | None,
) -> list[FlowRow]:
    """チャネル・参照元/メディア × サイトの表。行は、サイトごとのセッションの多い順に TOP 件までを合わせたもので、
    全サイトのセッションの多い順に並べる。合計と「前と比べて」は返さず、画面が選んだサイトの数を足して出す
    （2026-11-30 利用者の依頼で、表をカードの選択と連動させた。初めは全サイトの合計の上位 TOP 件で、小さいサイトだけを選ぶと行が欠けた）。
    サイトは site_ids の並び。now・before は、サイトごとの、行の名前ごとの数。"""
    keys = dict.fromkeys(
        key
        for sid in site_ids
        for key, _ in sorted(now.get(sid, {}).items(), key=lambda item: (-item[1].sessions, item[0]))[:TOP]
    )
    rows = [
        FlowRow(
            key=key,
            sites=[
                SiteCounts(
                    site_id=sid,
                    **now.get(sid, {}).get(key, Ga4Counts()).model_dump(),
                    compare=before.get(sid, {}).get(key, Ga4Counts()) if before is not None else None,
                )
                for sid in site_ids
            ],
        )
        for key in keys
    ]
    return sorted(rows, key=lambda r: (-sum(s.sessions for s in r.sites), r.key))


# --- 割合の帯 ----------------------------------------------------------------------------------


def _shares(counts: Mapping[str, int]) -> list[Share]:
    return [Share(key=k, sessions=n) for k, n in sorted(counts.items(), key=lambda x: (-x[1], x[0])) if n > 0]


def site_shares(site_id: int, device: Mapping[str, int], new_vs_returning: Mapping[str, int]) -> SiteShares:
    """デバイス・新規/リピーターの、多い順の全部。"""
    return SiteShares(site_id=site_id, device=_shares(device), new_vs_returning=_shares(new_vs_returning))


# --- ページ・国・イベントの表 -------------------------------------------------------------------------


@dataclass
class RowCount:
    """1つのサイト×行の、期間の数（Ga4Row の値と同じ意味）。key が OTHER の数は、表の最後の1行に足す。"""

    site_id: int
    key: str
    title: str | None
    value: int
    page_views: int | None
    engagement_seconds: int | None


def _plus(a: int | None, b: int | None) -> int | None:
    return None if a is None or b is None else a + b


def rows(kind: RowKind, counts: Iterable[RowCount], before: Mapping[tuple[int, str], int] | None) -> Ga4Rows:
    """多い順に TOP 件と、OTHER の1行（どのサイトの分も足す）。before は比べる期間の（サイト, key）ごとの値。"""
    listed: list[RowCount] = []
    other: RowCount | None = None
    for c in counts:
        if c.key != OTHER:
            listed.append(c)
        elif other is None:
            other = RowCount(c.site_id, OTHER, None, c.value, c.page_views, c.engagement_seconds)
        else:
            other.value += c.value
            other.page_views = _plus(other.page_views, c.page_views)
            other.engagement_seconds = _plus(other.engagement_seconds, c.engagement_seconds)
    top = sorted((c for c in listed if c.value > 0), key=lambda c: (-c.value, c.site_id, c.key))[:TOP]
    out = [
        Ga4Row(
            site_id=c.site_id,
            key=c.key,
            title=c.title,
            value=c.value,
            compare_value=before.get((c.site_id, c.key), 0) if before is not None else None,
            page_views=c.page_views,
            engagement_seconds=c.engagement_seconds,
        )
        for c in top
    ]
    if other is not None and other.value > 0:
        out.append(
            Ga4Row(
                site_id=None,
                key=OTHER,
                title=None,
                value=other.value,
                compare_value=sum(n for (_, key), n in before.items() if key == OTHER) if before is not None else None,
                page_views=other.page_views,
                engagement_seconds=other.engagement_seconds,
            )
        )
    return Ga4Rows(kind=kind, rows=out)



# --- 流入の行を押したときの中身 -----------------------------------------------------------------------


def flow_item(
    bucket: Bucket,
    sites: list[FlowSite],
    now: Iterable[Ga4Counts],
    before: Iterable[Ga4Counts] | None,
    landing: Iterable[RowCount],
    landing_before: Mapping[tuple[int, str], int] | None,
) -> FlowItem | None:
    """チャネル・参照元/メディアの中身。now・before はサイトごとの期間の数。期間にセッションが無ければ None。"""
    totals = _sum_counts(now)
    if totals.sessions == 0:
        return None
    return FlowItem(
        bucket=bucket,
        totals=totals,
        compare_totals=_sum_counts(before) if before is not None else None,
        sites=sites,
        landing=rows("landing", landing, landing_before).rows,
    )
