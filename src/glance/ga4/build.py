"""GA4 の画面の応答の組み立て（本物とデモ demo.py で共通。technical_design.md §6.7）。

本物とデモで違うのは、数をどこから取るか（取り込んだ表か、ダミーか）だけ。言語のフィルターの当て方・区切り・合計・並べ方・
件数の切り方・「前と比べて」を出すかは、ここで決める（glance/CLAUDE.md「コードの書き方」）。

比べる期間の数（before）は、比べられるサイトの分だけを受ける（比べないときは空）。本物は、比べる期間の初日より前から
取り込んだ数字があるサイトだけを比べる（GA4 は初めに3ヶ月前の月初からしか取らないので、前年と比べると、しばらくは
0 と比べて全部「新しい」と出ていた。2026-12-01 のレビュー）。比べられないサイトの「前と比べて」は None にする。
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from datetime import date, datetime, timedelta

from glance.ga4.schemas import (
    FlowItem,
    Ga4PeriodName,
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
from glance.ga4_data import NOT_SET, OTHER, hourly_first_day
from glance.jst import HOURS_PER_DAY, day_start
from glance.periods import CompareName, Range, resolve_compare, resolve_period, shift_range
from glance.report import TOP, Bucket, Span

JAPANESE = "Japanese"  # GA4 の言語（language）の、日本語の値
TITLED: tuple[RowKind, ...] = ("landing", "page")  # ページのタイトルを付ける表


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


def default_data_until(today: date) -> date:
    """前日（丸1日の数字がある最終日の既定。今日は途中なので入れない）。今日のほかの期間は、ここまでで決める。デモの数字はいつもここまで。"""
    return today - timedelta(days=1)


@dataclass(frozen=True)
class Periods:
    """画面の期間（SEO と同じ解釈。glance/periods.py）。"""

    now: datetime  # 日本時間
    data_until: date | None  # 丸1日の数字がある最終日（今日は途中なので昨日まで）。まだ何も無ければ None
    current: Range
    before: Range | None  # 比べる期間（比べないときは None）

    @property
    def today(self) -> date:
        return self.now.date()

    @property
    def ranges(self) -> list[Range]:
        """期間と比べる期間。"""
        return [self.current, *([self.before] if self.before else [])]


def periods(
    period: Ga4PeriodName,
    compare: CompareName,
    shift: int,
    now: datetime,
    latest: date | None,
    start: date | None,
    end: date | None,
) -> Periods:
    """今日は、今日（途中）の1日。ほかの期間は、取り込みが遅れていても昨日までで決める（過去7日・過去28日は前日まで。
    2026-12-01 利用者の決定。まだ取り込んでいない日は、取り込みが終わるまで 0 で出る）。shift は ‹ › で動かした数。

    初めは、取り込んだ数字がある最終日までで決めていた。取り込みが2日以上遅れると、過去7日の比べる期間が1時間ごとの数字の
    ある日（昨日までの HOURLY_DAYS 日と今日）をはみ出し、初めの画面（1時間ごと）がエラーになった（2026-12-03 利用者の決定）。
    latest は、取り込んだ数字がある最終日（デモは default_data_until）。data_until（取り込み済みか・指定の期間の入力の上限）だけに使う。"""
    today = now.date()
    yesterday = default_data_until(today)
    if period == "today":
        base = Range(today, today)
    elif period == "yesterday":
        base = Range(yesterday, yesterday)
    else:
        base = resolve_period(period, yesterday, start, end)
    current = shift_range(period, base, shift, yesterday)
    until = None if latest is None else min(latest, yesterday)
    return Periods(now, until, current, resolve_compare(compare, period, current))


def bucket_for(bucket: Bucket, p: Periods) -> Bucket:
    """出す区切り。1時間ごとは、期間も比べる期間も、1時間ごとの数字がある日（昨日までの HOURLY_DAYS 日と今日）の中のときだけ。
    外れたら日ごとで返す（‹ で前に動かしたときなど。応答の bucket で画面に伝える。2026-12-03 利用者の決定。
    初めは 400 にしていて、取り込みが遅れたときの初めの画面がエラーになった）。"""
    if bucket == "hour" and any(r.start < hourly_first_day(p.today) for r in p.ranges):
        return "day"
    return bucket


def bucket_starts(r: Range, bucket: Bucket, now: datetime) -> list[datetime]:
    """期間の区切りの始まり（日本時間）。今（now）より後に始まる区切りは入れない（今日のまだ来ていない時間を 0 で出さない）。"""
    if bucket == "day":
        starts = [day_start(d) for d in r.dates()]
    else:
        starts = [day_start(d) + timedelta(hours=hour) for d in r.dates() for hour in range(HOURS_PER_DAY)]
    return [at for at in starts if at <= now]


def overview(
    p: Periods,
    bucket: Bucket,
    languages: list[str],
    sites: list[Ga4Site],
    channels: list[FlowRow],
    source_medium: list[FlowRow],
    shares: list[SiteShares],
) -> Ga4:
    return Ga4(
        period=Span.of(p.current),
        compare=Span.of(p.before) if p.before else None,
        bucket=bucket,
        data_until=p.data_until,
        hourly_from=hourly_first_day(p.today),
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


def sum_counts(items: Iterable[Ga4Counts]) -> Ga4Counts:
    total = Ga4Counts()
    for c in items:
        add_counts(total, c)
    return total


def flow_rows(
    site_ids: list[int],
    now: Mapping[int, Mapping[str, Ga4Counts]],
    before: Mapping[int, Mapping[str, Ga4Counts]],
) -> list[FlowRow]:
    """チャネル・参照元/メディア × サイトの表。行は、サイトごとのセッションの多い順に TOP 件までを合わせたもので、
    全サイトのセッションの多い順に並べる。合計と「前と比べて」は返さず、画面が選んだサイトの数を足して出す
    （2026-11-30 利用者の依頼で、表をカードの選択と連動させた。初めは全サイトの合計の上位 TOP 件で、小さいサイトだけを選ぶと行が欠けた）。
    サイトは site_ids の並び。now・before は、サイトごとの、行の名前ごとの数（before は比べられるサイトだけ）。"""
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
                    compare=before[sid].get(key, Ga4Counts()) if sid in before else None,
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
    value: int
    page_views: int | None
    engagement_seconds: int | None


def _plus(a: int | None, b: int | None) -> int | None:
    return None if a is None or b is None else a + b


def by_site(site_ids: Iterable[int], counts: Iterable[RowCount]) -> dict[int, list[RowCount]]:
    """行を、サイトごとに分ける（site_ids のどのサイトも入れる。行が無ければ空）。"""
    result: dict[int, list[RowCount]] = {sid: [] for sid in site_ids}
    for c in counts:
        result[c.site_id].append(c)
    return result


def rows(kind: RowKind, counts: Iterable[RowCount], before: Mapping[int, Iterable[RowCount]]) -> Ga4Rows:
    """多い順に TOP 件と、OTHER の1行（どのサイトの分も足す）。before は比べる期間の、比べられるサイトごとの数。
    タイトルは付けない（上位に絞ってから add_titles で付ける。全部のパスで引くと、長い期間で重く、引けないこともあった）。"""
    then = {(sid, c.key): c.value for sid, cs in before.items() for c in cs}
    listed: list[RowCount] = []
    other: RowCount | None = None
    other_sites: set[int] = set()  # OTHER の行に足したサイト
    for c in counts:
        if c.key != OTHER:
            listed.append(c)
            continue
        other_sites.add(c.site_id)
        if other is None:
            other = RowCount(c.site_id, OTHER, c.value, c.page_views, c.engagement_seconds)
        else:
            other.value += c.value
            other.page_views = _plus(other.page_views, c.page_views)
            other.engagement_seconds = _plus(other.engagement_seconds, c.engagement_seconds)
    top = sorted((c for c in listed if c.value > 0), key=lambda c: (-c.value, c.site_id, c.key))[:TOP]
    out = [
        Ga4Row(
            site_id=c.site_id,
            key=c.key,
            title=None,
            value=c.value,
            compare_value=then.get((c.site_id, c.key), 0) if c.site_id in before else None,
            page_views=c.page_views,
            engagement_seconds=c.engagement_seconds,
        )
        for c in top
    ]
    if other is not None and other.value > 0:
        compared = all(sid in before for sid in other_sites)
        out.append(
            Ga4Row(
                site_id=None,
                key=OTHER,
                title=None,
                value=other.value,
                compare_value=sum(n for (_, key), n in then.items() if key == OTHER) if compared else None,
                page_views=other.page_views,
                engagement_seconds=other.engagement_seconds,
            )
        )
    return Ga4Rows(kind=kind, rows=out)


def title_paths(rows: Iterable[Ga4Row]) -> set[str]:
    """タイトルを引くパス（OTHER・ランディングページなしの行は除く）。"""
    return {r.key for r in rows if r.site_id is not None and r.key != NOT_SET}


def add_titles(rows: Iterable[Ga4Row], titles: Mapping[tuple[int, str], str]) -> None:
    """行にページのタイトルを付ける。titles は（サイト, パス）ごとのタイトル（無いパスは None のまま。画面はパスを出す）。"""
    for r in rows:
        if r.site_id is not None:
            r.title = titles.get((r.site_id, r.key))


# --- 流入の行を押したときの中身 -----------------------------------------------------------------------


def sum_rows(counts: Iterable[RowCount]) -> Ga4Counts:
    """ランディングページの行（RowCount）の、数の合計。"""
    return sum_counts(
        Ga4Counts(sessions=c.value, page_views=c.page_views or 0, engagement_seconds=c.engagement_seconds or 0) for c in counts
    )


def flow_item(
    bucket: Bucket,
    sites: list[FlowSite],
    now: Mapping[int, Ga4Counts],
    before: Mapping[int, Ga4Counts],
    landing: Iterable[RowCount],
    landing_before: Mapping[int, Iterable[RowCount]],
) -> FlowItem | None:
    """チャネル・参照元/メディアの中身。now・before はサイトごとの期間の数（before は比べられるサイトだけ）。
    比べる期間の合計は、選んだどのサイトも比べられるときだけ出す。期間にセッションが無ければ None。"""
    totals = sum_counts(now.values())
    if totals.sessions == 0:
        return None
    return FlowItem(
        bucket=bucket,
        totals=totals,
        compare_totals=sum_counts(before.values()) if all(s.site_id in before for s in sites) else None,
        sites=sites,
        landing=rows("landing", landing, landing_before).rows,
    )
