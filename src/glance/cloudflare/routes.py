"""Cloudflare の API トークンの API（technical_design.md §6.4。アクセスの画面は screen_design.md §9）。

一覧・保存・入れ直し・紐づけ先の一覧は、Bing のキーと共通（glance/keys.py）。ここは Cloudflare に聞く部分だけ。
保存の前に、使えるトークンか確かめる（GET /user/tokens/verify）。紐づけ先はドメイン（直近7日にリクエストのあったゾーンの、
いちばん多いホスト名。glance/cloudflare/client.py の zones）。
サイトの紐づけ（PUT /api/sites/{id}/cloudflare）は glance/sites/links.py。
"""

from collections.abc import Iterator
from contextlib import contextmanager

from fastapi import APIRouter, Request

from glance.cloudflare.client import CloudflareClient, CloudflareRateLimited, CloudflareTokenInvalid, CloudflareUnavailable
from glance.db.models import CloudflareToken
from glance.errors import AppError
from glance.keys import KeySource, add_key_routes

router = APIRouter(prefix="/api")


@contextmanager
def _errors() -> Iterator[None]:
    try:
        yield
    except CloudflareTokenInvalid as e:
        raise AppError(
            400,
            "invalid_cloudflare_token",
            "Cloudflare の API トークンが使えません。権限（分析とログの「アカウント分析」「Radar」の読み取り）を確かめて入れ直してください",
        ) from e
    except (CloudflareRateLimited, CloudflareUnavailable) as e:
        raise AppError(502, "cloudflare_unavailable", "Cloudflare に接続できませんでした。時間をおいて試してください") from e


def _client(request: Request) -> CloudflareClient:
    return request.app.state.cloudflare_client


async def _verify(request: Request, token: str) -> None:
    with _errors():
        await _client(request).verify(token)


async def cloudflare_zones(request: Request, token: str) -> list[str]:
    """このトークンで見られるドメイン（直近7日にリクエストのあったもの）。"""
    with _errors():
        return [z.name for z in await _client(request).zones(token)]


CLOUDFLARE_TOKENS = KeySource(
    model=CloudflareToken,
    label="Cloudflare のトークン",
    noun="トークン",
    target_label="ドメイン",
    verify=_verify,
    targets=cloudflare_zones,
)
add_key_routes(router, "/cloudflare/tokens", "zones", CLOUDFLARE_TOKENS)
