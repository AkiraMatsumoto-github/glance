"""SNS の画面の API（sns_design.md §3・§7、technical_design.md §6.8）。本物（/api/sns…）とデモ（/api/demo/sns…）は同じ形。

    GET /api/sns              全サイトの様子（カード・推移・投稿の表）。network（すべて・X・Threads）と、
                              period（SEO と同じ選び方。既定は28日間）・compare・shift・start・end（glance/periods.py）を受ける
    GET /api/sns/posts/item   投稿の行を押したときの中身（id=投稿の ID）

本物はログインが要り、取り込んだ投稿と GA4 の表から作る（glance/sns/service.py。Buffer はここでは呼ばない）。
デモはログイン不要で、ダミーの数字だけを返す（glance/sns/demo.py。DB・Buffer・GA4・利用者のデータには触れない）。
"""

from datetime import date, datetime

from fastapi import APIRouter

from glance.auth.deps import CurrentUser, Db
from glance.errors import AppError
from glance.jst import JST
from glance.periods import CompareName, PeriodError, PeriodName
from glance.query import Shift, ShortText
from glance.sns.demo import demo_sns, demo_sns_post
from glance.sns.schemas import NetworkFilter, Sns, SnsPostItem
from glance.sns.service import sns_post, sns_report

router = APIRouter(prefix="/api")

POST_NOT_FOUND = "その投稿はありません"


# --- 本物 ---------------------------------------------------------------------------------------


@router.get("/sns")
async def real_overview(
    db: Db,
    user: CurrentUser,
    network: NetworkFilter = "all",
    period: PeriodName = "last_28_days",
    compare: CompareName = "previous_period",
    shift: Shift = 0,
    start: date | None = None,
    end: date | None = None,
) -> Sns:
    try:
        return await sns_report(db, user.tenant_id, network, period, compare, shift, datetime.now(JST).date(), start, end)
    except PeriodError as e:
        raise e.app_error() from e


@router.get("/sns/posts/item")
async def real_post(db: Db, user: CurrentUser, id: ShortText) -> SnsPostItem:
    item = await sns_post(db, user.tenant_id, id, datetime.now(JST).date())
    if item is None:
        raise AppError(404, "not_found", POST_NOT_FOUND)
    return item


# --- デモ ---------------------------------------------------------------------------------------


@router.get("/demo/sns")
async def demo_overview(
    network: NetworkFilter = "all",
    period: PeriodName = "last_28_days",
    compare: CompareName = "previous_period",
    shift: Shift = 0,
    start: date | None = None,
    end: date | None = None,
) -> Sns:
    try:
        return demo_sns(network, period, compare, shift, datetime.now(JST), start, end)
    except PeriodError as e:
        raise e.app_error() from e


@router.get("/demo/sns/posts/item")
async def demo_post(id: ShortText) -> SnsPostItem:
    item = demo_sns_post(id, datetime.now(JST))
    if item is None:
        raise AppError(404, "not_found", POST_NOT_FOUND)
    return item
