"""Buffer の API キーの API（technical_design.md §6.4。SNS の画面は sns_design.md §4）。

一覧・保存・入れ直し・紐づけ先の一覧は、Bing のキー・Cloudflare のトークンと共通（glance/keys.py）。ここは Buffer に聞く部分だけ。
保存の前に、使えるキーか確かめる（キーで見られる組織の一覧を聞く）。紐づけ先は組織（値は組織の ID、画面には名前と中の SNS を出す）。
サイトの紐づけ（PUT /api/sites/{id}/buffer）は glance/sites/links.py。
"""

from fastapi import APIRouter, Request

from glance.buffer.client import BufferClient, BufferKeyInvalid, BufferUnavailable, Organization
from glance.db.models import BufferKey
from glance.errors import AppError
from glance.keys import KeySource, Target, add_key_routes

router = APIRouter(prefix="/api")

SERVICE_LABELS = {"twitter": "X", "threads": "Threads"}  # 組織の中のチャンネルの SNS の出し方（ほかは Buffer の名前のまま）


async def buffer_organizations(request: Request, api_key: str) -> list[Organization]:
    client: BufferClient = request.app.state.buffer_client
    try:
        return await client.organizations(api_key)
    except BufferKeyInvalid as e:
        raise AppError(400, "invalid_buffer_key", "Buffer の API キーが正しくありません。入れ直してください") from e
    except BufferUnavailable as e:
        raise AppError(502, "buffer_unavailable", "Buffer に接続できませんでした。時間をおいて試してください") from e


def organization_label(organization: Organization) -> str:
    """組織の出し方（「LogiShift（X・Threads）」）。名前は変えられ、重なりうるので、中の SNS も添える。"""
    # 知っている SNS（X・Threads）を先に、その順で出す
    known = [label for service, label in SERVICE_LABELS.items() if service in organization.services]
    services = "・".join(known + [s for s in organization.services if s not in SERVICE_LABELS])
    return f"{organization.name}（{services}）" if services else organization.name


async def _verify(request: Request, api_key: str) -> None:
    await buffer_organizations(request, api_key)


def organization_targets(organizations: list[Organization]) -> list[Target]:
    """紐づけ先の組織（値は ID、画面には名前と中の SNS。本物とデモで共通）。"""
    return [Target(value=o.id, label=organization_label(o)) for o in organizations]


async def _targets(request: Request, api_key: str) -> list[Target]:
    return organization_targets(await buffer_organizations(request, api_key))


BUFFER_KEYS = KeySource(model=BufferKey, label="Buffer のキー", noun="キー", target_label="組織", verify=_verify, targets=_targets)
add_key_routes(router, "/buffer/keys", "organizations", BUFFER_KEYS)
