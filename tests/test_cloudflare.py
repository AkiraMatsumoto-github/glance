"""Cloudflare（アクセスの画面）: トークンと紐づけの API、取り込み（glance.sync.cloudflare）、
貯めた数からの集計（glance.access.service・GET /api/access…）、画面を開いたときの10分ごとの取り込み。"""

import asyncio
import json
from datetime import date, datetime, timedelta
from typing import Any

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from glance.access.bots import NO_UA, OTHER_KEY, crawler_key, short_name
from glance.access.radar_bots_demo import RADAR_BOTS
from glance.access.service import access_crawler, access_crawlers, access_item, access_overview, access_site
from glance.cloudflare import client as cloudflare_client
from glance.cloudflare.client import (
    CloudflareRateLimited,
    CloudflareTokenInvalid,
    CloudflareUnavailable,
    FakeCloudflareClient,
    RealCloudflareClient,
    Row,
    Traffic,
    Zone,
)
from glance.db.models import CfAction
from glance.jst import JST, day_start
from glance.sync import cloudflare as cf
from glance.sync.cloudflare import action_code
from glance.sync.values import LONG_TEXT_BYTES
from tests.conftest import add_site, db_query, make_syncer, other_tenant

NOW = datetime(2026, 11, 20, 15, 30, tzinfo=JST)
TODAY = NOW.date()
TOKEN = "good-token-0123456789abcd"
GPTBOT = "Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko); compatible; GPTBot/1.3; +https://openai.com/gptbot"


async def create_token(client: AsyncClient, name: str = "cf", token: str = TOKEN) -> dict:
    response = await client.post("/api/cloudflare/tokens", json={"name": name, "secret": token})
    assert response.status_code == 201, response.text
    return response.json()


async def linked_site(client: AsyncClient, zone: str = "demo-a.example") -> dict:
    """サイトを追加し、Cloudflare を紐づける。"""
    site = await add_site(client, "900000001")
    token = await create_token(client)
    response = await client.put(f"/api/sites/{site['id']}/cloudflare", json={"token_id": token["id"], "zone": zone})
    assert response.status_code == 204, response.text
    return site


@pytest.fixture(autouse=True)
def no_backoff(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cf, "BACKOFF_SECONDS", 0)


def _count(database_url: str, sql: str) -> int:
    return db_query(database_url, sql)[0][0]


def _tenant(database_url: str) -> int:
    """ログインした人の顧客。"""
    [(tenant_id,)] = db_query(database_url, "SELECT tenant_id FROM users")
    return tenant_id


# --- 小さな部品 ----------------------------------------------------------------------------------


def test_action_code() -> None:
    assert action_code("block") == CfAction.BLOCK
    assert action_code("managed_challenge") == CfAction.CHALLENGE
    assert action_code("jschallenge") == CfAction.CHALLENGE
    # チャレンジを通った・飛ばしたものは、Cloudflare が止めていない
    for action in ("challenge_solved", "challenge_bypassed", "managed_challenge_skipped", "jschallenge_passed", "unknown", "", None):
        assert action_code(action) == CfAction.NONE


def test_crawler_key() -> None:
    assert crawler_key("Google", "Search Engine Crawler") == "Google"
    # 運営会社が空のボットは、一覧に無いボットと同じ（行の印を空にしない）
    assert crawler_key("", "AI Crawler") == OTHER_KEY
    assert crawler_key(None, "AI Crawler") == OTHER_KEY
    assert crawler_key(None, None) is None and crawler_key("", "") is None


def test_short_name() -> None:
    assert short_name("") == NO_UA
    assert short_name(GPTBOT) == "GPTBot/1.3"
    assert short_name("Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:133.0) Gecko/20100101 Firefox/133.0") == "Firefox 133 / Windows"
    assert short_name("python-requests/2.32.3") == "python-requests/2.32.3"
    assert short_name("x" * 300) == "x" * 60


# --- トークンと紐づけの API ---------------------------------------------------------------------


async def test_cloudflare_tokens(logged_in: AsyncClient, database_url: str) -> None:
    bad = await logged_in.post("/api/cloudflare/tokens", json={"name": "cf", "secret": "bad-token-0123456789abcd"})
    assert bad.status_code == 400 and bad.json()["code"] == "invalid_cloudflare_token"

    token = await create_token(logged_in)
    # トークンそのものは返さず、暗号化して持つ
    assert token == {"id": token["id"], "name": "cf", "last4": "abcd"}
    [(stored,)] = db_query(database_url, "SELECT token_encrypted FROM cloudflare_tokens")
    assert TOKEN not in stored
    taken = await logged_in.post("/api/cloudflare/tokens", json={"name": "cf", "secret": TOKEN})
    assert taken.status_code == 409
    assert (await logged_in.get("/api/cloudflare/tokens")).json() == [token]

    # 入れ直し
    assert (await logged_in.put(f"/api/cloudflare/tokens/{token['id']}", json={"secret": "bad-token-0123456789wxyz"})).status_code == 400
    rekeyed = await logged_in.put(f"/api/cloudflare/tokens/{token['id']}", json={"secret": "good-token-0123456789wxyz"})
    assert rekeyed.json()["last4"] == "wxyz"

    zones = await logged_in.get(f"/api/cloudflare/tokens/{token['id']}/zones")
    # 紐づけ先は値と、画面に出す名前の組（Cloudflare はどちらもドメイン）
    assert zones.json() == [{"value": f"demo-{c}.example", "label": f"demo-{c}.example"} for c in "abcde"]

    # ほかの顧客のトークンは、無いのと同じ
    db_query(database_url, "UPDATE cloudflare_tokens SET tenant_id = %s", (other_tenant(database_url),))
    assert (await logged_in.get(f"/api/cloudflare/tokens/{token['id']}/zones")).status_code == 404
    assert (await logged_in.get("/api/cloudflare/tokens")).json() == []


async def test_cloudflare_tokens_require_login(client: AsyncClient) -> None:
    assert (await client.get("/api/cloudflare/tokens")).status_code == 401
    assert (await client.post("/api/cloudflare/tokens", json={"name": "cf", "secret": TOKEN})).status_code == 401


async def test_link_cloudflare(logged_in: AsyncClient) -> None:
    site = await add_site(logged_in, "900000001")
    token = await create_token(logged_in)
    url = f"/api/sites/{site['id']}/cloudflare"
    assert (await logged_in.put(url, json={"zone": "demo-a.example"})).json()["code"] == "key_required"
    unknown = await logged_in.put(url, json={"token_id": token["id"], "zone": "other.example"})
    assert unknown.json()["code"] == "unknown_target"

    assert (await logged_in.put(url, json={"token_id": token["id"], "zone": "demo-a.example"})).status_code == 204
    [listed] = (await logged_in.get("/api/sites")).json()
    assert (listed["links"]["cloudflare_zone"], listed["links"]["cloudflare_token_id"]) == ("demo-a.example", token["id"])

    assert (await logged_in.put(url, json={"zone": None})).status_code == 204
    [listed] = (await logged_in.get("/api/sites")).json()
    assert (listed["links"]["cloudflare_zone"], listed["links"]["cloudflare_token_id"]) == (None, None)


# --- 取り込み -----------------------------------------------------------------------------------


async def test_sync_fills_tables(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await linked_site(logged_in)
    outcomes = await make_syncer(app, NOW).run({"cloudflare"})
    assert {o.table: o.error for o in outcomes} == {"radar_bots": None, "cf_day": None, "cf_hour": None}

    # 1日ごと: 初めは32日分。1時間ごと: 直近48時間（今の時まで）
    assert db_query(database_url, "SELECT count(*), min(at), max(at) FROM cf_site_stats WHERE granularity = 'day'") == [
        (32, day_start(TODAY - timedelta(days=31)), day_start(TODAY))
    ]
    this_hour = NOW.replace(minute=0)
    assert db_query(database_url, "SELECT count(*), min(at), max(at) FROM cf_site_stats WHERE granularity = 'hour'") == [
        (48, this_hour - timedelta(hours=47), this_hour)
    ]
    assert _count(database_url, "SELECT count(*) FROM radar_bots") == len(RADAR_BOTS)

    # 1日ごとと1時間ごとで、同じ日（昨日。48時間の中に丸ごと入る）の数がそろう
    yesterday = day_start(TODAY - timedelta(days=1))
    for column in ("requests", "verified_bots", "status_4xx", "blocked", "challenged"):
        sql = f"SELECT sum({column}) FROM cf_site_stats WHERE granularity = %s AND at >= %s AND at < %s"
        span = (yesterday, yesterday + timedelta(days=1))
        assert db_query(database_url, sql, ("day", *span)) == db_query(database_url, sql, ("hour", *span)), column

    # Cloudflare の対応は、なし・ブロック・チャレンジの3つにまとめる
    actions = db_query(
        database_url,
        "SELECT a.user_agent, s.action FROM cf_agent_stats s JOIN cf_agents a ON a.id = s.agent_id GROUP BY 1, 2 ORDER BY 1",
    )
    assert (GPTBOT, CfAction.BLOCK) in actions and ("", CfAction.CHALLENGE) in actions
    assert _count(database_url, "SELECT count(*) FROM sync_runs WHERE source = 'cloudflare' AND ok") == 3


async def test_sync_continues_from_last_day(
    app: FastAPI, cloudflare: FakeCloudflareClient, logged_in: AsyncClient, database_url: str
) -> None:
    await linked_site(logged_in)
    await make_syncer(app, NOW).run({"cloudflare"})

    # 10分後: 昨日と今日（1日ずつ2回）と、前の時と今の時（まとめて1回）だけを聞く。ボットの一覧は1日たつまで取り直さない
    cloudflare.calls = 0
    outcomes = {o.table: o for o in await make_syncer(app, NOW + timedelta(minutes=10)).run({"cloudflare"})}
    assert set(outcomes) == {"cf_day", "cf_hour"}
    assert cloudflare.calls == 3
    assert (outcomes["cf_hour"].start, outcomes["cf_hour"].end, outcomes["cf_hour"].note) == (TODAY, TODAY, None)
    assert _count(database_url, "SELECT count(*) FROM cf_site_stats WHERE granularity = 'day'") == 32
    assert _count(database_url, "SELECT count(*) FROM cf_site_stats WHERE granularity = 'hour'") == 48

    # 2日後: 取ってある最後の日の前の日から今日まで。1時間ごとは48時間を取り直し（24時間ずつ2回）、古い時は消える。一覧も取り直す
    later = NOW + timedelta(days=2)
    cloudflare.calls = 0
    outcomes = await make_syncer(app, later).run({"cloudflare"})
    assert {o.table for o in outcomes} == {"radar_bots", "cf_day", "cf_hour"}
    assert cloudflare.calls == 4 + 2
    assert db_query(database_url, "SELECT count(*), max(at) FROM cf_site_stats WHERE granularity = 'day'") == [
        (34, day_start(later.date()))
    ]
    assert db_query(database_url, "SELECT count(*), min(at) FROM cf_site_stats WHERE granularity = 'hour'") == [
        (48, later.replace(minute=0) - timedelta(hours=47))
    ]


class FailingOnce(FakeCloudflareClient):
    """ある日の1日ごとの数を1回だけ取れない。上限にも2回当たる。"""

    def __init__(self, fail_day: date) -> None:
        super().__init__()
        self.fail_day = fail_day
        self.limited = 2

    async def traffic(self, token: str, zone: Zone, start: datetime, end: datetime, *, hourly: bool, top: int) -> Traffic:
        if self.limited:
            self.limited -= 1
            raise CloudflareRateLimited()
        if not hourly and start.date() == self.fail_day:
            self.fail_day = date.min
            raise CloudflareUnavailable("down")
        return await super().traffic(token, zone, start, end, hourly=hourly, top=top)


async def test_hourly_notes_when_the_limit_is_reached(
    app: FastAPI, logged_in: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Cloudflare が1回に返す上限まで返ったら、欠けがあると取得ログに残す（取り込みは成功のまま）。
    # 1日ごとのページを上位だけ持つのは決まりなので、そこで切れても残さない（ダミーは、24時間ぶんの UA が144件、1日は6件）
    monkeypatch.setattr(cloudflare_client, "GRAPHQL_LIMIT", 100)
    await linked_site(logged_in)
    outcomes = {o.table: o for o in await make_syncer(app, NOW).run({"cloudflare"})}
    assert outcomes["cf_hour"].error is None and outcomes["cf_hour"].note == cf.LIMIT_NOTE
    assert outcomes["cf_day"].note is None


async def test_sync_stops_at_failure_and_resumes(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await linked_site(logged_in)
    app.state.cloudflare_client = FailingOnce(TODAY - timedelta(days=10))
    # 上限に当たったら待ってやり直す。取れない日があれば、その前の日までで止める（1時間ごとは取る）
    outcomes = {o.table: o for o in await make_syncer(app, NOW).run({"cloudflare"})}
    assert outcomes["cf_day"].error and outcomes["cf_day"].end == TODAY - timedelta(days=11)
    assert outcomes["cf_hour"].error is None
    days = "SELECT count(*), max(at) FROM cf_site_stats WHERE granularity = 'day'"
    assert db_query(database_url, days) == [(21, day_start(TODAY - timedelta(days=11)))]

    # 次の取り込みで、取ってある最後の日の前の日から続ける
    outcomes = {o.table: o for o in await make_syncer(app, NOW + timedelta(minutes=10)).run({"cloudflare"})}
    assert outcomes["cf_day"].error is None and outcomes["cf_day"].start == TODAY - timedelta(days=12)
    assert db_query(database_url, days) == [(32, day_start(TODAY))]


async def test_sync_refuses_tokens_and_zones_it_cannot_use(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await linked_site(logged_in)
    # ほかの顧客のトークン（API は必ず同じ顧客のトークンを書くが、念のため）
    db_query(database_url, "UPDATE cloudflare_tokens SET tenant_id = %s", (other_tenant(database_url),))
    outcomes = await make_syncer(app, NOW).run({"cloudflare"})
    assert outcomes and all("顧客のものではありません" in (o.error or "") for o in outcomes)
    db_query(database_url, "UPDATE cloudflare_tokens SET tenant_id = %s", (_tenant(database_url),))
    # トークンで見られなくなったドメイン
    db_query(database_url, "UPDATE connections SET target = 'gone.example' WHERE source = 'cloudflare'")
    outcomes = await make_syncer(app, NOW).run({"cloudflare"})
    assert outcomes and all("見られないドメイン" in (o.error or "") for o in outcomes)
    assert _count(database_url, "SELECT count(*) FROM cf_site_stats") == 0


class OddAgents(FakeCloudflareClient):
    """4バイトの文字だけの長い UA・NUL を含む UA・長いパスを混ぜる（UA は訪れる人が自由に決められる）。"""

    async def traffic(self, token: str, zone: Zone, start: datetime, end: datetime, *, hourly: bool, top: int) -> Traffic:
        out = await super().traffic(token, zone, start, end, hourly=hourly, top=top)
        at = start if hourly else None
        for ua in ("😀" * 800, "bad\x00agent"):
            out.agents.append(Row(3, at, user_agent=ua, verified="", status=200, action="unknown"))
            out.cross.append(Row(3, at, user_agent=ua, verified="", path="/" + "漢" * 2000, status=200))
        out.pages.append(Row(3, at, path="/" + "漢" * 2000, status=200, action="unknown"))
        return out


async def test_sync_keeps_long_and_odd_user_agents(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    # 一意の索引に入らない長さ・DB に入らない NUL でも、切って（除いて）入れ、取り込みを止めない（2026-11-29 レビューの対応）
    app.state.cloudflare_client = OddAgents()
    await linked_site(logged_in)
    outcomes = await make_syncer(app, NOW).run({"cloudflare"})
    assert all(o.error is None for o in outcomes)
    assert db_query(
        database_url, "SELECT max(octet_length(user_agent)), bool_or(user_agent LIKE '%%badagent%%') FROM cf_agents"
    ) == [(LONG_TEXT_BYTES - LONG_TEXT_BYTES % 4, True)]
    assert db_query(database_url, "SELECT max(octet_length(path)) <= %s FROM cf_paths", (LONG_TEXT_BYTES,)) == [(True,)]


class RelinkedMidway(FakeCloudflareClient):
    """5日目を聞いたところで、サイト設定で別のドメインに付け替えられる（前のドメインの数は消される）。"""

    def __init__(self, database_url: str) -> None:
        super().__init__()
        self.database_url = database_url

    async def traffic(self, token: str, zone: Zone, start: datetime, end: datetime, *, hourly: bool, top: int) -> Traffic:
        out = await super().traffic(token, zone, start, end, hourly=hourly, top=top)
        if self.calls == 5:
            db_query(self.database_url, "UPDATE connections SET target = 'demo-b.example' WHERE source = 'cloudflare'")
            db_query(self.database_url, "DELETE FROM cf_site_stats")
        return out


async def test_relinking_during_sync_does_not_keep_old_numbers(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    app.state.cloudflare_client = RelinkedMidway(database_url)
    await linked_site(logged_in)
    outcomes = {o.table: o for o in await make_syncer(app, NOW).run({"cloudflare"})}
    # 付け替えた後は、前のドメインの数を書かずに止める
    assert "紐づけ先が変わった" in (outcomes["cf_day"].error or "")
    assert "紐づけ先が変わった" in (outcomes["cf_hour"].error or "")
    assert _count(database_url, "SELECT count(*) FROM cf_site_stats") == 0


class NoRadar(FakeCloudflareClient):
    """トークンに Radar の権限が無い（ボットの一覧だけ取れない）。"""

    async def radar_bots(self, token: str) -> list[dict[str, Any]]:
        raise CloudflareTokenInvalid()


async def test_radar_is_tried_once_a_day(app: FastAPI, logged_in: AsyncClient) -> None:
    app.state.cloudflare_client = NoRadar()
    await linked_site(logged_in)
    outcomes = {o.table: o for o in await make_syncer(app, NOW).run({"cloudflare"})}
    # 一覧が取れなくても数は取る。失敗しても、試すのは1日1回
    assert outcomes["radar_bots"].error and outcomes["cf_day"].error is None
    assert "radar_bots" not in {o.table for o in await make_syncer(app, NOW + timedelta(minutes=10)).run({"cloudflare"})}
    assert "radar_bots" in {o.table for o in await make_syncer(app, NOW + timedelta(days=1)).run({"cloudflare"})}


async def test_relinking_to_another_zone_refetches(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    await make_syncer(app, NOW).run({"cloudflare"})
    assert _count(database_url, "SELECT count(*) FROM cf_site_stats") > 0
    [token] = (await logged_in.get("/api/cloudflare/tokens")).json()
    await logged_in.put(f"/api/sites/{site['id']}/cloudflare", json={"token_id": token["id"], "zone": "demo-b.example"})
    assert _count(database_url, "SELECT count(*) FROM cf_site_stats") == 0
    assert _count(database_url, "SELECT count(*) FROM sync_runs WHERE source = 'cloudflare'") == 0


async def test_open_syncs_cloudflare_every_ten_minutes(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await linked_site(logged_in)
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == ["cloudflare", "ga4"]
    await app.state.auto_sync.wait()
    runs = "SELECT count(*) FROM sync_runs WHERE source = 'cloudflare'"
    first = _count(database_url, runs)
    assert first == 3

    # 10分たつまでは取り直さない（GA4 は1日1回なので、Cloudflare の取得ログだけ古くする）
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == []
    db_query(database_url, "UPDATE sync_runs SET started_at = started_at - interval '11 minutes' WHERE source = 'cloudflare'")
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == ["cloudflare"]
    await app.state.auto_sync.wait()
    assert _count(database_url, runs) == first + 2  # 1日ごと・1時間ごと（ボットの一覧は1日1回）



class NoPermission(FakeCloudflareClient):
    """権限の足りないトークン（数を聞くと断られる）。"""

    async def traffic(self, token: str, zone: Zone, start: datetime, end: datetime, *, hourly: bool, top: int) -> Traffic:
        raise CloudflareTokenInvalid()

async def test_refresh_skips_finished_links(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    await logged_in.post("/api/sync", json={})
    await app.state.auto_sync.wait()
    runs = "SELECT count(*) FROM sync_runs WHERE source = 'cloudflare'"
    first = _count(database_url, runs)
    # 10分以内に取り終えていれば、「更新」でも同じ数を取り直さない
    assert (await logged_in.post("/api/sync/refresh", json={"sources": ["cloudflare"]})).json()["running"] == []
    # 表のどれかの最後の回が失敗していれば、取り直す
    db_query(
        database_url,
        "INSERT INTO sync_runs (site_id, source, table_name, target, rows, ok, error, started_at)"
        " VALUES (%s, 'cloudflare', 'cf_hour', 'demo-a.example', 0, false, 'x', now())",
        (site["id"],),
    )
    assert (await logged_in.post("/api/sync/refresh", json={"sources": ["cloudflare"]})).json()["running"] == ["cloudflare"]
    await app.state.auto_sync.wait()
    assert _count(database_url, runs) == first + 1 + 2  # 入れた失敗の1回と、取り直した1日ごと・1時間ごと
    # 失敗の後に成功していれば、取り終えたとみる
    assert (await logged_in.post("/api/sync/refresh", json={"sources": ["cloudflare"]})).json()["running"] == []


async def test_refresh_retries_after_failure(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    # トークンの権限が足りずに失敗した後、直して「更新」を押すと、10分待たずに取り直す（2026-11-30 利用者の指摘）
    await linked_site(logged_in)
    good = app.state.cloudflare_client
    app.state.cloudflare_client = NoPermission()
    await logged_in.post("/api/sync", json={})
    await app.state.auto_sync.wait()
    assert _count(database_url, "SELECT count(*) FROM cf_site_stats") == 0
    app.state.cloudflare_client = good
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == []
    assert (await logged_in.post("/api/sync/refresh", json={"sources": ["cloudflare"]})).json()["running"] == ["cloudflare"]
    await app.state.auto_sync.wait()
    assert _count(database_url, "SELECT count(*) FROM cf_site_stats") > 0


async def test_refresh_needs_sources_and_login(client: AsyncClient, logged_in: AsyncClient) -> None:
    assert (await logged_in.post("/api/sync/refresh", json={"sources": []})).status_code == 422
    assert (await logged_in.post("/api/sync/refresh", json={"sources": ["realtime"]})).status_code == 422
    # 紐づけが無ければ何も始めない
    assert (await logged_in.post("/api/sync/refresh", json={"sources": ["cloudflare"]})).json()["running"] == []
    client.cookies.clear()
    assert (await client.post("/api/sync/refresh", json={"sources": ["cloudflare"]})).status_code == 401

class Gated(FakeCloudflareClient):
    """数を聞くと、gate が開くまで待つ（取り込み中のままにする）。"""

    def __init__(self) -> None:
        super().__init__()
        self.gate = asyncio.Event()

    async def traffic(self, token: str, zone: Zone, start: datetime, end: datetime, *, hourly: bool, top: int) -> Traffic:
        await self.gate.wait()
        return await super().traffic(token, zone, start, end, hourly=hourly, top=top)


async def _wait_until(client: AsyncClient, running: list[str]) -> None:
    for _ in range(200):
        if (await client.get("/api/sync")).json()["running"] == running:
            return
        await asyncio.sleep(0.05)
    raise AssertionError(f"取り込み中のソースが {running} になりません")


async def test_open_syncs_each_source_separately(app: FastAPI, logged_in: AsyncClient) -> None:
    gated = Gated()
    app.state.cloudflare_client = gated
    await linked_site(logged_in)
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == ["cloudflare", "ga4"]
    await _wait_until(logged_in, ["cloudflare"])
    # Cloudflare の取り込み中でも、新しく紐づけた Search Console（と、追加したサイトの GA4）は待たずに始める。様子はソースごとに返す
    await add_site(logged_in, "900000002", "sc-domain:logishift.example")
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == ["gsc", "cloudflare", "ga4"]
    await _wait_until(logged_in, ["cloudflare"])
    # 動いている Cloudflare は、重ねて始めない
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == ["cloudflare"]
    gated.gate.set()
    await app.state.auto_sync.wait()
    assert (await logged_in.get("/api/sync")).json()["running"] == []


# --- 貯めた数からの集計 -----------------------------------------------------------------------------


async def test_access_from_stored_numbers(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    await make_syncer(app, NOW).run({"cloudflare"})
    tenant = _tenant(database_url)
    async with app.state.sessionmaker() as db:
        # 全サイトの様子: 直近24時間は1時間ごと、7日・30日は1日ごと
        day = await access_overview(db, tenant, "last_24_hours", "previous_period", 0, NOW)
        assert (day.bucket, len(day.sites[0].series), len(day.sites[0].compare_series or [])) == ("hour", 24, 24)
        s = day.sites[0]
        assert s.totals.requests == sum(p.requests for p in s.series) > 0
        assert s.compare_totals and s.compare_totals.requests > 0
        assert day.fetched_at is not None
        week = await access_overview(db, tenant, "last_7_days", "none", 0, NOW)
        assert (week.bucket, [p.time for p in week.sites[0].series][0], week.compare) == (
            "day",
            day_start(TODAY - timedelta(days=6)),
            None,
        )

        # 1つのサイトの表。Radar の一覧で、ボットと運営会社を引く
        detail = await access_site(db, tenant, site["id"], "last_24_hours", "previous_period", 0, NOW)
        assert detail is not None
        rows = {(r.name, r.verified): r for r in detail.agents}
        assert [r.requests for r in detail.agents] == sorted((r.requests for r in detail.agents), reverse=True)
        assert ("Googlebot/2.1", "Search Engine Crawler") in rows and ("Googlebot/2.1", None) in rows
        gpt = rows[("GPTBot/1.3", "AI Crawler")]
        assert gpt.blocked == gpt.status_403 == gpt.requests
        assert rows[(NO_UA, None)].challenged == rows[(NO_UA, None)].requests
        assert {p.path for p in detail.pages if p.status_404} == {"/wp-login.php", "/.env"}

        # 行を押したときの中身
        item = await access_item(db, tenant, site["id"], "agent", gpt.key, "last_24_hours", "previous_period", 0, NOW)
        assert item is not None and item.totals.requests == gpt.requests
        assert [(st.status, st.action) for st in item.statuses] == [(403, "block")]
        assert {p.status for p in item.pages} == {403} and len(item.series) == 24
        assert item.first_seen == NOW.replace(minute=0) - timedelta(hours=23) and item.last_seen == NOW.replace(minute=0)
        page = await access_item(db, tenant, site["id"], "page", "/wp-login.php", "last_7_days", "previous_period", 0, NOW)
        assert page is not None and {a.name for a in page.agents} == {"python-requests/2.32.3", "Googlebot/2.1"}
        assert [st.status for st in page.statuses] == [404]
        for kind, value in (("agent", "999999"), ("agent", "abc"), ("page", "/nothing")):
            assert await access_item(db, tenant, site["id"], kind, value, "last_24_hours", "none", 0, NOW) is None

        # クローラー（運営会社ごと）。Googlebot と名乗る判定なしの分は、Google の「判定なし」に入る
        crawlers = await access_crawlers(db, tenant, "last_24_hours", "previous_period", 0, NOW)
        assert [c.key for c in crawlers.crawlers] == ["Google", "OpenAI"]
        google_site = crawlers.crawlers[0].sites[0]
        assert 0 < google_site.unverified_requests < google_site.requests and google_site.compare is not None
        crawler = await access_crawler(db, tenant, "Google", [site["id"]], "last_24_hours", "previous_period", 0, NOW)
        assert crawler is not None and len(crawler.agents) == 2 and len(crawler.sites[0].series) == 24
        assert sum(p.requests for p in crawler.sites[0].series) == crawler.totals.requests
        assert {st.status for st in crawler.statuses} == {200, 404}
        assert await access_crawler(db, tenant, "Nobody", [site["id"]], "last_24_hours", "none", 0, NOW) is None


async def test_access_api(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    empty = (await logged_in.get("/api/access")).json()
    assert (empty["sites"], empty["fetched_at"]) == ([], None)

    site = await linked_site(logged_in)
    await make_syncer(app, datetime.now(JST)).run({"cloudflare"})
    overview = (await logged_in.get("/api/access", params={"period": "last_7_days"})).json()
    assert [s["site_id"] for s in overview["sites"]] == [site["id"]] and overview["bucket"] == "day"
    detail = (await logged_in.get(f"/api/access/sites/{site['id']}")).json()
    key = detail["agents"][0]["key"]
    item = await logged_in.get(f"/api/access/sites/{site['id']}/item", params={"kind": "agent", "value": key})
    assert item.status_code == 200 and item.json()["title"] == detail["agents"][0]["name"]
    crawlers = (await logged_in.get("/api/access/crawlers")).json()
    assert [s["site_id"] for s in crawlers["crawlers"][0]["sites"]] == [site["id"]]
    crawler_params = {"key": crawlers["crawlers"][0]["key"], "sites": [site["id"]]}
    crawler = await logged_in.get("/api/access/crawlers/item", params=crawler_params)
    assert crawler.status_code == 200

    # 紐づけていないサイト・ほかの顧客のサイトは、無いのと同じ
    other = await add_site(logged_in, "900000002")
    assert (await logged_in.get(f"/api/access/sites/{other['id']}")).status_code == 404
    unlinked = {**crawler_params, "sites": [site["id"], other["id"]]}
    assert (await logged_in.get("/api/access/crawlers/item", params=unlinked)).status_code == 404
    db_query(database_url, "UPDATE sites SET tenant_id = %s WHERE id = %s", (other_tenant(database_url), site["id"]))
    assert (await logged_in.get(f"/api/access/sites/{site['id']}")).status_code == 404
    assert (await logged_in.get("/api/access")).json()["sites"] == []


async def test_access_odd_ids(app: FastAPI, logged_in: AsyncClient) -> None:
    # DB の番号の範囲の外・番号でない印は、DB に渡さない（500 にしない）
    site = await linked_site(logged_in)
    await make_syncer(app, datetime.now(JST)).run({"cloudflare"})
    item = f"/api/access/sites/{site['id']}/item"
    for value in ("²", "99999999999", "0"):
        assert (await logged_in.get(item, params={"kind": "agent", "value": value})).status_code == 404, value
    huge = 99_999_999_999
    assert (await logged_in.get(f"/api/access/sites/{huge}")).status_code == 422
    assert (await logged_in.get(f"/api/cloudflare/tokens/{huge}/zones")).status_code == 422
    assert (await logged_in.put(f"/api/cloudflare/tokens/{huge}", json={"secret": TOKEN})).status_code == 422
    link = await logged_in.put(f"/api/sites/{site['id']}/cloudflare", json={"token_id": huge, "zone": "demo-a.example"})
    assert link.status_code == 422


async def test_access_requires_login(client: AsyncClient) -> None:
    for url in ("/api/access", "/api/access/sites/1", "/api/access/sites/1/item?kind=page&value=/", "/api/access/crawlers",
                "/api/access/crawlers/item?key=Google&sites=1"):
        assert (await client.get(url)).status_code == 401, url


# --- 本物の Cloudflare のクライアント（通信は差し替える）------------------------------------------------


async def test_real_cloudflare_client() -> None:
    seen: list[tuple[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        token = request.headers["Authorization"].removeprefix("Bearer ")
        seen.append((request.url.path, token))
        assert token not in str(request.url)  # トークンは URL に出さない
        if token == "bad":
            return httpx.Response(401, json={"success": False})
        if token == "busy":
            return httpx.Response(429)
        if request.url.path.endswith("/user/tokens/verify"):
            return httpx.Response(200, json={"result": {"status": "active"}})
        if request.url.path.endswith("/zones"):
            page = int(request.url.params["page"])
            zone = {"id": f"z{page}", "name": f"site{page}.example", "account": {"id": "acc"}}
            return httpx.Response(200, json={"result": [zone], "result_info": {"total_pages": 2}})
        if request.url.path.endswith("/graphql"):
            body = json.loads(request.content)
            assert body["variables"]["n"] == 10 and "datetimeHour" in body["query"]
            group = {"count": 5, "dimensions": {"datetimeHour": "2026-11-20T06:00:00Z", "userAgent": "curl/8", "verifiedBotCategory": "",
                                                 "edgeResponseStatus": 404, "securityAction": "unknown"}}
            return httpx.Response(200, json={"data": {"viewer": {"accounts": [{"agents": [group]}]}}})
        return httpx.Response(404)

    client = RealCloudflareClient(transport=httpx.MockTransport(handler))
    await client.verify("good")
    zones = await client.zones("good")
    assert [(z.id, z.name, z.account_id) for z in zones] == [("z1", "site1.example", "acc"), ("z2", "site2.example", "acc")]
    traffic = await client.traffic("good", zones[0], NOW, NOW + timedelta(hours=24), hourly=True, top=10)
    [row] = traffic.agents
    assert (row.count, row.at, row.user_agent, row.status) == (5, datetime(2026, 11, 20, 15, tzinfo=JST), "curl/8", 404)
    with pytest.raises(CloudflareTokenInvalid):
        await client.zones("bad")
    with pytest.raises(CloudflareRateLimited):
        await client.verify("busy")


async def test_concurrent_cloudflare_syncs_do_not_collide(app: FastAPI, logged_in: AsyncClient) -> None:
    # 画面を開いたときの取り込みと、手で動かすコマンドが、同じサイトを同時に取っても、同じ区切りの行は重ならない
    await linked_site(logged_in)
    first, second = await asyncio.gather(make_syncer(app, NOW).run({"cloudflare"}), make_syncer(app, NOW).run({"cloudflare"}))
    assert all(o.error is None for o in [*first, *second]), [o.error for o in [*first, *second]]
