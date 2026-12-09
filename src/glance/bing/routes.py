"""Bing の API キーの API（technical_design.md §6.4）。

一覧・保存・入れ直し・紐づけ先の一覧は、Cloudflare のトークンと共通（glance/keys.py）。ここは Bing に聞く部分だけ。
保存の前に、使えるキーか確かめる（キーで見られるサイトの一覧を聞く）。サイトの紐づけ（PUT /api/sites/{id}/bing）は
glance/sites/links.py。
"""

from fastapi import APIRouter, Request

from glance.bing.client import BingClient, BingKeyInvalid, BingUnavailable
from glance.db.models import BingKey
from glance.errors import AppError
from glance.keys import KeySource, Target, add_key_routes, plain_targets

router = APIRouter(prefix="/api")


async def bing_sites(request: Request, api_key: str) -> list[str]:
    """このキーで見られる（確認済みの）サイトの URL。"""
    client: BingClient = request.app.state.bing_client
    try:
        return await client.list_sites(api_key)
    except BingKeyInvalid as e:
        raise AppError(400, "invalid_bing_key", "Bing の API キーが正しくありません。入れ直してください") from e
    except BingUnavailable as e:
        raise AppError(502, "bing_unavailable", "Bing に接続できませんでした。時間をおいて試してください") from e


async def _verify(request: Request, api_key: str) -> None:
    await bing_sites(request, api_key)


async def _targets(request: Request, api_key: str) -> list[Target]:
    return plain_targets(await bing_sites(request, api_key))


BING_KEYS = KeySource(
    model=BingKey, label="Bing のキー", noun="キー", target_label="Bing のサイト", verify=_verify, targets=_targets
)
add_key_routes(router, "/bing/keys", "sites", BING_KEYS)
