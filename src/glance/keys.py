"""API キー・トークン（Bing の API キー、Cloudflare の API トークン、Buffer の API キー）の共通の部品（technical_design.md §6.4）。

どれも、顧客ごとに名前を付けて暗号化して持ち、画面には名前と末尾4文字だけを出し、サイトごとにどれを使うか選ぶ。
表は別々（bing_keys・cloudflare_tokens・buffer_keys）だが、扱いは同じなので、API（一覧・保存・入れ直し・紐づけ先の一覧）と、
取り込みでの取り出しはここで1つにする（2026-11-29 利用者の決定。初めは Bing の処理を写して Cloudflare の処理を作っていた）。
ソースごとに違うのは、使えるか確かめる方法と、紐づけ先（サイト・ドメイン・組織）の一覧の取り方だけ（KeySource）。
"""

from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from typing import Annotated

from fastapi import APIRouter, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy import func, select

from glance.auth.crypto import TokenCipher
from glance.auth.deps import CurrentUser, Db
from glance.db.models import BingKey, BufferKey, CloudflareToken, Site
from glance.errors import AppError
from glance.ids import IdPath

KeyName = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Secret = Annotated[str, StringConstraints(strip_whitespace=True, min_length=8, max_length=200)]
LAST_CHARS = 4  # 画面に出す末尾の文字数

KeyModel = type[BingKey] | type[CloudflareToken] | type[BufferKey]
SavedKeyRow = BingKey | CloudflareToken | BufferKey


class Target(BaseModel):
    """紐づけ先の1つ。value を紐づけ先として持ち、画面には label を出す（Bing・Cloudflare は同じ。Buffer は組織の ID と名前）。"""

    value: str
    label: str


def plain_targets(values: Iterable[str]) -> list[Target]:
    """値をそのまま名前にした紐づけ先（Bing のサイトの URL・Cloudflare のドメイン）。"""
    return [Target(value=v, label=v) for v in values]


@dataclass(frozen=True)
class KeySource:
    model: KeyModel
    label: str  # 「Bing のキー」「Cloudflare のトークン」（文の中で使う）
    noun: str  # 「キー」「トークン」
    target_label: str  # 紐づけ先の呼び方（「Bing のサイト」「ドメイン」）
    verify: Callable[[Request, str], Awaitable[None]]  # 使えるか確かめる（使えなければ AppError）
    targets: Callable[[Request, str], Awaitable[list[Target]]]  # 紐づけ先の一覧（サイトの URL・ドメイン・組織）


class SavedKey(BaseModel):
    id: int
    name: str
    last4: str  # キー・トークンそのものは返さない


class KeyCreate(BaseModel):
    name: KeyName
    secret: Secret


class KeyUpdate(BaseModel):
    secret: Secret


def key_cipher(request: Request) -> TokenCipher:
    cipher: TokenCipher | None = request.app.state.cipher
    if cipher is None:
        raise AppError(500, "no_token_key", "暗号化の鍵（GLANCE_TOKEN_KEY）が設定されていません")
    return cipher


def saved_key(key: SavedKeyRow) -> SavedKey:
    return SavedKey(id=key.id, name=key.name, last4=key.last4)


async def tenant_key(db: Db, source: KeySource, tenant_id: int, key_id: int) -> SavedKeyRow:
    """顧客のキー・トークン。ほかの顧客のものは、無いのと同じに扱う。"""
    key = await db.get(source.model, key_id)
    if key is None or key.tenant_id != tenant_id:
        raise AppError(404, "not_found", f"{source.label}が見つかりません")
    return key


async def key_targets(request: Request, source: KeySource, key: SavedKeyRow) -> list[Target]:
    return await source.targets(request, key_cipher(request).decrypt(key.secret_encrypted))


async def link_key_id(db: Db, request: Request, source: KeySource, tenant_id: int, key_id: int | None, target: str) -> int:
    """サイトの紐づけに使うキー・トークンの ID。選んでいない・そのキーで見られない紐づけ先なら 400。"""
    if key_id is None:
        raise AppError(400, "key_required", f"{source.label}を選んでください")
    key = await tenant_key(db, source, tenant_id, key_id)
    if target not in [t.value for t in await key_targets(request, source, key)]:
        raise AppError(400, "unknown_target", f"この{source.noun}で見られない{source.target_label}です")
    return key.id


def site_secret(cipher: TokenCipher | None, source_label: str, key: SavedKeyRow | None, site: Site) -> str:
    """取り込みで使うキー・トークン（復号したもの）。使えなければ、取得ログに残す文の例外。"""
    if cipher is None:
        raise RuntimeError("暗号化の鍵（GLANCE_TOKEN_KEY）が設定されていません")
    if key is None:
        raise RuntimeError(f"{source_label}がありません。設定で紐づけ直してください")
    if key.tenant_id != site.tenant_id:  # API は必ず同じ顧客のものを書くが、念のため
        raise RuntimeError(f"紐づけた{source_label}が、このサイトの顧客のものではありません")
    return cipher.decrypt(key.secret_encrypted)


def add_key_routes(router: APIRouter, path: str, targets_path: str, source: KeySource) -> None:
    """キー・トークンの API を足す（path は /bing/keys など、targets_path は sites・zones）。"""

    @router.get(path)
    async def list_keys(db: Db, user: CurrentUser) -> list[SavedKey]:
        keys = await db.scalars(select(source.model).where(source.model.tenant_id == user.tenant_id).order_by(source.model.id))
        return [saved_key(k) for k in keys]

    @router.post(path, status_code=201)
    async def create_key(body: KeyCreate, request: Request, db: Db, user: CurrentUser) -> SavedKey:
        taken = await db.scalar(
            select(source.model.id).where(source.model.tenant_id == user.tenant_id, source.model.name == body.name)
        )
        if taken is not None:
            raise AppError(409, "name_taken", f"同じ名前の{source.noun}があります。別の名前にしてください")
        # 使えるかを、保存する前に確かめる
        await source.verify(request, body.secret)
        key = source.model(
            tenant_id=user.tenant_id,
            name=body.name,
            secret_encrypted=key_cipher(request).encrypt(body.secret),
            last4=body.secret[-LAST_CHARS:],
        )
        db.add(key)
        await db.commit()
        return saved_key(key)

    @router.put(f"{path}/{{key_id}}")
    async def rekey(key_id: IdPath, body: KeyUpdate, request: Request, db: Db, user: CurrentUser) -> SavedKey:
        # 入れ直し。このキー・トークンを使う全サイトに効く
        key = await tenant_key(db, source, user.tenant_id, key_id)
        await source.verify(request, body.secret)
        key.secret_encrypted = key_cipher(request).encrypt(body.secret)
        key.last4 = body.secret[-LAST_CHARS:]
        key.updated_at = func.now()
        await db.commit()
        await db.refresh(key)
        return saved_key(key)

    @router.get(f"{path}/{{key_id}}/{targets_path}")
    async def targets(key_id: IdPath, request: Request, db: Db, user: CurrentUser) -> list[Target]:
        """このキー・トークンで見られる紐づけ先。"""
        return await key_targets(request, source, await tenant_key(db, source, user.tenant_id, key_id))


def add_demo_key_routes(router: APIRouter, path: str, targets_path: str, keys: list[SavedKey], targets: list[Target]) -> None:
    """デモの、キー・トークンの一覧と紐づけ先の一覧の API を足す（path は /demo/bing/keys など。ログイン不要で、ダミーを返すだけ。
    設定のデモは見るだけなので、保存・入れ直しの API は無い）。"""

    @router.get(path)
    async def demo_keys() -> list[SavedKey]:
        return keys

    @router.get(f"{path}/{{key_id}}/{targets_path}")
    async def demo_targets(key_id: int) -> list[Target]:
        return targets
