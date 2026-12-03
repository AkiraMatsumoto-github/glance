"""GA4 の画面の API（technical_design.md §6.7）。本物（/api/ga4…）とデモ（/api/demo/ga4…）は同じ形。

    GET /api/ga4               全サイトの様子（カード・推移・チャネル・参照元/メディア・割合の帯）
    GET /api/ga4/rows          ページ・国・イベントの表（kind=landing|page|country|event、sites=画面で選んだサイト）
    GET /api/ga4/flows/item    チャネル・参照元/メディアの行を押したときの中身（kind=channel|source_medium、key=名前、
                               sites=画面で選んだサイト）

どれも period（SEO と同じ選び方と、今日（today）・昨日（yesterday）。既定は過去7日）・compare・shift（‹ › で動かした数）・
start・end（glance/periods.py）と、
language（言語のフィルター。glance/ga4/build.py の language_matches）・exclude_no_landing（ランディングページなしを除く）を受ける。
本物はログインが要り、取り込んだ表から作る（glance/ga4/service.py。GA4 はここでは呼ばない）。
デモはログイン不要で、ダミーの数字だけを返す（glance/ga4/demo.py。DB・Google・利用者のデータには触れない）。
"""

from datetime import date, datetime

from fastapi import APIRouter

from glance.auth.deps import CurrentUser, Db
from glance.errors import AppError, site_not_found
from glance.ga4.demo import demo_ga4, demo_ga4_flow, demo_ga4_rows
from glance.ga4.service import ga4_flow, ga4_report, ga4_rows
from glance.ga4.schemas import FlowItem, FlowKind, Ga4, Ga4PeriodName, Ga4Rows, RowKind
from glance.ids import SitesQuery
from glance.jst import JST
from glance.periods import CompareName, PeriodError
from glance.query import ShortText, Shift
from glance.report import Bucket

router = APIRouter(prefix="/api")

FLOW_NOT_FOUND = "この期間に、そのチャネル・参照元/メディアのセッションはありません"


def _now() -> datetime:
    return datetime.now(JST)


# --- 本物 ---------------------------------------------------------------------------------------


@router.get("/ga4")
async def real_overview(
    db: Db,
    user: CurrentUser,
    period: Ga4PeriodName = "last_7_days",
    compare: CompareName = "previous_period",
    shift: Shift = 0,
    start: date | None = None,
    end: date | None = None,
    bucket: Bucket = "day",
    language: ShortText = "japanese",
    exclude_no_landing: bool = True,
) -> Ga4:
    try:
        return await ga4_report(db, user.tenant_id, period, compare, shift, bucket, language, exclude_no_landing, _now(), start, end)
    except PeriodError as e:
        raise e.app_error() from e


@router.get("/ga4/rows")
async def real_rows(
    db: Db,
    user: CurrentUser,
    kind: RowKind,
    sites: SitesQuery,
    period: Ga4PeriodName = "last_7_days",
    compare: CompareName = "previous_period",
    shift: Shift = 0,
    start: date | None = None,
    end: date | None = None,
    language: ShortText = "japanese",
    exclude_no_landing: bool = True,
) -> Ga4Rows:
    try:
        rows = await ga4_rows(db, user.tenant_id, kind, sites, period, compare, shift, language, exclude_no_landing, _now(), start, end)
    except PeriodError as e:
        raise e.app_error() from e
    if rows is None:
        raise site_not_found()
    return rows


@router.get("/ga4/flows/item")
async def real_flow(
    db: Db,
    user: CurrentUser,
    kind: FlowKind,
    key: ShortText,
    sites: SitesQuery,
    period: Ga4PeriodName = "last_7_days",
    compare: CompareName = "previous_period",
    shift: Shift = 0,
    start: date | None = None,
    end: date | None = None,
    bucket: Bucket = "day",
    language: ShortText = "japanese",
    exclude_no_landing: bool = True,
) -> FlowItem:
    try:
        item = await ga4_flow(
            db, user.tenant_id, kind, key, sites, period, compare, shift, bucket, language, exclude_no_landing, _now(), start, end
        )
    except PeriodError as e:
        raise e.app_error() from e
    if item is None:
        raise AppError(404, "not_found", FLOW_NOT_FOUND)
    return item


# --- デモ ---------------------------------------------------------------------------------------


@router.get("/demo/ga4")
async def demo_overview(
    period: Ga4PeriodName = "last_7_days",
    compare: CompareName = "previous_period",
    shift: Shift = 0,
    start: date | None = None,
    end: date | None = None,
    bucket: Bucket = "day",
    language: ShortText = "japanese",
    exclude_no_landing: bool = True,
) -> Ga4:
    try:
        return demo_ga4(period, compare, shift, bucket, language, exclude_no_landing, _now(), start, end)
    except PeriodError as e:
        raise e.app_error() from e


@router.get("/demo/ga4/rows")
async def demo_rows(
    kind: RowKind,
    sites: SitesQuery,
    period: Ga4PeriodName = "last_7_days",
    compare: CompareName = "previous_period",
    shift: Shift = 0,
    start: date | None = None,
    end: date | None = None,
    language: ShortText = "japanese",
    exclude_no_landing: bool = True,
) -> Ga4Rows:
    try:
        rows = demo_ga4_rows(kind, sites, period, compare, shift, language, exclude_no_landing, _now(), start, end)
    except PeriodError as e:
        raise e.app_error() from e
    if rows is None:
        raise site_not_found()
    return rows


@router.get("/demo/ga4/flows/item")
async def demo_flow(
    kind: FlowKind,
    key: ShortText,
    sites: SitesQuery,
    period: Ga4PeriodName = "last_7_days",
    compare: CompareName = "previous_period",
    shift: Shift = 0,
    start: date | None = None,
    end: date | None = None,
    bucket: Bucket = "day",
    language: ShortText = "japanese",
    exclude_no_landing: bool = True,
) -> FlowItem:
    try:
        item = demo_ga4_flow(kind, key, sites, period, compare, shift, bucket, language, exclude_no_landing, _now(), start, end)
    except PeriodError as e:
        raise e.app_error() from e
    if item is None:
        raise AppError(404, "not_found", FLOW_NOT_FOUND)
    return item
