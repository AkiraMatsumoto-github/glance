import asyncio

import pytest
from httpx import AsyncClient

from glance.google.fake import ERROR_PROPERTY_ID, FakeGoogleClient
from glance.google.client import GooglePermissionDenied, GoogleQuotaExceeded, MinuteRow, ReauthRequired
from glance.realtime import routes as realtime_routes
from tests.conftest import add_site, db_query, other_tenant


async def test_requires_login(client: AsyncClient) -> None:
    assert (await client.get("/api/realtime")).status_code == 401


async def test_no_sites(logged_in: AsyncClient) -> None:
    body = (await logged_in.get("/api/realtime")).json()
    assert body["sites"] == []
    assert body["fetched_at"].endswith("+09:00")


async def test_sites_in_order_with_filled_minutes(logged_in: AsyncClient) -> None:
    await add_site(logged_in, "900000001")
    await add_site(logged_in, "900000002")
    body = (await logged_in.get("/api/realtime")).json()
    assert [s["name"] for s in body["sites"]] == ["LogiShift", "TechShift"]
    for site in body["sites"]:
        assert site["status"] == "ok"
        assert [m["minutes_ago"] for m in site["per_minute"]] == list(range(29, -1, -1))
        assert len(site["top_pages"]) <= 20


async def test_device_and_country_breakdowns(logged_in: AsyncClient) -> None:
    await add_site(logged_in, "900000001")
    site = (await logged_in.get("/api/realtime")).json()["sites"][0]
    devices = {d["key"] for d in site["devices"]}
    assert devices <= {"mobile", "desktop", "tablet"} and "mobile" in devices
    countries = site["countries"]
    assert 0 < len(countries) <= 10
    assert countries[0]["key"] == "JP"
    assert [c["active_users"] for c in countries] == sorted((c["active_users"] for c in countries), reverse=True)
    # デバイス・国はユーザーの属性なので UU だけ
    for row in site["devices"] + countries:
        assert set(row) == {"key", "active_users"}


async def test_events(logged_in: AsyncClient) -> None:
    await add_site(logged_in, "900000001")
    site = (await logged_in.get("/api/realtime")).json()["sites"][0]
    events = site["events"]
    assert 0 < len(events) <= 20
    assert set(events[0]) == {"name", "event_count"}
    assert [e["event_count"] for e in events] == sorted((e["event_count"] for e in events), reverse=True)
    # page_view の回数は PV と同じ
    page_view = next(e for e in events if e["name"] == "page_view")
    assert page_view["event_count"] == site["last_30_min"]["page_views"]


async def test_failed_site_does_not_break_others(logged_in: AsyncClient) -> None:
    await add_site(logged_in, "900000001")
    await add_site(logged_in, ERROR_PROPERTY_ID)
    body = (await logged_in.get("/api/realtime")).json()
    ok, failed = body["sites"]
    assert ok["status"] == "ok"
    assert failed == {"site_id": failed["site_id"], "name": failed["name"], "status": "error", "error": "timeout"}
    assert set(body) == {"fetched_at", "sites"}


class SparseFake(FakeGoogleClient):
    """値のない分を抜いた分ごとの行を返す。"""

    async def realtime_per_minute(self, property_id: str) -> list[MinuteRow]:
        return [MinuteRow(0, 5, 3), MinuteRow(10, 2, 2)]


@pytest.mark.parametrize("google", [SparseFake(latency=(0, 0))])
async def test_missing_minutes_are_zero(logged_in: AsyncClient) -> None:
    await add_site(logged_in, "900000001")
    minutes = (await logged_in.get("/api/realtime")).json()["sites"][0]["per_minute"]
    values = {m["minutes_ago"]: (m["page_views"], m["active_users"]) for m in minutes}
    assert values[0] == (5, 3)
    assert values[10] == (2, 2)
    assert values[1] == (0, 0)


class RaisingFake(FakeGoogleClient):
    def __init__(self, error: BaseException) -> None:
        super().__init__(latency=(0, 0))
        self.error = error

    async def realtime_top_pages(self, property_id: str, limit: int):  # type: ignore[no-untyped-def]
        raise self.error


@pytest.mark.parametrize(
    ("google", "code"),
    [
        (RaisingFake(GooglePermissionDenied()), "permission_denied"),
        (RaisingFake(GoogleQuotaExceeded()), "quota"),
        (RaisingFake(RuntimeError("boom")), "error"),
    ],
)
async def test_error_kinds(logged_in: AsyncClient, code: str) -> None:
    await add_site(logged_in, "900000001")
    site = (await logged_in.get("/api/realtime")).json()["sites"][0]
    assert site["status"] == "error"
    assert site["error"] == code


@pytest.mark.parametrize("google", [RaisingFake(ReauthRequired())])
async def test_reauth_required(logged_in: AsyncClient) -> None:
    await add_site(logged_in, "900000001")
    response = await logged_in.get("/api/realtime")
    assert response.status_code == 401
    assert response.json()["code"] == "reauth_required"


class SlowFake(FakeGoogleClient):
    async def realtime_totals(self, property_id: str):  # type: ignore[no-untyped-def]
        await asyncio.sleep(5)
        return await super().realtime_totals(property_id)


@pytest.mark.parametrize("google", [SlowFake(latency=(0, 0))])
async def test_slow_site_times_out(logged_in: AsyncClient, caplog: pytest.LogCaptureFixture) -> None:
    await add_site(logged_in, "900000001")
    site = (await logged_in.get("/api/realtime")).json()["sites"][0]
    assert site["error"] == "timeout"
    # 時間切れは API のログに残す（どれくらい起きているかを後から数えるため。2026-11-30）
    assert f"リアルタイムが時間切れになった: site_id={site['site_id']}" in caplog.text


async def test_demo_needs_no_login_and_touches_no_data(
    client: AsyncClient, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # デモのダミーは、本物らしく0.1〜0.5秒待ってから返す。テストのアプリは時間切れを0.5秒にしているので、
    # 待ち時間が近いと、たまに時間切れになって落ちていた（2026-11-29）。このテストでは待たせない
    monkeypatch.setattr(realtime_routes, "_demo_client", FakeGoogleClient(latency=(0, 0)))
    response = await client.get("/api/demo/realtime")
    assert response.status_code == 200
    body = response.json()
    assert [s["name"] for s in body["sites"]] == ["デモサイト A", "デモサイト B", "デモサイト C", "デモサイト D", "デモサイト E"]
    assert all(s["status"] == "ok" for s in body["sites"])
    assert response.headers["cache-control"] == "no-store"
    assert db_query(database_url, "SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM sites)") == [(0, 0)]


async def test_other_tenant_sites_are_not_fetched(logged_in: AsyncClient, database_url: str) -> None:
    await add_site(logged_in, "900000001")
    other = other_tenant(database_url)
    db_query(database_url, "UPDATE sites SET tenant_id = %s", (other,))
    assert (await logged_in.get("/api/realtime")).json()["sites"] == []
