"""Cloudflare の API の呼び出しの入口（アクセスの画面。data_sources.md §8、screen_design.md §9）。

認証は API トークン（Authorization: Bearer。マイプロフィールで作る利用者のトークン）。権限は「アカウント分析・Radar」の読み取り。
- アクセスの数字: GraphQL Analytics API の httpRequestsAdaptiveGroups（アカウント単位で、ゾーンで絞る）。IP は取らない
- ドメインの一覧: GET /accounts と、アカウント単位の httpRequestsAdaptiveGroups（直近7日の、ゾーンとホスト名ごと）。
  ゾーンの権限（GET /zones）は使わない（2026-11-29 利用者の決定。新しいトークンの画面で、ゾーンの権限の選び方がわかりにくいため）
- ボットの一覧: GET /radar/bots（UA から運営会社を引く。glance/access/bots.py）
回数は Cloudflare の抜き取りからの推計。トークンは URL にもログにも出さない。
"""

import random
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol

import httpx

from glance.access.demo import AGENT_BY_KEY, PAGES, PROBES
from glance.access.radar_bots_demo import RADAR_BOTS
from glance.google.fake import DEMO_SITES, demo_domain
from glance.http import ERROR_MESSAGE_MAX, TIMEOUT_SECONDS

API_URL = "https://api.cloudflare.com/client/v4"
GRAPHQL_LIMIT = 10_000  # 1回に返る組み合わせの上限
ACCOUNTS_PER_PAGE = 50  # アカウントの一覧の1ページの件数
MAX_ACCOUNT_PAGES = 20  # アカウントの一覧を読むページの上限（1,000アカウント）
ZONE_LOOKBACK = timedelta(days=7)  # ドメインの一覧に出す、リクエストのあった期間
RADAR_PAGE = 500  # ボットの一覧は1回500件まで
MAX_RADAR_PAGES = 20  # ボットの一覧を読むページの上限（1万件。2026-11-29 は1,612件）


class CloudflareTokenInvalid(Exception):
    """トークンが使えない（間違い・取り消し済み・権限が足りない）。"""


class CloudflareRateLimited(Exception):
    """呼び出しの上限に当たった（5分で300回）。"""


class CloudflareUnavailable(Exception):
    """Cloudflare に届かない、または Cloudflare 側のエラー。"""


@dataclass(frozen=True)
class Zone:
    id: str
    name: str  # ドメイン（いちばんリクエストの多いホスト名。www. は外す）。サイト設定で選ぶ
    account_id: str
    domains: tuple[str, ...]  # このゾーンで見たホスト名（www. は外す）。紐づけたドメインがこの中にあれば、このゾーン


@dataclass(frozen=True)
class Row:
    """1つの組み合わせの回数。at は1時間ごとのときその時の始まり、1日ごとのときは None（聞いた範囲の全部）。"""

    count: int
    at: datetime | None = None
    user_agent: str | None = None
    verified: str | None = None  # verifiedBotCategory。判定が無ければ ""
    path: str | None = None
    status: int | None = None
    action: str | None = None  # securityAction（unknown・block・managed_challenge など）


@dataclass
class Traffic:
    """聞いた範囲の数。totals はステータス・対応ごと、verified はボット判定のあるもの、agents は UA ごと、
    pages はページごと、cross は UA×ページ（ステータスごと）。agents はほぼ全部、pages・cross は多い順に上位だけ。"""

    totals: list[Row] = field(default_factory=list)
    verified: list[Row] = field(default_factory=list)
    agents: list[Row] = field(default_factory=list)
    pages: list[Row] = field(default_factory=list)
    cross: list[Row] = field(default_factory=list)

    def reached_limit(self) -> bool:
        """Cloudflare が1回に返す件数の上限（GRAPHQL_LIMIT）で切れたか。1日ごとのページ・UA×ページを上位だけ持つのは決まりなので、
        そこで切れても数えない（2026-11-29。初めは、1日ごとが上位1,000件で切れるたびに記録していた）。"""
        return any(len(rows) >= GRAPHQL_LIMIT for rows in (self.agents, self.pages, self.cross))


class CloudflareClient(Protocol):
    async def verify(self, token: str) -> None:
        """使えるトークンか確かめる。使えなければ CloudflareTokenInvalid。"""
        ...

    async def zones(self, token: str) -> list[Zone]:
        """トークンで見られるアカウントの、直近7日にリクエストのあったドメイン（ゾーン）。"""
        ...

    async def traffic(
        self, token: str, zone: Zone, start: datetime, end: datetime, *, hourly: bool, top: int
    ) -> Traffic:
        """start から end の手前までの数。hourly なら1時間ごとに分ける。top はページ・UA×ページの上位の件数。"""
        ...

    async def radar_bots(self, token: str) -> list[dict[str, Any]]:
        """Radar のボットの一覧（result.bots のまま。全部）。"""
        ...


def _query(hourly: bool) -> str:
    when = "datetimeHour " if hourly else ""
    base = "zoneTag: $z, datetime_geq: $s, datetime_lt: $e"
    return f"""query ($a: string!, $z: string!, $s: Time!, $e: Time!, $n: uint64!) {{
  viewer {{ accounts(filter: {{accountTag: $a}}) {{
    totals: httpRequestsAdaptiveGroups(limit: {GRAPHQL_LIMIT}, filter: {{{base}}}) {{
      count dimensions {{ {when}edgeResponseStatus securityAction }} }}
    verified: httpRequestsAdaptiveGroups(limit: {GRAPHQL_LIMIT}, filter: {{{base}, verifiedBotCategory_neq: ""}}) {{
      count {"dimensions { datetimeHour }" if hourly else ""} }}
    agents: httpRequestsAdaptiveGroups(limit: {GRAPHQL_LIMIT}, filter: {{{base}}}, orderBy: [count_DESC]) {{
      count dimensions {{ {when}userAgent verifiedBotCategory edgeResponseStatus securityAction }} }}
    pages: httpRequestsAdaptiveGroups(limit: $n, filter: {{{base}}}, orderBy: [count_DESC]) {{
      count dimensions {{ {when}clientRequestPath edgeResponseStatus securityAction }} }}
    cross: httpRequestsAdaptiveGroups(limit: $n, filter: {{{base}}}, orderBy: [count_DESC]) {{
      count dimensions {{ {when}userAgent verifiedBotCategory clientRequestPath edgeResponseStatus }} }}
  }} }}
}}"""


_ZONES_QUERY = """query ($a: string!, $s: Time!, $e: Time!) {
  viewer { accounts(filter: {accountTag: $a}) {
    hosts: httpRequestsAdaptiveGroups(limit: %d, filter: {datetime_geq: $s, datetime_lt: $e}, orderBy: [count_DESC]) {
      count dimensions { zoneTag clientRequestHTTPHost } }
  } }
}""" % GRAPHQL_LIMIT


def domain_of(host: str) -> str:
    return host.lower().removeprefix("www.")


def _row(group: dict[str, Any]) -> Row:
    d = group.get("dimensions") or {}
    hour = d.get("datetimeHour")
    return Row(
        count=int(group["count"]),
        at=datetime.fromisoformat(hour.replace("Z", "+00:00")) if hour else None,
        user_agent=d.get("userAgent"),
        verified=d.get("verifiedBotCategory"),
        path=d.get("clientRequestPath"),
        status=d.get("edgeResponseStatus"),
        action=d.get("securityAction"),
    )


class RealCloudflareClient:
    def __init__(self, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._transport = transport  # テストで差し替える

    async def _call(self, token: str, method: str, path: str, **kwargs: Any) -> dict[str, Any]:
        try:
            async with httpx.AsyncClient(base_url=API_URL, timeout=TIMEOUT_SECONDS, transport=self._transport) as http:
                response = await http.request(method, path, headers={"Authorization": f"Bearer {token}"}, **kwargs)
        except httpx.HTTPError:
            raise CloudflareUnavailable() from None
        if response.status_code in (400, 401, 403):
            raise CloudflareTokenInvalid()
        if response.status_code == 429:
            raise CloudflareRateLimited()
        if response.status_code != 200:
            raise CloudflareUnavailable()
        return response.json()

    async def verify(self, token: str) -> None:
        body = await self._call(token, "GET", "/user/tokens/verify")
        if (body.get("result") or {}).get("status") != "active":
            raise CloudflareTokenInvalid()

    async def _graphql(self, token: str, query: str, variables: dict[str, Any]) -> dict[str, Any]:
        """GraphQL Analytics API に聞き、アカウントの結果（別名ごとの組み合わせ）を返す。"""
        body = await self._call(token, "POST", "/graphql", json={"query": query, "variables": variables})
        if body.get("errors"):
            messages = "; ".join(str(e.get("message", "")) for e in body["errors"])[:ERROR_MESSAGE_MAX]
            if "limit" in messages.lower() and "rate" in messages.lower():
                raise CloudflareRateLimited()
            raise CloudflareUnavailable(messages)
        return body["data"]["viewer"]["accounts"][0]

    async def _accounts(self, token: str) -> list[str]:
        ids: list[str] = []
        for page in range(1, MAX_ACCOUNT_PAGES + 1):
            body = await self._call(token, "GET", "/accounts", params={"per_page": ACCOUNTS_PER_PAGE, "page": page})
            ids.extend(a["id"] for a in body.get("result") or [])
            info = body.get("result_info") or {}
            if page >= int(info.get("total_pages") or 1):
                break
        return ids

    async def zones(self, token: str) -> list[Zone]:
        end = datetime.now(UTC)
        variables = {"s": (end - ZONE_LOOKBACK).isoformat(), "e": end.isoformat()}
        zones: list[Zone] = []
        for account_id in await self._accounts(token):
            groups = (await self._graphql(token, _ZONES_QUERY, {**variables, "a": account_id})).get("hosts") or []
            # 多い順に並んでいるので、ゾーンごとの最初のホスト名がいちばん多い
            hosts: dict[str, dict[str, None]] = {}
            for g in groups:
                d = g.get("dimensions") or {}
                if d.get("zoneTag") and d.get("clientRequestHTTPHost"):
                    hosts.setdefault(d["zoneTag"], {})[domain_of(d["clientRequestHTTPHost"])] = None
            zones.extend(
                Zone(id=zone_id, name=next(iter(names)), account_id=account_id, domains=tuple(names))
                for zone_id, names in hosts.items()
            )
        return sorted(zones, key=lambda z: z.name)

    async def traffic(
        self, token: str, zone: Zone, start: datetime, end: datetime, *, hourly: bool, top: int
    ) -> Traffic:
        variables = {"a": zone.account_id, "z": zone.id, "s": start.isoformat(), "e": end.isoformat(), "n": top}
        groups = await self._graphql(token, _query(hourly), variables)

        def rows(alias: str) -> list[Row]:
            return [_row(g) for g in groups.get(alias) or []]

        return Traffic(totals=rows("totals"), verified=rows("verified"), agents=rows("agents"), pages=rows("pages"), cross=rows("cross"))

    async def radar_bots(self, token: str) -> list[dict[str, Any]]:
        bots: list[dict[str, Any]] = []
        for offset in range(0, MAX_RADAR_PAGES * RADAR_PAGE, RADAR_PAGE):
            body = await self._call(token, "GET", "/radar/bots", params={"limit": RADAR_PAGE, "offset": offset})
            page = (body.get("result") or {}).get("bots") or []
            bots.extend(page)
            if len(page) < RADAR_PAGE:
                break
        return bots


# --- 手元（GLANCE_FAKE_GOOGLE=1）とテストで使うダミー ----------------------------------------------------
# 「bad」で始まるトークンは使えないトークンとして扱う。ドメインはデモと同じ demo-a.example など。
# 数はドメインと時刻から決まる（同じ時刻なら同じ数）。偽の Googlebot・探り回る道具・ブロックした GPTBot を混ぜる。
# ボットの一覧は、デモと同じ写し（glance/access/radar_bots_demo.py）

FAKE_ZONES = [
    Zone(id=f"zone-{pid}", name=demo_domain(name), account_id="account-demo", domains=(demo_domain(name),))
    for pid, name in DEMO_SITES
]

_UA = {key: AGENT_BY_KEY[key].user_agent for key in ("chrome-win", "googlebot", "gptbot", "python-requests", "no-ua")}
_FAKE_AGENTS: Sequence[tuple[str, str, float, int, str]] = (
    # UA、ボット判定、割合、ステータス、対応（デモと同じ UA。Googlebot は、ボット判定のあるものと無いもの）
    (_UA["chrome-win"], "", 0.5, 200, "unknown"),
    (_UA["googlebot"], "Search Engine Crawler", 0.2, 200, "unknown"),
    (_UA["googlebot"], "", 0.05, 404, "unknown"),
    (_UA["gptbot"], "AI Crawler", 0.1, 403, "block"),
    (_UA["python-requests"], "", 0.1, 404, "unknown"),
    (_UA["no-ua"], "", 0.05, 403, "managed_challenge"),
)
# 返したステータスごとの行き先（デモの本物のページと、無いページを探るアクセスの行き先から）
_FAKE_PAGES = {200: [p for p, _ in PAGES[:3]], 403: [p for p, _ in PAGES[:2]], 404: [p for p, _ in PROBES[:2]]}


class FakeCloudflareClient:
    def __init__(self) -> None:
        self.calls = 0  # traffic を呼んだ回数（テスト用）

    async def verify(self, token: str) -> None:
        if token.startswith("bad"):
            raise CloudflareTokenInvalid()

    async def zones(self, token: str) -> list[Zone]:
        await self.verify(token)
        return list(FAKE_ZONES)

    async def traffic(
        self, token: str, zone: Zone, start: datetime, end: datetime, *, hourly: bool, top: int
    ) -> Traffic:
        await self.verify(token)
        self.calls += 1
        hours = [start + timedelta(hours=i) for i in range(int((end - start) / timedelta(hours=1)))]
        out = Traffic()
        per_slot: dict[datetime | None, dict[tuple[int, str], int]] = {}
        for hour in hours:
            base = random.Random(f"{zone.name}:{hour.isoformat()}").randint(200, 400)
            at = hour if hourly else None
            for ua, verified, share, status, action in _FAKE_AGENTS:
                n = round(base * share)
                if n == 0:
                    continue
                out.agents.append(Row(n, at, user_agent=ua, verified=verified, status=status, action=action))
                for path in _FAKE_PAGES[status]:
                    k = n // len(_FAKE_PAGES[status])
                    out.pages.append(Row(k, at, path=path, status=status, action=action))
                    out.cross.append(Row(k, at, user_agent=ua, verified=verified, path=path, status=status))
                slot = per_slot.setdefault(at, {})
                slot[(status, action)] = slot.get((status, action), 0) + n
                if verified:
                    out.verified.append(Row(n, at))
        for at, slot in per_slot.items():
            out.totals.extend(Row(n, at, status=status, action=action) for (status, action), n in slot.items())
        # 1日ごと（at が None）のときは、同じ組み合わせを足し合わせる（本物は Cloudflare が足して返す）
        if not hourly:
            out = Traffic(
                totals=_merge(out.totals), verified=_merge(out.verified), agents=_merge(out.agents),
                pages=_merge(out.pages), cross=_merge(out.cross),
            )
        out.pages = sorted(out.pages, key=lambda r: -r.count)[:top]
        out.cross = sorted(out.cross, key=lambda r: -r.count)[:top]
        return out

    async def radar_bots(self, token: str) -> list[dict[str, Any]]:
        await self.verify(token)
        return list(RADAR_BOTS)


def _merge(rows: list[Row]) -> list[Row]:
    merged: dict[tuple[Any, ...], int] = {}
    for r in rows:
        key = (r.at, r.user_agent, r.verified, r.path, r.status, r.action)
        merged[key] = merged.get(key, 0) + r.count
    return [Row(n, at, user_agent=ua, verified=v, path=p, status=s, action=a) for (at, ua, v, p, s, a), n in merged.items()]
