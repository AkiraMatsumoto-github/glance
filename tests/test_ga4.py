"""GA4 の画面のデモの API（GET /api/demo/ga4…。glance/ga4/）と、本物と共通の組み立て（glance/ga4/build.py）。"""

from datetime import date

import pytest
from httpx import AsyncClient

from glance.ga4 import build
from glance.ga4.build import RowCount
from glance.ga4.schemas import OTHER, Ga4Counts
from glance.periods import PeriodError, Range
from glance.query import SHORT_TEXT_MAX_LENGTH
from glance.report import TOP
from tests.conftest import db_query

SITES = ["デモサイト A", "デモサイト B", "デモサイト C", "デモサイト D", "デモサイト E"]
UNTIL = date(2026, 11, 29)


async def test_demo_overview_needs_no_login_and_touches_no_data(client: AsyncClient, database_url: str) -> None:
    response = await client.get("/api/demo/ga4?period=last_28_days&compare=previous_period")
    assert response.status_code == 200
    body = response.json()
    assert body["bucket"] == "day"
    assert [s["name"] for s in body["sites"]] == SITES
    site = body["sites"][0]
    assert len(site["series"]) == len(site["compare_series"]) == 28
    assert set(site["totals"]) == {"page_views", "sessions", "users", "engagement_seconds"}
    assert set(site["series"][0]) == {"time", "page_views", "sessions", "engagement_seconds"}
    assert set(body["channels"][0]["totals"]) == {"sessions", "page_views", "engagement_seconds"}
    # チャネル・参照元/メディアは多い順で、全サイトの列を持つ
    for flows in (body["channels"], body["source_medium"]):
        sessions = [c["totals"]["sessions"] for c in flows]
        assert sessions == sorted(sessions, reverse=True)
        assert all([s["site_id"] for s in c["sites"]] == [1, 2, 3, 4, 5] for c in flows)
    assert body["source_medium"][0]["key"] == "google / organic"
    assert set(body["shares"][0]) == {"site_id", "device", "new_vs_returning"}
    assert db_query(database_url, "SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM sites)") == [(0, 0)]


async def test_demo_filters_reduce_numbers(client: AsyncClient) -> None:
    def total(body: dict) -> int:
        return sum(s["totals"]["sessions"] for s in body["sites"])

    url = "/api/demo/ga4?compare=none"
    every = (await client.get(f"{url}&language=all&exclude_no_landing=false")).json()
    japanese = (await client.get(f"{url}&language=japanese")).json()
    others = (await client.get(f"{url}&language=not_japanese&exclude_no_landing=false")).json()
    english = (await client.get(f"{url}&language=English&exclude_no_landing=false")).json()
    assert total(japanese) < total(every)
    assert total(english) < total(others) < total(every)
    assert every["compare"] is None and every["sites"][0]["compare_totals"] is None
    assert "Japanese" in every["languages"]
    # 長すぎる言語の名前は断る
    assert (await client.get(f"{url}&language={'x' * (SHORT_TEXT_MAX_LENGTH + 1)}")).status_code == 422


async def test_demo_hourly_only_within_hourly_days(client: AsyncClient) -> None:
    week = (await client.get("/api/demo/ga4?bucket=hour&period=last_7_days")).json()
    site = week["sites"][0]
    assert len(site["series"]) == len(site["compare_series"]) == 7 * 24
    assert week["period"]["start"] >= week["hourly_from"]
    # 直近28日を前の期間と比べると、比べる期間の1時間ごとの数字が無い
    response = await client.get("/api/demo/ga4?bucket=hour&period=last_28_days")
    assert response.status_code == 400
    assert response.json()["code"] == "invalid_period"
    # 比べなくても、28日は14日に収まらない
    assert (await client.get("/api/demo/ga4?bucket=hour&period=last_28_days&compare=none")).status_code == 400
    assert (await client.get("/api/demo/ga4?bucket=hour&period=last_7_days&compare=previous_year")).status_code == 400


async def test_demo_rows(client: AsyncClient) -> None:
    body = (await client.get("/api/demo/ga4/rows?kind=landing")).json()
    rows = body["rows"]
    assert body["kind"] == "landing"
    assert len(rows) == TOP + 1
    assert rows[-1]["key"] == OTHER and rows[-1]["site_id"] is None
    values = [r["value"] for r in rows[:-1]]
    assert values == sorted(values, reverse=True)
    assert {r["site_id"] for r in rows[:-1]} > {1, 2}
    assert rows[0]["title"] and rows[0]["page_views"] is not None and rows[0]["engagement_seconds"] is not None
    # ランディングページなしを除かなければ、(not set) の行が出る
    with_no_landing = (await client.get("/api/demo/ga4/rows?kind=landing&exclude_no_landing=false")).json()
    assert any(r["key"] == "(not set)" for r in with_no_landing["rows"])
    assert not any(r["key"] == "(not set)" for r in rows)

    one = (await client.get("/api/demo/ga4/rows?kind=country&site=2&compare=none")).json()["rows"]
    assert {r["site_id"] for r in one} == {2}
    assert one[0]["key"] == "JP" and one[0]["compare_value"] is None
    events = (await client.get("/api/demo/ga4/rows?kind=event&site=1")).json()["rows"]
    assert events[0]["page_views"] is None and events[0]["title"] is None

    assert (await client.get("/api/demo/ga4/rows?kind=landing&site=9")).status_code == 404
    assert (await client.get("/api/demo/ga4/rows?kind=items")).status_code == 422



async def test_demo_flow_item(client: AsyncClient) -> None:
    url = "/api/demo/ga4/flows/item"
    overview = (await client.get("/api/demo/ga4?period=last_7_days")).json()
    channel = overview["channels"][0]
    item = (await client.get(url, params={"kind": "channel", "key": channel["key"], "period": "last_7_days"})).json()
    # 中身の合計は表の行と同じで、サイトごとの推移を足すと合計になる
    assert item["totals"] == channel["totals"]
    assert sum(p["sessions"] for s in item["sites"] for p in s["series"]) == item["totals"]["sessions"]
    assert [s["name"] for s in item["sites"]] == SITES
    assert len(item["sites"][0]["series"]) == len(item["sites"][0]["compare_series"]) == 7
    # ランディングページは全サイトの表と同じ形（多い順に TOP 件と (その他)）
    assert item["landing"][-1]["key"] == OTHER
    assert item["landing"][0]["engagement_seconds"] is not None

    source = overview["source_medium"][0]["key"]
    hourly = (await client.get(url, params={"kind": "source_medium", "key": source, "period": "last_7_days", "bucket": "hour"})).json()
    assert hourly["bucket"] == "hour" and len(hourly["sites"][0]["series"]) == 7 * 24
    # AI Assistant は 2026-05-13 から。前年と比べると、比べる期間には無い
    ai = (await client.get(url, params={"kind": "channel", "key": "AI Assistant", "compare": "previous_year"})).json()
    assert ai["compare_totals"]["sessions"] == 0
    assert (await client.get(url, params={"kind": "channel", "key": "Nothing"})).status_code == 404
    assert (await client.get(url, params={"kind": "device", "key": "mobile"})).status_code == 422

def test_language_matches() -> None:
    assert build.language_matches("all", "English")
    assert build.language_matches("japanese", "Japanese") and not build.language_matches("japanese", "English")
    assert build.language_matches("not_japanese", "(other)") and not build.language_matches("not_japanese", "Japanese")
    assert build.language_matches("English", "English") and not build.language_matches("English", "Chinese")


def test_check_bucket() -> None:
    week = Range(date(2026, 11, 23), UNTIL)
    before = Range(date(2026, 11, 16), date(2026, 11, 22))
    build.check_bucket("hour", UNTIL, week, before)
    build.check_bucket("day", UNTIL, Range(date(2025, 1, 1), UNTIL), None)
    # 1時間ごとの数字は、data_until の13日前（14日分）から
    assert build.hourly_from(UNTIL) == date(2026, 11, 16)
    build.check_bucket("hour", UNTIL, Range(date(2026, 11, 16), UNTIL), None)
    with pytest.raises(PeriodError):
        build.check_bucket("hour", UNTIL, Range(date(2026, 11, 15), UNTIL), None)
    with pytest.raises(PeriodError):
        build.check_bucket("hour", UNTIL, week, Range(date(2025, 11, 23), date(2025, 11, 29)))


def test_rows_merge_other_and_compare() -> None:
    counts = [
        RowCount(1, "/a", "A", 10, 5, 1),
        RowCount(2, "/a", "A2", 30, 6, 0),
        RowCount(1, OTHER, None, 4, 2, 0),
        RowCount(2, OTHER, None, 6, 3, 1),
        RowCount(1, "/zero", None, 0, 0, 0),
    ]
    rows = build.rows("landing", counts, {(1, "/a"): 7, (1, OTHER): 2, (2, OTHER): 1}).rows
    assert [(r.site_id, r.key, r.value, r.compare_value) for r in rows] == [
        (2, "/a", 30, 0),  # 比べる期間に無ければ 0
        (1, "/a", 10, 7),
        (None, OTHER, 10, 3),  # どのサイトの分も足す。0 の行は出さない
    ]
    assert rows[-1].page_views == 5 and rows[-1].engagement_seconds == 1
    assert all(r.compare_value is None for r in build.rows("landing", counts, None).rows)


def test_flow_rows_fill_missing_sites_and_cut() -> None:
    now = {1: {"Direct": Ga4Counts(sessions=3, page_views=4, engagement_seconds=90)}, 2: {}}
    rows = build.flow_rows([1, 2], now, {1: {}, 2: {"Direct": Ga4Counts(sessions=5)}})
    assert len(rows) == 1
    assert [(s.site_id, s.sessions) for s in rows[0].sites] == [(1, 3), (2, 0)]
    assert rows[0].compare_totals is not None and rows[0].compare_totals.sessions == 5
    # 多い順に TOP 件まで
    many = {1: {f"s{i} / referral": Ga4Counts(sessions=i + 1) for i in range(TOP + 5)}}
    cut = build.flow_rows([1], many, None)
    assert len(cut) == TOP and cut[0].key == f"s{TOP + 4} / referral" and cut[0].compare_totals is None


def test_site_shares() -> None:
    shares = build.site_shares(1, {"mobile": 2, "desktop": 5, "tablet": 0}, {"new": 3})
    # 多い順で、0 は出さない
    assert [s.key for s in shares.device] == ["desktop", "mobile"]
    assert [s.key for s in shares.new_vs_returning] == ["new"]
