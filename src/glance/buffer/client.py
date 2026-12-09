"""Buffer の API（GraphQL）の呼び出しの入口（sns_design.md §7）。

認証は個人用の API キー（Authorization: Bearer）。投稿の数字は、個人用のキーでしか読めない。
回数の上限は、アカウント全体で 15分150回・1日600回・30日でチャンネル数×1,000回（無料プラン）。投稿（LogiShift の記事告知）と
同じ枠を使うので、読むのは1日1回、直近14日の投稿だけにする（1ページ100件。2026-12-09 に確かめた）。
投稿の絞り込みは dueAt の範囲（{start, end}）、並べ替えは dueAt の新しい順。API の文書にある startDate は、型に無く効かない
（2026-12-09 に、API の型の情報と実際の呼び出しで確かめた）。
"""

import random
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

import httpx

from glance.http import ERROR_MESSAGE_MAX, TIMEOUT_SECONDS
from glance.jst import JST

API_URL = "https://api.buffer.com"
PAGE_SIZE = 100  # 1回に読む投稿の数（Buffer の上限。101 件以上を頼むとエラーになる）
# 読むページの上限（1万件）。毎日の取り込みは直近14日なので、ふつうは1〜数ページ。初めの3ヶ月分でも届かない
MAX_PAGES = 100
KEY_ERRORS = {"UNAUTHENTICATED", "UNAUTHORIZED", "FORBIDDEN"}  # キーが使えないときの GraphQL のエラーの印


class BufferKeyInvalid(Exception):
    """API キーが使えない（間違い・取り消し済み）。"""


class BufferUnavailable(Exception):
    """Buffer の API に届かない、回数の上限に当たった、または Buffer 側のエラー。"""


@dataclass(frozen=True)
class Organization:
    id: str
    name: str
    services: tuple[str, ...]  # 組織の中のチャンネルの SNS（Buffer の名前のまま。twitter・threads など）


@dataclass(frozen=True)
class SentPost:
    id: str
    channel_id: str
    service: str  # twitter・threads など（Buffer の channelService）
    sent_at: datetime
    text: str
    external_link: str | None
    metrics: dict[str, int]  # 指標の種類（impressions・views・reactions など）→ 今の値


@dataclass(frozen=True)
class SentPosts:
    posts: list[SentPost]  # 新しい順
    truncated: bool  # 読むページの上限（MAX_PAGES）に達し、それより古い投稿を読んでいない


class BufferClient(Protocol):
    async def organizations(self, api_key: str) -> list[Organization]:
        """キーで見られる組織と、その中のチャンネルの SNS。"""
        ...

    async def sent_posts(self, api_key: str, organization_id: str, since: datetime) -> SentPosts:
        """組織の、since から後に送った投稿（新しい順）と、今の数字。"""
        ...


_ORGANIZATIONS = "query { account { organizations { id name } } }"
_CHANNELS = "query($id: OrganizationId!) { channels(input: { organizationId: $id }) { service } }"
_POSTS = """
query($org: OrganizationId!, $start: DateTime!, $first: Int!, $after: String) {
  posts(
    first: $first
    after: $after
    input: { organizationId: $org, filter: { status: [sent], dueAt: { start: $start } }, sort: [{ field: dueAt, direction: desc }] }
  ) {
    edges { node { id channelId channelService text sentAt dueAt externalLink metrics { type value } } }
    pageInfo { hasNextPage endCursor }
  }
}"""


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _post(node: dict[str, Any]) -> SentPost:
    sent_at = _time(node.get("sentAt")) or _time(node["dueAt"])
    assert sent_at is not None
    return SentPost(
        id=node["id"],
        channel_id=node["channelId"],
        service=node["channelService"],
        sent_at=sent_at,
        text=node.get("text") or "",
        external_link=node.get("externalLink"),
        metrics={m["type"]: round(m["value"] or 0) for m in node.get("metrics") or []},
    )


class RealBufferClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport  # テストで差し替える

    async def _call(self, api_key: str, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT_SECONDS, transport=self._transport) as http:
                response = await http.post(
                    API_URL, json={"query": query, "variables": variables or {}}, headers={"Authorization": f"Bearer {api_key}"}
                )
        except httpx.HTTPError:
            # 元の例外には要求が付いていて、キー（ヘッダー）を含みうるので、つなげない
            raise BufferUnavailable("Buffer に接続できませんでした") from None
        if response.status_code in (401, 403):
            raise BufferKeyInvalid()
        if response.status_code == 429:
            wait = response.headers.get("Retry-After")
            raise BufferUnavailable(f"Buffer の API の回数の上限に当たりました{f'（{wait}秒後から）' if wait else ''}")
        if response.status_code != 200:
            raise BufferUnavailable(f"Buffer の API のエラー（HTTP {response.status_code}）")
        try:
            body = response.json()
        except ValueError:
            # 障害中のページなど、JSON でない応答
            raise BufferUnavailable("Buffer の API の応答を読めませんでした") from None
        errors = body.get("errors") or []
        if any((e.get("extensions") or {}).get("code") in KEY_ERRORS for e in errors):
            raise BufferKeyInvalid()
        if errors:
            raise BufferUnavailable(f"Buffer の API のエラー: {errors[0].get('message', '')}"[:ERROR_MESSAGE_MAX])
        if not isinstance(body.get("data"), dict):
            raise BufferUnavailable("Buffer の API の応答に数字がありませんでした")
        return body["data"]

    async def organizations(self, api_key: str) -> list[Organization]:
        data = await self._call(api_key, _ORGANIZATIONS)
        result = []
        for org in data["account"]["organizations"]:
            channels = (await self._call(api_key, _CHANNELS, {"id": org["id"]}))["channels"]
            result.append(Organization(org["id"], org["name"], tuple(sorted({c["service"] for c in channels}))))
        return result

    async def sent_posts(self, api_key: str, organization_id: str, since: datetime) -> SentPosts:
        posts: list[SentPost] = []
        after: str | None = None
        for _ in range(MAX_PAGES):
            variables = {"org": organization_id, "start": since.astimezone(UTC).isoformat(), "first": PAGE_SIZE, "after": after}
            page = (await self._call(api_key, _POSTS, variables))["posts"]
            posts.extend(_post(edge["node"]) for edge in page["edges"])
            if not page["pageInfo"]["hasNextPage"]:
                return SentPosts(posts, truncated=False)
            after = page["pageInfo"]["endCursor"]
        return SentPosts(posts, truncated=True)


# --- 手元（GLANCE_FAKE_GOOGLE=1）とテストで使うダミー ------------------------------------------------
# 「bad」で始まるキーは使えないキーとして扱う。組織は2つ（X と Threads の組織と、Threads だけの組織）。
# 投稿は日ごとに2本の記事を、組織のどの SNS にも1件ずつ送る（本文の URL には SNS ごとの UTM を付ける）。数字は投稿から決まる

FAKE_ORGANIZATIONS = [
    Organization("org-logishift", "LogiShift", ("threads", "twitter")),
    Organization("org-other", "別の組織", ("threads",)),
]
FAKE_POST_HOURS = (9, 18)  # 日ごとの記事を送る時刻（日本時間の時。記事は2本）


class FakeBufferClient:
    """今日（日本時間）までの投稿を返す。"""

    async def organizations(self, api_key: str) -> list[Organization]:
        if api_key.startswith("bad"):
            raise BufferKeyInvalid()
        return list(FAKE_ORGANIZATIONS)

    async def sent_posts(self, api_key: str, organization_id: str, since: datetime) -> SentPosts:
        organization = next((o for o in await self.organizations(api_key) if o.id == organization_id), None)
        if organization is None:
            raise BufferUnavailable("組織が見つかりません")
        today = datetime.now(JST).date()
        posts = []
        day = since.astimezone(JST).date()
        while day <= today:
            for article, hour in enumerate(FAKE_POST_HOURS):
                sent_at = datetime(day.year, day.month, day.day, hour, tzinfo=JST)
                if sent_at >= since:
                    posts.extend(_fake_post(organization.id, day, article, service, sent_at) for service in organization.services)
            day += timedelta(days=1)
        return SentPosts(sorted(posts, key=lambda p: p.sent_at, reverse=True), truncated=False)


def _fake_post(organization_id: str, day: date, article: int, service: str, sent_at: datetime) -> SentPost:
    post_id = f"{organization_id}-{day:%Y%m%d}-{article}-{service}"
    r = random.Random(post_id)
    source = "x" if service == "twitter" else service
    path = f"/{day:%Y/%m/%d}/post-{day:%m%d}{article}/"
    views = r.randint(10, 120)
    metrics = {"reactions": r.randint(0, 3), "comments": r.randint(0, 1), "reposts": r.randint(0, 1)}
    metrics |= {"impressions": views, "clicks": r.randint(0, 4)} if service == "twitter" else {"views": views, "quotes": r.randint(0, 1)}
    return SentPost(
        id=post_id,
        channel_id=f"{organization_id}-{service}",
        service=service,
        sent_at=sent_at,
        text=f"記事 {day:%m/%d} の{article + 1}本目の要約です。\n\nリンク: https://www.logishift.example{path}?utm_source={source}&utm_medium=social",
        external_link=None,
        metrics=metrics,
    )
