"""SNS の画面の応答の組み立て（本物とデモで共通。sns_design.md §3・§7）。

本物とデモで違うのは、投稿（PostRow）をどこから持ってくるかだけ。期間で切る・合計・日ごと・並べ方・件数の切り方はここで行う。
"""

from dataclasses import dataclass
from datetime import date, timedelta

from glance.jst import JST
from glance.periods import CompareName, PeriodName, Range, resolve_compare, resolve_period, shift_range
from glance.report import TOP, Span
from glance.sns.schemas import (
    InflowDay,
    Network,
    NetworkFilter,
    Sns,
    SnsDay,
    SnsPost,
    SnsPostItem,
    SnsSite,
    SnsTotals,
)
from glance.sync.buffer import FETCH_DAYS

# 投稿の URL の utm_medium（LogiShift の automation/sns/buffer_client.py が付ける）。GA4 の流入は、この medium と、
# 投稿の SNS の utm_source（x・threads）で数える（sns_design.md §5）
UTM_MEDIUM = "social"


@dataclass(frozen=True)
class SiteInfo:
    """Buffer を連携したサイト。"""

    site_id: int
    name: str


class PostRow(SnsPost):
    """1件の投稿と、今の数字（投稿ごとに最新の値だけを持つ）。API の応答の投稿（SnsPost）に、どのサイトの投稿かを足したもの。
    応答では SnsPost として返す（site_id は出さない。応答の型が SnsPost なので、pydantic が SnsPost の項目だけを書き出す）。"""

    site_id: int

    @property
    def sent_date(self) -> date:
        return self.sent_at.astimezone(JST).date()


def default_data_until(today: date) -> date:
    """数字がある最終日。Buffer は数字を1日1回読むので、前日まで（本物とデモで共通。sns_design.md §6）。"""
    return today - timedelta(days=1)


def resolve_periods(
    period: PeriodName, compare: CompareName, shift: int, until: date, start: date | None, end: date | None
) -> tuple[Range, Range | None]:
    """画面の期間と比べる期間（SEO と同じ選び方。glance/periods.py）。"""
    current = shift_range(period, resolve_period(period, until, start, end), shift, until)
    return current, resolve_compare(compare, period, current)


def inflow_range(sent: date, until: date) -> Range:
    """記事への流入を数える日（投稿の日から、Buffer の数字を読み直すのと同じ FETCH_DAYS 日。データのある最終日まで）。"""
    return Range(sent, min(sent + timedelta(days=FETCH_DAYS - 1), until))


def _shown(network: NetworkFilter, row_network: Network) -> bool:
    return network == "all" or network == row_network


def _totals(rows: list[PostRow]) -> SnsTotals:
    counted = [r.inflow for r in rows if r.inflow is not None]
    return SnsTotals(
        posts=len(rows),
        views=sum(r.views for r in rows),
        reactions=sum(r.reactions for r in rows),
        comments=sum(r.comments for r in rows),
        inflow=sum(counted) if counted else None,
    )


def _daily(rows: list[PostRow], r: Range) -> list[SnsDay]:
    by_day: dict[date, list[PostRow]] = {d: [] for d in r.dates()}
    for row in rows:
        by_day[row.sent_date].append(row)
    return [SnsDay(date=d, **_totals(day_rows).model_dump()) for d, day_rows in by_day.items()]


def _within(rows: list[PostRow], r: Range) -> list[PostRow]:
    return [row for row in rows if r.start <= row.sent_date <= r.end]


def build_sns(
    network: NetworkFilter,
    sites: list[SiteInfo],
    rows: list[PostRow],
    current: Range,
    previous: Range | None,
    until: date | None,
) -> Sns:
    """rows は、期間と比べる期間に送った、全サイトの投稿（ほかの日の投稿が混ざっていてもよい）。
    サイトは、SNS の絞り込みに関係なく、連携したサイトを全部出す（その SNS の投稿の無いサイトは 0。絞り込みで外すと、
    紐づけた直後のサイトも外れ、画面が「連携しているサイトがありません」と出してしまうため。2026-12-09 のレビューの対応）。"""
    result = []
    for site in sites:
        mine = [r for r in rows if r.site_id == site.site_id and _shown(network, r.network)]
        now = _within(mine, current)
        before = _within(mine, previous) if previous else None
        posts: list[SnsPost] = [r for r in sorted(now, key=lambda r: (r.views, r.sent_at), reverse=True)[:TOP]]
        result.append(
            SnsSite(
                site_id=site.site_id,
                name=site.name,
                totals=_totals(now),
                compare_totals=_totals(before) if before is not None else None,
                daily=_daily(now, current),
                compare_daily=_daily(before, previous) if before is not None and previous else None,
                posts=posts,
            )
        )
    return Sns(
        network=network,
        period=Span.of(current),
        compare=Span.of(previous) if previous else None,
        data_until=until,
        sites=result,
    )


def build_post_item(site: SiteInfo, row: PostRow, inflow_daily: list[InflowDay] | None, site_rows: list[PostRow]) -> SnsPostItem:
    """site_rows は、同じサイトの、その投稿の前後に送った投稿（同じ記事のもう片方の SNS の投稿を探す）。"""
    siblings = [r for r in site_rows if r.path is not None and r.path == row.path and r.network != row.network]
    sibling = min(siblings, key=lambda r: abs(r.sent_at - row.sent_at)) if siblings else None
    return SnsPostItem(
        site_id=site.site_id,
        site_name=site.name,
        post=row,
        inflow_daily=inflow_daily,
        sibling=sibling,
    )
