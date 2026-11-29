"""アクセスの画面の API（technical_design.md §6.6）。いまはデモ（ダミーの数字）だけ。ログイン不要。

    GET /api/demo/access                            全サイトの様子（カードとグラフ）
    GET /api/demo/access/sites/{site_id}            1つのサイトの表（名前（UA）・IP・ページ）
    GET /api/demo/access/sites/{site_id}/item       表の行を押したときの中身（kind=ip|agent|page、value=IP・名前の行の印・パス）
    GET /api/demo/access/crawlers                   クローラーの表（運営会社ごと×全サイト）
    GET /api/demo/access/crawlers/item              クローラーの行を押したときの中身（key=行の印。サイトごとの推移）

どれも period（last_24_hours・last_7_days・last_30_days）と compare（previous_period・none）を受ける。
DB・Cloudflare・利用者のデータには触れない。
"""

from datetime import datetime
from typing import Annotated
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Query

from glance.access.demo import demo_access, demo_access_crawler, demo_access_crawlers, demo_access_item, demo_access_site
from glance.access.schemas import (
    Access,
    AccessCompare,
    AccessCrawlers,
    AccessItem,
    AccessPeriod,
    AccessSiteDetail,
    CrawlerItem,
    ItemKind,
)
from glance.errors import AppError

router = APIRouter(prefix="/api/demo/access")

JST = ZoneInfo("Asia/Tokyo")


def _now() -> datetime:
    return datetime.now(JST)


@router.get("")
async def overview(period: AccessPeriod = "last_24_hours", compare: AccessCompare = "previous_period") -> Access:
    return demo_access(period, compare, _now())


@router.get("/sites/{site_id}")
async def site(site_id: int, period: AccessPeriod = "last_24_hours", compare: AccessCompare = "previous_period") -> AccessSiteDetail:
    detail = demo_access_site(site_id, period, compare, _now())
    if detail is None:
        raise AppError(404, "not_found", "サイトが見つかりません")
    return detail


@router.get("/sites/{site_id}/item")
async def item(
    site_id: int,
    kind: ItemKind,
    value: Annotated[str, Query(min_length=1, max_length=2000)],
    period: AccessPeriod = "last_24_hours",
    compare: AccessCompare = "previous_period",
) -> AccessItem:
    found = demo_access_item(site_id, kind, value, period, compare, _now())
    if found is None:
        raise AppError(404, "not_found", "この期間に、その IP・名前・ページのリクエストはありません")
    return found


@router.get("/crawlers")
async def crawlers(period: AccessPeriod = "last_24_hours", compare: AccessCompare = "previous_period") -> AccessCrawlers:
    return demo_access_crawlers(period, compare, _now())


@router.get("/crawlers/item")
async def crawler(
    key: Annotated[str, Query(min_length=1, max_length=200)],
    period: AccessPeriod = "last_24_hours",
    compare: AccessCompare = "previous_period",
) -> CrawlerItem:
    found = demo_access_crawler(key, period, compare, _now())
    if found is None:
        raise AppError(404, "not_found", "この期間に、そのクローラーのリクエストはありません")
    return found
