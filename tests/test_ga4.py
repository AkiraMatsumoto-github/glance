"""GA4 の画面の API。デモ（GET /api/demo/ga4…）と本物（GET /api/ga4…。取り込んだ表から）と、共通の組み立て
（glance/ga4/build.py）。"""

from datetime import date, datetime, timedelta

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from glance.ga4 import build
from glance.ga4.build import Periods, RowCount
from glance.ga4.schemas import FlowSite, Ga4Counts
from glance.ga4_data import OTHER
from glance.periods import PeriodError, Range
from glance.query import SHORT_TEXT_MAX_LENGTH
from glance.report import TOP
from glance.jst import JST
from glance.sync import ga4 as ga4_sync
from tests.conftest import add_site, db_query, make_syncer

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
    # チャネル・参照元/メディアは全サイトの多い順で、全サイトの列（比べる期間の数つき）を持つ。
    # 合計は画面が選んだサイトから出すので、API は返さない（2026-11-30）
    assert set(body["channels"][0]["sites"][0]) == {"site_id", "sessions", "page_views", "engagement_seconds", "compare"}
    assert "totals" not in body["channels"][0] and "compare_totals" not in body["channels"][0]
    for flows in (body["channels"], body["source_medium"]):
        sessions = [sum(s["sessions"] for s in c["sites"]) for c in flows]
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
    assert week["bucket"] == "hour" and len(site["series"]) == len(site["compare_series"]) == 7 * 24
    assert week["period"]["start"] >= week["hourly_from"]
    # 1時間ごとの数字が無い期間は、日ごとで返す（2026-12-03 利用者の決定。初めは 400 だった）。過去28日を前の期間と比べる、
    # 比べなくても28日は14日に収まらない、前年と比べる、‹ で前の7日に動かす（比べる期間が14日より前）
    for query in (
        "period=last_28_days",
        "period=last_28_days&compare=none",
        "period=last_7_days&compare=previous_year",
        "period=last_7_days&shift=-1",
    ):
        response = await client.get(f"/api/demo/ga4?bucket=hour&{query}")
        assert response.status_code == 200, query
        body = response.json()
        assert body["bucket"] == "day" and len(body["sites"][0]["series"]) in (7, 28), query


async def test_demo_today_and_default(client: AsyncClient) -> None:
    today = datetime.now(JST).date()
    yesterday = (today - timedelta(days=1)).isoformat()
    # 既定は過去7日（前日までの7日。2026-12-01 利用者の決定）
    default = (await client.get("/api/demo/ga4")).json()
    assert default["period"] == {"start": (today - timedelta(days=7)).isoformat(), "end": yesterday}
    # 今日は、今日（途中）の1日を、昨日と比べる。1時間ごとは、今までに始まった時間だけ
    hours_before = datetime.now(JST).hour
    body = (await client.get("/api/demo/ga4?period=today&bucket=hour")).json()
    hours_after = datetime.now(JST).hour
    assert body["period"] == {"start": today.isoformat(), "end": today.isoformat()}
    assert body["compare"] == {"start": yesterday, "end": yesterday}
    assert body["data_until"] == yesterday
    site = body["sites"][0]
    assert len(site["series"]) in (hours_before + 1, hours_after + 1) and len(site["compare_series"]) == 24
    # 今日は途中なので、丸1日の昨日より少ない（今までの時間の分だけ）
    assert sum(p["sessions"] for p in site["series"]) <= sum(p["sessions"] for p in site["compare_series"]) * 1.5


async def test_demo_rows(client: AsyncClient) -> None:
    every = "sites=1&sites=2&sites=3&sites=4&sites=5"
    body = (await client.get(f"/api/demo/ga4/rows?kind=landing&{every}")).json()
    rows = body["rows"]
    assert body["kind"] == "landing"
    assert len(rows) == TOP + 1
    assert rows[-1]["key"] == OTHER and rows[-1]["site_id"] is None
    values = [r["value"] for r in rows[:-1]]
    assert values == sorted(values, reverse=True)
    assert {r["site_id"] for r in rows[:-1]} > {1, 2}
    assert rows[0]["title"] and rows[0]["page_views"] is not None and rows[0]["engagement_seconds"] is not None
    # ランディングページなしを除かなければ、(not set) の行が出る
    with_no_landing = (await client.get(f"/api/demo/ga4/rows?kind=landing&exclude_no_landing=false&{every}")).json()
    assert any(r["key"] == "(not set)" for r in with_no_landing["rows"])
    assert not any(r["key"] == "(not set)" for r in rows)

    # 上のカードで選んだサイトだけで作る（2026-12-01 利用者の依頼）
    one = (await client.get("/api/demo/ga4/rows?kind=country&sites=2&compare=none")).json()["rows"]
    assert {r["site_id"] for r in one} == {2}
    assert one[0]["key"] == "JP" and one[0]["compare_value"] is None
    picked = (await client.get("/api/demo/ga4/rows?kind=landing&sites=2&sites=4")).json()["rows"]
    assert {r["site_id"] for r in picked} == {2, 4, None}
    events = (await client.get("/api/demo/ga4/rows?kind=event&sites=1")).json()["rows"]
    assert events[0]["page_views"] is None and events[0]["title"] is None

    # 選ばないと断る。無いサイトが入っていれば、無いのと同じ
    assert (await client.get("/api/demo/ga4/rows?kind=landing")).status_code == 422
    assert (await client.get("/api/demo/ga4/rows?kind=landing&sites=1&sites=9")).status_code == 404
    assert (await client.get("/api/demo/ga4/rows?kind=items&sites=1")).status_code == 422



async def test_demo_flow_item(client: AsyncClient) -> None:
    url = "/api/demo/ga4/flows/item"
    every = [1, 2, 3, 4, 5]
    keys = ("page_views", "sessions", "engagement_seconds")
    overview = (await client.get("/api/demo/ga4?period=last_7_days")).json()
    channel = overview["channels"][0]
    params = {"kind": "channel", "key": channel["key"], "period": "last_7_days"}
    item = (await client.get(url, params={**params, "sites": every})).json()
    # 全サイトを選ぶと、中身の合計は表の行の全サイトの和で、サイトごとの推移を足すと合計になる
    assert item["totals"] == {k: sum(s[k] for s in channel["sites"]) for k in keys}
    assert sum(p["sessions"] for s in item["sites"] for p in s["series"]) == item["totals"]["sessions"]
    assert [s["name"] for s in item["sites"]] == SITES
    assert len(item["sites"][0]["series"]) == len(item["sites"][0]["compare_series"]) == 7
    # ランディングページは全サイトの表と同じ形（多い順に TOP 件と (その他)）
    assert item["landing"][-1]["key"] == OTHER
    assert item["landing"][0]["engagement_seconds"] is not None
    # 選んだサイトだけで作る（表と同じサイトの数にするため。2026-11-30 利用者の依頼）
    picked = (await client.get(url, params={**params, "sites": [2, 4]})).json()
    mine = [s for s in channel["sites"] if s["site_id"] in (2, 4)]
    assert [s["site_id"] for s in picked["sites"]] == [2, 4]
    assert picked["totals"] == {k: sum(s[k] for s in mine) for k in keys}
    assert picked["compare_totals"] == {k: sum(s["compare"][k] for s in mine) for k in keys}
    assert {r["site_id"] for r in picked["landing"]} <= {2, 4, None}
    # 選ばないと断る。無いサイトが入っていれば、無いのと同じ
    assert (await client.get(url, params=params)).status_code == 422
    assert (await client.get(url, params={**params, "sites": [1, 99]})).status_code == 404

    source = overview["source_medium"][0]["key"]
    hourly_params = {"kind": "source_medium", "key": source, "period": "last_7_days", "bucket": "hour", "sites": every}
    hourly = (await client.get(url, params=hourly_params)).json()
    assert hourly["bucket"] == "hour" and len(hourly["sites"][0]["series"]) == 7 * 24
    # AI Assistant は 2026-05-13 から。前年と比べると、比べる期間には無い
    ai = (await client.get(url, params={"kind": "channel", "key": "AI Assistant", "compare": "previous_year", "sites": every})).json()
    assert ai["compare_totals"]["sessions"] == 0
    assert (await client.get(url, params={"kind": "channel", "key": "Nothing", "sites": every})).status_code == 404
    assert (await client.get(url, params={"kind": "device", "key": "mobile"})).status_code == 422

def test_language_matches() -> None:
    assert build.language_matches("all", "English")
    assert build.language_matches("japanese", "Japanese") and not build.language_matches("japanese", "English")
    assert build.language_matches("not_japanese", "(other)") and not build.language_matches("not_japanese", "Japanese")
    assert build.language_matches("English", "English") and not build.language_matches("English", "Chinese")


NOW = datetime(2026, 11, 30, 14, 30, tzinfo=JST)  # UNTIL の次の日の昼すぎ


def test_bucket_for() -> None:
    def periods(current: Range, before: Range | None) -> Periods:
        return Periods(NOW, UNTIL, current, before)

    week = Range(date(2026, 11, 23), UNTIL)
    before = Range(date(2026, 11, 16), date(2026, 11, 22))
    assert build.bucket_for("hour", periods(week, before)) == "hour"
    assert build.bucket_for("day", periods(week, before)) == "day"
    # 1時間ごとの数字は、昨日までの14日分と今日。外れたら（比べる期間が外れても）日ごと
    assert build.bucket_for("hour", periods(Range(date(2026, 11, 16), NOW.date()), None)) == "hour"
    assert build.bucket_for("hour", periods(Range(date(2026, 11, 15), UNTIL), None)) == "day"
    assert build.bucket_for("hour", periods(week, Range(date(2025, 11, 23), date(2025, 11, 29)))) == "day"


def test_periods() -> None:
    today = NOW.date()
    # 今日の数字は途中なので、data_until は昨日まで。過去7日は前日までの7日（2026-12-01 利用者の決定）
    p = build.periods("last_7_days", "previous_period", 0, NOW, today, None, None)
    assert (p.data_until, p.current.end, p.before) == (UNTIL, UNTIL, Range(date(2026, 11, 16), date(2026, 11, 22)))
    assert p.ranges == [p.current, p.before]
    # まだ何も無ければ None（期間は昨日で決める）
    empty = build.periods("last_7_days", "none", 0, NOW, None, None, None)
    assert (empty.data_until, empty.current.end, empty.before, empty.ranges) == (None, UNTIL, None, [empty.current])
    # 取り込みが遅れていても、期間は昨日までで決める。過去7日を前の期間と1時間ごとで比べられる（2026-12-03 の不具合。
    # 取り込んだ最終日までで決めていて、比べる期間が1時間ごとの数字のある日をはみ出し、初めの画面がエラーになった）
    stale = build.periods("last_7_days", "previous_period", 0, NOW, date(2026, 11, 27), None, None)
    assert (stale.data_until, stale.current, stale.before) == (date(2026, 11, 27), p.current, p.before)
    assert build.bucket_for("hour", stale) == "hour"
    assert build.periods("last_month", "none", 0, NOW, date(2026, 10, 31), None, None).current == Range(date(2026, 10, 1), date(2026, 10, 31))
    # 今日は、今日（途中）の1日。前の期間は昨日、前年は前年の同じ日
    assert build.periods("today", "previous_period", 0, NOW, today, None, None).ranges == [Range(today, today), Range(UNTIL, UNTIL)]
    assert build.periods("today", "previous_year", 0, NOW, today, None, None).before == Range(date(2025, 11, 30), date(2025, 11, 30))
    # 昨日は、昨日の1日。前の期間は一昨日、前年は前年の同じ日。取り込みが遅れていても昨日
    yesterday = Range(UNTIL, UNTIL)
    two_days_ago = Range(date(2026, 11, 28), date(2026, 11, 28))
    assert build.periods("yesterday", "previous_period", 0, NOW, today, None, None).ranges == [yesterday, two_days_ago]
    assert build.periods("yesterday", "previous_year", 0, NOW, today, None, None).before == Range(date(2025, 11, 29), date(2025, 11, 29))
    assert build.periods("yesterday", "none", 0, NOW, date(2026, 11, 20), None, None).current == yesterday


def test_periods_shift() -> None:
    # ‹ で動かすと、期間の長さずつ前に（今月・先月は1ヶ月ずつ、その月の全体。2026-12-03 利用者の決定）。比べる期間も一緒に動く
    today = NOW.date()
    week = build.periods("last_7_days", "previous_period", -1, NOW, today, None, None)
    assert week.ranges == [Range(date(2026, 11, 16), date(2026, 11, 22)), Range(date(2026, 11, 9), date(2026, 11, 15))]
    month = build.periods("this_month", "previous_period", -1, NOW, today, None, None)
    assert month.ranges == [Range(date(2026, 10, 1), date(2026, 10, 31)), Range(date(2026, 9, 1), date(2026, 9, 30))]
    assert build.periods("last_month", "none", -2, NOW, today, None, None).current == Range(date(2026, 8, 1), date(2026, 8, 31))
    assert build.periods("today", "none", -1, NOW, today, None, None).current == Range(UNTIL, UNTIL)
    custom = build.periods("custom", "none", -1, NOW, today, date(2026, 11, 1), date(2026, 11, 10))
    assert custom.current == Range(date(2026, 10, 22), date(2026, 10, 31))
    # データのある3年より前には動かせない
    with pytest.raises(PeriodError, match="より前は指定できません"):
        build.periods("last_month", "none", -40, NOW, today, None, None)


def test_bucket_starts_stop_at_now() -> None:
    # 今日のまだ来ていない時間は、区切りに入れない（0 で出さない）
    today = Range(NOW.date(), NOW.date())
    assert len(build.bucket_starts(today, "hour", NOW)) == NOW.hour + 1
    assert build.bucket_starts(today, "day", NOW) == [datetime(2026, 11, 30, tzinfo=JST)]
    assert len(build.bucket_starts(Range(date(2026, 11, 23), UNTIL), "hour", NOW)) == 7 * 24


def test_rows_merge_other_and_compare() -> None:
    counts = [
        RowCount(1, "/a", 10, 5, 1),
        RowCount(2, "/a", 30, 6, 0),
        RowCount(1, OTHER, 4, 2, 0),
        RowCount(2, OTHER, 6, 3, 1),
        RowCount(1, "/zero", 0, 0, 0),
    ]
    before = {1: [RowCount(1, "/a", 7, 0, 0), RowCount(1, OTHER, 2, 0, 0)], 2: [RowCount(2, OTHER, 1, 0, 0)]}
    rows = build.rows("landing", counts, before).rows
    assert [(r.site_id, r.key, r.value, r.compare_value) for r in rows] == [
        (2, "/a", 30, 0),  # 比べる期間に無ければ 0
        (1, "/a", 10, 7),
        (None, OTHER, 10, 3),  # どのサイトの分も足す。0 の行は出さない
    ]
    assert rows[-1].page_views == 5 and rows[-1].engagement_seconds == 1
    # 比べないときは、どれも None
    assert all(r.compare_value is None for r in build.rows("landing", counts, {}).rows)
    # 比べられないサイト（ここでは2）の行と、そのサイトの分を足した (その他) は None
    partly = build.rows("landing", counts, {1: before[1]}).rows
    assert [(r.site_id, r.key, r.compare_value) for r in partly] == [(2, "/a", None), (1, "/a", 7), (None, OTHER, None)]
    # タイトルは、上位に絞った行だけに付ける（(その他)・ランディングページなしは引かない）
    with_not_set = build.rows("landing", [*counts, RowCount(1, "(not set)", 3, 0, 0)], {}).rows
    assert build.title_paths(with_not_set) == {"/a"}
    build.add_titles(with_not_set, {(1, "/a"): "A"})
    assert [(r.site_id, r.title) for r in with_not_set] == [(2, None), (1, "A"), (1, None), (None, None)]


def test_flow_rows_fill_missing_sites_and_cut() -> None:
    now = {1: {"Direct": Ga4Counts(sessions=3, page_views=4, engagement_seconds=90)}, 2: {}}
    rows = build.flow_rows([1, 2], now, {1: {}, 2: {"Direct": Ga4Counts(sessions=5)}})
    assert len(rows) == 1
    assert [(s.site_id, s.sessions) for s in rows[0].sites] == [(1, 3), (2, 0)]
    # 比べる期間の数は、サイトごとに返す（画面が選んだサイトで「前と比べて」を出すため）
    assert [s.compare.sessions if s.compare else None for s in rows[0].sites] == [0, 5]
    # サイトごとに多い順に TOP 件までを合わせる（小さいサイトだけを選んでも、そのサイトの上位が欠けない。2026-11-30）
    many = {
        1: {f"s{i} / referral": Ga4Counts(sessions=i + 100) for i in range(TOP + 5)},
        2: {"small / referral": Ga4Counts(sessions=1)},
    }
    cut = build.flow_rows([1, 2], many, {})
    assert len(cut) == TOP + 1 and cut[0].key == f"s{TOP + 4} / referral" and cut[-1].key == "small / referral"
    assert all(s.compare is None for s in cut[0].sites)
    # 比べられないサイト（比べる期間の数に無いサイト）は None。比べられるサイトで、その行が無ければ 0
    partly = build.flow_rows([1, 2], now, {2: {}})
    assert [s.compare.sessions if s.compare else None for s in partly[0].sites] == [None, 0]


def test_flow_item_compare_totals() -> None:
    sites = [FlowSite(site_id=sid, name=str(sid), series=[], compare_series=None) for sid in (1, 2)]
    now = {1: Ga4Counts(sessions=3), 2: Ga4Counts(sessions=4)}
    both = build.flow_item("day", sites, now, {1: Ga4Counts(sessions=1), 2: Ga4Counts(sessions=2)}, [], {})
    assert both and both.totals.sessions == 7 and both.compare_totals and both.compare_totals.sessions == 3
    # 選んだサイトに比べられないサイトがあれば、比べる期間の合計は出さない
    partly = build.flow_item("day", sites, now, {1: Ga4Counts(sessions=1)}, [], {})
    assert partly and partly.compare_totals is None
    # セッションが無ければ None
    assert build.flow_item("day", sites, {1: Ga4Counts(), 2: Ga4Counts()}, {}, [], {}) is None


def test_site_shares() -> None:
    shares = build.site_shares(1, {"mobile": 2, "desktop": 5, "tablet": 0}, {"new": 3})
    # 多い順で、0 は出さない
    assert [s.key for s in shares.device] == ["desktop", "mobile"]
    assert [s.key for s in shares.new_vs_returning] == ["new"]


# --- 本物（GET /api/ga4…。取り込んだ表から。glance/ga4/service.py）---------------------------------------


async def _imported(app: FastAPI, client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> tuple[dict, dict]:
    """2つのサイトを足し、ダミーの GA4 を前の月の月初から今日まで取り込む（月初でも過去7日がそろうように）。"""
    monkeypatch.setattr(ga4_sync, "FIRST_MONTHS", 1)
    first = await add_site(client, "900000001")
    second = await add_site(client, "900000002")
    await make_syncer(app, datetime.now(JST)).run({"ga4"})
    return first, second


async def test_real_needs_login(client: AsyncClient) -> None:
    for url in ("/api/ga4", "/api/ga4/rows?kind=landing&sites=1", "/api/ga4/flows/item?kind=channel&key=Direct&sites=1"):
        assert (await client.get(url)).status_code == 401


async def test_real_overview_before_import(logged_in: AsyncClient) -> None:
    # サイトが無いときは空。足しても、取り込む前は data_until が null
    empty = (await logged_in.get("/api/ga4")).json()
    assert empty["sites"] == [] and empty["data_until"] is None
    await add_site(logged_in, "900000001")
    body = (await logged_in.get("/api/ga4")).json()
    assert [s["name"] for s in body["sites"]] == ["LogiShift"] and body["data_until"] is None
    assert body["sites"][0]["totals"] == {"page_views": 0, "sessions": 0, "engagement_seconds": 0, "users": 0}


async def test_real_overview_matches_imported(
    app: FastAPI, logged_in: AsyncClient, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    first, _second = await _imported(app, logged_in, monkeypatch)
    today = datetime.now(JST).date()
    body = (await logged_in.get("/api/ga4?period=last_7_days&language=all&exclude_no_landing=false")).json()
    # 今日は途中なので、data_until は昨日
    assert body["data_until"] == (today - timedelta(days=1)).isoformat()
    assert [s["name"] for s in body["sites"]] == ["LogiShift", "TechShift"]
    site = body["sites"][0]
    start = today - timedelta(days=7)
    [(sessions, page_views)] = db_query(
        database_url,
        "SELECT sum(sessions), sum(page_views) FROM ga4_totals WHERE site_id = %s AND date BETWEEN %s AND %s",
        (first["id"], start, today - timedelta(days=1)),
    )
    assert (site["totals"]["sessions"], site["totals"]["page_views"]) == (sessions, page_views)
    assert sum(p["sessions"] for p in site["series"]) == sessions and len(site["series"]) == 7
    assert {c["key"] for c in body["channels"]} == {"Organic Search", "Direct"}
    assert {c["key"] for c in body["source_medium"]} == {"google / organic", "(direct) / organic"}
    assert set(body["languages"]) == {"Japanese", "English"}
    # 言語で絞ると減る。「ランディングページなしを除く」でも減る
    japanese = (await logged_in.get("/api/ga4?period=last_7_days&language=japanese&exclude_no_landing=false")).json()
    excluded = (await logged_in.get("/api/ga4?period=last_7_days&language=all")).json()
    assert japanese["sites"][0]["totals"]["sessions"] < sessions
    assert excluded["sites"][0]["totals"]["sessions"] < sessions
    # 1時間ごとは、昨日までの14日と今日の中で
    hourly = (await logged_in.get("/api/ga4?period=last_7_days&compare=none&bucket=hour&language=all")).json()
    assert len(hourly["sites"][0]["series"]) == 7 * 24


async def test_real_today(app: FastAPI, logged_in: AsyncClient, database_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    # 取り込みは今日（途中）まで取るので、「今日」を選ぶと出す（2026-12-01 利用者の決定）
    first, _second = await _imported(app, logged_in, monkeypatch)
    today = datetime.now(JST).date()
    body = (await logged_in.get("/api/ga4?period=today&language=all&exclude_no_landing=false")).json()
    assert body["period"] == {"start": today.isoformat(), "end": today.isoformat()}
    assert body["data_until"] == (today - timedelta(days=1)).isoformat()
    [(sessions,)] = db_query(
        database_url, "SELECT sum(sessions) FROM ga4_totals WHERE site_id = %s AND date = %s", (first["id"], today)
    )
    assert body["sites"][0]["totals"]["sessions"] == sessions
    # 1時間ごとも今日まで取り込んでいて、今までに始まった時間だけを出す
    hourly = (await logged_in.get("/api/ga4?period=today&bucket=hour&language=all&exclude_no_landing=false")).json()
    assert 1 <= len(hourly["sites"][0]["series"]) <= 24 and sum(p["page_views"] for p in hourly["sites"][0]["series"]) > 0


async def test_real_compare_only_imported_sites(
    app: FastAPI, logged_in: AsyncClient, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 比べる期間の初日より前から取り込んだ数字があるサイトだけを比べる（2026-12-01 のレビュー。初めは、取り込む前の期間と
    # 0 で比べて、前年と比べると全部「新しい」になっていた）
    first, second = await _imported(app, logged_in, monkeypatch)
    today = datetime.now(JST).date()
    # 2つめのサイトは、比べる期間（14日前〜8日前）の途中から取り込んだことにする
    db_query(database_url, "DELETE FROM ga4_totals WHERE site_id = %s AND date < %s", (second["id"], today - timedelta(days=10)))
    query = "period=last_7_days&language=all"
    body = (await logged_in.get(f"/api/ga4?{query}")).json()
    one, two = body["sites"]
    assert one["compare_totals"] is not None and one["compare_series"] is not None
    assert two["compare_totals"] is None and two["compare_series"] is None
    assert all([s["compare"] is not None for s in c["sites"]] == [True, False] for c in body["channels"])
    rows = (await logged_in.get(f"/api/ga4/rows?kind=landing&{query}&sites={first['id']}&sites={second['id']}")).json()["rows"]
    assert {r["site_id"] for r in rows if r["compare_value"] is None} == {second["id"]}
    assert all(r["compare_value"] is not None for r in rows if r["site_id"] == first["id"])
    url = "/api/ga4/flows/item"
    params = {"kind": "channel", "key": "Direct", "period": "last_7_days", "language": "all"}
    alone = (await logged_in.get(url, params={**params, "sites": [first["id"]]})).json()
    assert alone["compare_totals"] is not None
    both = (await logged_in.get(url, params={**params, "sites": [first["id"], second["id"]]})).json()
    assert both["compare_totals"] is None and [s["compare_series"] is not None for s in both["sites"]] == [True, False]
    # 前年は、どのサイトも取り込む前なので比べない
    year = (await logged_in.get(f"/api/ga4?{query}&compare=previous_year")).json()
    assert year["compare"] is not None and all(s["compare_totals"] is None for s in year["sites"])
    assert all(s["compare"] is None for c in year["channels"] for s in c["sites"])


async def test_real_rows_and_flow(app: FastAPI, logged_in: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> None:
    first, second = await _imported(app, logged_in, monkeypatch)
    both = f"sites={first['id']}&sites={second['id']}"
    landing = (await logged_in.get(f"/api/ga4/rows?kind=landing&sites={first['id']}&language=all")).json()["rows"]
    assert {r["key"] for r in landing} == {"/", "/glossary/wms/", "/news/2024-problem/", "/tools/倉庫/"}
    # タイトルはページの表から付ける（ダミーは2つのタイトル）
    assert all(r["title"] for r in landing) and all(r["site_id"] == first["id"] for r in landing)
    pages = (await logged_in.get(f"/api/ga4/rows?kind=page&language=all&{both}")).json()["rows"]
    assert {r["site_id"] for r in pages} == {first["id"], second["id"]} and pages[0]["page_views"] is None
    countries = (await logged_in.get(f"/api/ga4/rows?kind=country&language=all&{both}")).json()["rows"]
    assert [r["key"] for r in countries][:1] in (["JP"], ["US"])
    # 自分の顧客の GA4 のサイトでない番号が入っていれば、無いのと同じ
    assert (await logged_in.get(f"/api/ga4/rows?kind=landing&sites={first['id']}&sites=999")).status_code == 404

    url = "/api/ga4/flows/item"
    item = (await logged_in.get(url, params={"kind": "channel", "key": "Direct", "sites": [first["id"]], "language": "all"})).json()
    assert [s["site_id"] for s in item["sites"]] == [first["id"]] and item["totals"]["sessions"] > 0
    # 合計は、ランディングページの行と同じ数（同じ表・同じ条件）
    assert item["totals"]["sessions"] == sum(r["value"] for r in item["landing"])
    assert sum(p["sessions"] for p in item["sites"][0]["series"]) == item["totals"]["sessions"]
    hourly = await logged_in.get(
        url, params={"kind": "source_medium", "key": "google / organic", "sites": [first["id"]], "period": "last_7_days",
                     "compare": "none", "bucket": "hour", "language": "all"},
    )
    assert hourly.status_code == 200 and len(hourly.json()["sites"][0]["series"]) == 7 * 24
    source = await logged_in.get(url, params={"kind": "source_medium", "key": "google / organic", "sites": [first["id"], second["id"]]})
    assert source.status_code == 200 and len(source.json()["sites"]) == 2
    assert (await logged_in.get(url, params={"kind": "channel", "key": "Nothing", "sites": [first["id"]]})).status_code == 404
    assert (await logged_in.get(url, params={"kind": "channel", "key": "Direct", "sites": [999]})).status_code == 404
