"""アクセスの画面の API（technical_design.md §6.6）。本物（/api/access…）とデモ（/api/demo/access…）は同じ形。

    GET /api/access                            全サイトの様子（カードとグラフ）
    GET /api/access/sites/{site_id}            1つのサイトの表（UA・ページ）
    GET /api/access/sites/{site_id}/item       表の行を押したときの中身（kind=agent|page、value=UA の行の印・パス）
    GET /api/access/crawlers                   クローラーの表（運営会社ごと×全サイト）
    GET /api/access/crawlers/item              クローラーの行を押したときの中身（key=行の印、sites=画面で選んだサイト。サイトごとの推移）

どれも period（last_24_hours・last_7_days・last_30_days）と compare（previous_period・none）と shift（‹ で動かした数）を受ける。
本物はログインが要り、取り込んで貯めた数から作る（glance/access/service.py）。Cloudflare はここでは呼ばない。
デモはログイン不要で、ダミーの数字だけを返す（glance/access/demo.py。DB・Cloudflare・利用者のデータには触れない）。
"""

from datetime import datetime
from typing import Annotated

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
from glance.access.service import access_crawler, access_crawlers, access_item, access_overview, access_site
from glance.auth.deps import CurrentUser, Db
from glance.errors import AppError, site_not_found
from glance.ids import IdPath, SitesQuery
from glance.jst import JST
from glance.query import ShortText, Shift

router = APIRouter(prefix="/api")


def _now() -> datetime:
    return datetime.now(JST)


Value = Annotated[str, Query(min_length=1, max_length=2000)]
ITEM_NOT_FOUND = "この期間に、その UA・ページのリクエストはありません"
CRAWLER_NOT_FOUND = "この期間に、そのクローラーのリクエストはありません"


# --- 本物 ---------------------------------------------------------------------------------------


@router.get("/access")
async def real_overview(
    db: Db,
    user: CurrentUser,
    period: AccessPeriod = "last_24_hours",
    compare: AccessCompare = "previous_period",
    shift: Shift = 0,
) -> Access:
    return await access_overview(db, user.tenant_id, period, compare, shift, _now())


@router.get("/access/sites/{site_id}")
async def real_site(
    site_id: IdPath,
    db: Db,
    user: CurrentUser,
    period: AccessPeriod = "last_24_hours",
    compare: AccessCompare = "previous_period",
    shift: Shift = 0,
) -> AccessSiteDetail:
    detail = await access_site(db, user.tenant_id, site_id, period, compare, shift, _now())
    if detail is None:
        raise site_not_found()
    return detail


@router.get("/access/sites/{site_id}/item")
async def real_item(
    site_id: IdPath,
    kind: ItemKind,
    value: Value,
    db: Db,
    user: CurrentUser,
    period: AccessPeriod = "last_24_hours",
    compare: AccessCompare = "previous_period",
    shift: Shift = 0,
) -> AccessItem:
    found = await access_item(db, user.tenant_id, site_id, kind, value, period, compare, shift, _now())
    if found is None:
        raise AppError(404, "not_found", ITEM_NOT_FOUND)
    return found


@router.get("/access/crawlers")
async def real_crawlers(
    db: Db,
    user: CurrentUser,
    period: AccessPeriod = "last_24_hours",
    compare: AccessCompare = "previous_period",
    shift: Shift = 0,
) -> AccessCrawlers:
    return await access_crawlers(db, user.tenant_id, period, compare, shift, _now())


@router.get("/access/crawlers/item")
async def real_crawler(
    key: ShortText,
    sites: SitesQuery,
    db: Db,
    user: CurrentUser,
    period: AccessPeriod = "last_24_hours",
    compare: AccessCompare = "previous_period",
    shift: Shift = 0,
) -> CrawlerItem:
    found = await access_crawler(db, user.tenant_id, key, sites, period, compare, shift, _now())
    if found is None:
        raise AppError(404, "not_found", CRAWLER_NOT_FOUND)
    return found


# --- デモ（ログイン不要。見るだけ）-----------------------------------------------------------------


@router.get("/demo/access")
async def overview(
    period: AccessPeriod = "last_24_hours", compare: AccessCompare = "previous_period", shift: Shift = 0
) -> Access:
    return demo_access(period, compare, shift, _now())


@router.get("/demo/access/sites/{site_id}")
async def site(
    site_id: int, period: AccessPeriod = "last_24_hours", compare: AccessCompare = "previous_period", shift: Shift = 0
) -> AccessSiteDetail:
    detail = demo_access_site(site_id, period, compare, shift, _now())
    if detail is None:
        raise site_not_found()
    return detail


@router.get("/demo/access/sites/{site_id}/item")
async def item(
    site_id: int,
    kind: ItemKind,
    value: Value,
    period: AccessPeriod = "last_24_hours",
    compare: AccessCompare = "previous_period",
    shift: Shift = 0,
) -> AccessItem:
    found = demo_access_item(site_id, kind, value, period, compare, shift, _now())
    if found is None:
        raise AppError(404, "not_found", ITEM_NOT_FOUND)
    return found


@router.get("/demo/access/crawlers")
async def crawlers(
    period: AccessPeriod = "last_24_hours", compare: AccessCompare = "previous_period", shift: Shift = 0
) -> AccessCrawlers:
    return demo_access_crawlers(period, compare, shift, _now())


@router.get("/demo/access/crawlers/item")
async def crawler(
    key: ShortText,
    sites: SitesQuery,
    period: AccessPeriod = "last_24_hours",
    compare: AccessCompare = "previous_period",
    shift: Shift = 0,
) -> CrawlerItem:
    found = demo_access_crawler(key, sites, period, compare, shift, _now())
    if found is None:
        raise AppError(404, "not_found", CRAWLER_NOT_FOUND)
    return found
