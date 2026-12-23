"""サイトと Search Console・Bing・Cloudflare・Buffer の紐づけの API（technical_design.md §6.4、screen_design.md §4）。

紐づけは接続設定（connections）の行で持つ。行があれば紐づけていて、target が紐づけ先（サイトの URL・ドメイン・Buffer の組織の ID）。
どの認証で呼ぶか（Google は利用者、Bing・Buffer はキー、Cloudflare はトークン）も同じ行に持つ。
紐づけを外しても取り込んだ数字は残す。紐づけ先を別のサイトに変えたら、前のサイトの数字を消して取り直す。
Search Console のサイトの選び方は glance/sites/gsc.py。Bing のキーと Cloudflare のトークンの API と、紐づけに使う
キー・トークンの確かめは glance/keys.py（ソースごとの部分は glance/bing/routes.py・glance/cloudflare/routes.py・glance/buffer/routes.py）。
"""

from fastapi import APIRouter, Request, Response
from pydantic import BaseModel
from sqlalchemy import delete, select

from glance.auth.deps import CurrentUser, Db
from glance.bing.routes import BING_KEYS
from glance.buffer.routes import BUFFER_KEYS
from glance.cloudflare.routes import CLOUDFLARE_TOKENS
from glance.db.models import (
    BingCrawlDaily,
    BingPageWeekly,
    BingSiteDaily,
    BufferPost,
    CfAgentStat,
    CfCrossStat,
    CfPageStat,
    CfSiteStat,
    Connection,
    GscDiscoverPage,
    GscPage,
    GscQueryPage,
    GscSite,
    Site,
    SitemapUrl,
    Source,
    SyncRun,
)
from glance.errors import AppError
from glance.google.access import google_client
from glance.ids import IdField, IdPath
from glance.keys import link_key_id
from glance.sites.common import tenant_site
from glance.sites.gsc import ensure_gsc_site, gsc_sites, suggested_gsc_site

router = APIRouter(prefix="/api")

DataModel = (
    type[GscSite] | type[GscPage] | type[GscQueryPage] | type[GscDiscoverPage] | type[SitemapUrl] | type[BingSiteDaily]
    | type[BingPageWeekly] | type[BingCrawlDaily] | type[CfSiteStat] | type[CfAgentStat] | type[CfPageStat] | type[CfCrossStat] | type[BufferPost]
)
# 紐づけ先を変えたときに消す、取り込んだ数字（ソースごと）。サイトマップは Search Console のプロパティから読む
DATA_TABLES: dict[Source, list[DataModel]] = {
    "gsc": [GscSite, GscPage, GscQueryPage, GscDiscoverPage, SitemapUrl],
    "bing": [BingSiteDaily, BingPageWeekly, BingCrawlDaily],
    "cloudflare": [CfSiteStat, CfAgentStat, CfPageStat, CfCrossStat],
    "buffer": [BufferPost],
}


async def set_link(
    db: Db,
    site_id: int,
    source: Source,
    target: str | None,
    *,
    auth_method: str,
    user_id: int | None,
    bing_key_id: int | None,
    cloudflare_token_id: int | None,
    buffer_key_id: int | None,
) -> None:
    """紐づける（target と、どの認証で呼ぶかを書く）か、外す（target が None なら行を消す）。
    認証は、Google は利用者（user_id）、Bing・Buffer はキー、Cloudflare はトークン。使わないものは None を渡す。

    前に取り込んだ先と違う先に紐づけるときは、前の先の数字と取得ログを消す（次の取り込みで、新しい先の過去分から取る）。
    外すだけなら数字は残す。同じ先に紐づけ直したら、続きから取る。
    """
    # 紐づけの行を押さえてから前の数を消す。動いている取り込み（Cloudflare）は、書く前に同じ行を押さえて紐づけ先を確かめるので、
    # 付け替えと重なっても、前の先の数が新しい先の数として残らない（glance/sync/cloudflare.py。2026-11-29 レビューの対応）
    connection = await db.scalar(
        select(Connection).where(Connection.site_id == site_id, Connection.source == source).with_for_update()
    )
    if target is None:
        if connection is not None:
            await db.delete(connection)
        return
    fetched = await db.scalar(
        select(SyncRun.target)
        .where(SyncRun.site_id == site_id, SyncRun.source == source, SyncRun.target.is_not(None))
        .order_by(SyncRun.id.desc())
        .limit(1)
    )
    if fetched is not None and fetched != target:
        for model in DATA_TABLES[source]:
            await db.execute(delete(model).where(model.site_id == site_id))
        await db.execute(delete(SyncRun).where(SyncRun.site_id == site_id, SyncRun.source == source))
    if connection is None:
        connection = Connection(site_id=site_id, source=source)
        db.add(connection)
    connection.target = target
    connection.auth_method = auth_method
    connection.user_id = user_id
    connection.bing_key_id = bing_key_id
    connection.cloudflare_token_id = cloudflare_token_id
    connection.buffer_key_id = buffer_key_id


# --- Search Console ---------------------------------------------------------------------


class GscChoiceOut(BaseModel):
    current: str | None  # いま紐づけているサイト
    suggested: str | None  # 同じドメインのサイト（data_sources.md §3）
    candidates: list[str]  # ログインしたアカウントが見られるサイト


class GscLinkIn(BaseModel):
    site_url: str | None  # None で紐づけを外す


async def _target(db: Db, site_id: int, source: str) -> str | None:
    return await db.scalar(select(Connection.target).where(Connection.site_id == site_id, Connection.source == source))


@router.get("/sites/{site_id}/gsc")
async def gsc_choice(site_id: IdPath, request: Request, db: Db, user: CurrentUser) -> GscChoiceOut:
    site = await tenant_site(db, user.tenant_id, site_id)
    client = google_client(request, user)
    candidates = await gsc_sites(client)
    suggested = await suggested_gsc_site(client, site.ga4_property_id, candidates)
    return GscChoiceOut(current=await _target(db, site.id, "gsc"), suggested=suggested, candidates=candidates)


@router.put("/sites/{site_id}/gsc", status_code=204)
async def link_gsc(site_id: IdPath, body: GscLinkIn, request: Request, db: Db, user: CurrentUser) -> Response:
    site = await tenant_site(db, user.tenant_id, site_id)
    if body.site_url is not None:
        await ensure_gsc_site(google_client(request, user), body.site_url)
    # 保存した利用者の更新トークンで取り込む
    await set_link(
        db, site.id, "gsc", body.site_url, auth_method="google", user_id=user.id, bing_key_id=None, cloudflare_token_id=None,
        buffer_key_id=None,
    )
    await db.commit()
    return Response(status_code=204)


# --- Bing --------------------------------------------------------------------------------


class BingLinkIn(BaseModel):
    key_id: IdField | None = None
    site_url: str | None  # None で紐づけを外す


@router.put("/sites/{site_id}/bing", status_code=204)
async def link_bing(site_id: IdPath, body: BingLinkIn, request: Request, db: Db, user: CurrentUser) -> Response:
    site = await tenant_site(db, user.tenant_id, site_id)
    key_id = None
    if body.site_url is not None:
        key_id = await link_key_id(db, request, BING_KEYS, user.tenant_id, body.key_id, body.site_url)
    await set_link(
        db, site.id, "bing", body.site_url, auth_method="api_key", user_id=None, bing_key_id=key_id, cloudflare_token_id=None,
        buffer_key_id=None,
    )
    await db.commit()
    return Response(status_code=204)


# --- Cloudflare --------------------------------------------------------------------------


class CloudflareLinkIn(BaseModel):
    token_id: IdField | None = None
    zone: str | None  # ドメイン（ゾーンの名前）。None で紐づけを外す


@router.put("/sites/{site_id}/cloudflare", status_code=204)
async def link_cloudflare(site_id: IdPath, body: CloudflareLinkIn, request: Request, db: Db, user: CurrentUser) -> Response:
    site = await tenant_site(db, user.tenant_id, site_id)
    token_id = None
    if body.zone is not None:
        token_id = await link_key_id(db, request, CLOUDFLARE_TOKENS, user.tenant_id, body.token_id, body.zone)
    await set_link(
        db, site.id, "cloudflare", body.zone, auth_method="api_key", user_id=None, bing_key_id=None, cloudflare_token_id=token_id,
        buffer_key_id=None,
    )
    await db.commit()
    return Response(status_code=204)


# --- Buffer（SNS の画面。sns_design.md §4） -----------------------------------------------------------


class BufferLinkIn(BaseModel):
    key_id: IdField | None = None
    organization: str | None  # 組織の ID。None で紐づけを外す


@router.put("/sites/{site_id}/buffer", status_code=204)
async def link_buffer(site_id: IdPath, body: BufferLinkIn, request: Request, db: Db, user: CurrentUser) -> Response:
    site = await tenant_site(db, user.tenant_id, site_id)
    key_id = None
    if body.organization is not None:
        key_id = await link_key_id(db, request, BUFFER_KEYS, user.tenant_id, body.key_id, body.organization)
        # 同じ組織は、顧客の中で1つのサイトにだけ紐づける（投稿の ID が重なり、投稿の中身でどちらのサイトの投稿か決まらないため）
        other = await db.scalar(
            select(Site.name)
            .join(Connection, Connection.site_id == Site.id)
            .where(
                Site.tenant_id == user.tenant_id,
                Site.id != site.id,
                Connection.source == "buffer",
                Connection.target == body.organization,
            )
        )
        if other is not None:
            raise AppError(409, "organization_taken", f"この組織は、ほかのサイト（{other}）に紐づけています")
    await set_link(
        db, site.id, "buffer", body.organization, auth_method="api_key", user_id=None, bing_key_id=None,
        cloudflare_token_id=None, buffer_key_id=key_id,
    )
    await db.commit()
    return Response(status_code=204)
