"""Search Console・Bing の取り込み（glance.sync）と、取り込んだ表からの集計（GET /api/seo）。"""

from datetime import date, timedelta

import asyncio
import ipaddress
import socket
import tracemalloc

import anyio
import httpcore
import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from glance.google.fake import FakeGoogleClient
from glance.google.client import GoogleQuotaExceeded, GscRow
from glance.sync import google as google_sync
from glance.sync import gsc
from glance.sync.gsc import GSC_TABLES, GscSync, gsc_values, months_ago
from glance.sync.runner import Syncer
from glance.sync.sitemap import (
    FakeSitemapFetcher,
    HttpSitemapFetcher,
    PublicOnlyBackend,
    is_public,
    parse_sitemap,
    sitemap_paths,
    within,
)
from glance.sync.values import bing_date, country_code, device, page_path
from tests.conftest import add_site, at_noon, db_query, make_syncer, other_tenant

TODAY = date(2026, 11, 20)


def syncer(app: FastAPI, today: date = TODAY) -> Syncer:
    return make_syncer(app, at_noon(today))


async def linked_site(client: AsyncClient) -> dict:
    """LogiShift を追加し、Search Console と Bing を紐づける。"""
    site = await add_site(client, "900000001", "sc-domain:logishift.example")
    key = (await client.post("/api/bing/keys", json={"name": "k", "secret": "good-key-1234"})).json()
    linked = await client.put(f"/api/sites/{site['id']}/bing", json={"key_id": key["id"], "site_url": "https://www.logishift.example/"})
    assert linked.status_code == 204
    return site


@pytest.fixture(autouse=True)
def short_backfill(monkeypatch: pytest.MonkeyPatch) -> None:
    # テストでは、初めの取り込みを2ヶ月前の月初からにし（本物は3ヶ月）、取れる最初の月も2ヶ月前にする（本物は16ヶ月）。
    # 上限に当たったときに待たない。最初の月（9月）は整理しない月になるので、10月を整理の確かめに使う
    monkeypatch.setattr(gsc, "FIRST_MONTHS", 2)
    monkeypatch.setattr(gsc, "MAX_MONTHS", 2)
    monkeypatch.setattr(google_sync, "QUOTA_BACKOFF_SECONDS", 0)


def test_values() -> None:
    assert page_path("https://www.example.com/tools/%E5%80%89%E5%BA%AB/?utm=x#top") == "/tools/倉庫/"
    assert page_path("https://example.com") == "/"
    assert (country_code("jpn"), country_code("USA"), country_code("zzz")) == ("JP", "US", "(not set)")
    assert device("MOBILE") == "mobile"
    # 太平洋時間の0時（UTC の8時）は、その日
    assert bing_date("/Date(1794816000000-0800)/") == date(2026, 11, 16)
    assert bing_date("/Date(1794787200000)/") == date(2026, 11, 16)
    assert months_ago(date(2026, 3, 31), 16) == date(2024, 11, 1)


def test_gsc_values_merge_same_path() -> None:
    rows = [
        GscRow(["2026-11-01", "https://a.example/x?p=1", "MOBILE"], clicks=2, impressions=10, position=2.0),
        GscRow(["2026-11-01", "https://a.example/x", "MOBILE"], clicks=1, impressions=30, position=6.0),
    ]
    [value] = gsc_values(1, GSC_TABLES["gsc_page"], rows)
    assert (value["page"], value["clicks"], value["impressions"]) == ("/x", 3, 40)
    assert value["position_weighted"] == 2.0 * 10 + 6.0 * 30
    assert value["position"] == pytest.approx(5.0)


def test_gsc_values_discover_has_no_position() -> None:
    rows = [
        GscRow(["2026-11-01", "https://a.example/x?p=1"], clicks=2, impressions=10, position=None),
        GscRow(["2026-11-01", "https://a.example/x"], clicks=1, impressions=30, position=None),
    ]
    assert gsc_values(1, GSC_TABLES["gsc_discover_page"], rows) == [
        {"site_id": 1, "date": date(2026, 11, 1), "page": "/x", "clicks": 3, "impressions": 40}
    ]


async def test_sync_fills_tables_and_logs(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    outcomes = await syncer(app).run({"gsc", "bing"})
    assert all(o.error is None for o in outcomes), outcomes
    start = months_ago(TODAY, 2)
    assert db_query(database_url, "SELECT min(date), max(date), count(DISTINCT country) FROM gsc_site") == [(start, TODAY, 3)]
    assert set(db_query(database_url, "SELECT DISTINCT country FROM gsc_site")) == {("(not set)",), ("JP",), ("US",)}
    assert set(db_query(database_url, "SELECT DISTINCT device FROM gsc_page")) == {("desktop",), ("mobile",)}
    assert ("/tools/倉庫/",) in db_query(database_url, "SELECT DISTINCT page FROM gsc_query_page")
    # Bing は取れる範囲の全部（日次98日・ページ別13週×3ページ）
    assert db_query(database_url, "SELECT count(*) FROM bing_site_daily") == [(98,)]
    assert db_query(database_url, "SELECT count(*) FROM bing_crawl_daily") == [(98,)]
    assert db_query(database_url, "SELECT count(*), count(DISTINCT page) FROM bing_page_weekly") == [(39, 3)]
    assert db_query(database_url, "SELECT raw->>'Clicks' IS NOT NULL FROM bing_site_daily LIMIT 1") == [(True,)]
    runs = db_query(database_url, "SELECT source, table_name, ok FROM sync_runs WHERE site_id = %s ORDER BY id", (site["id"],))
    assert {(s, t) for s, t, _ in runs} == {
        ("gsc", "gsc_site"), ("gsc", "gsc_page"), ("gsc", "gsc_query_page"), ("gsc", "gsc_query_cleanup"),
        ("gsc", "sitemap_urls"),
        ("bing", "bing_site_daily"), ("bing", "bing_page_weekly"), ("bing", "bing_crawl_daily"),
    }
    assert all(ok for _, _, ok in runs)

    # 次は、取得済みの最終日の3日前から取り直す
    later = TODAY + timedelta(days=2)
    await syncer(app, later).run({"gsc"})
    [(again,)] = db_query(database_url, "SELECT start_date FROM sync_runs WHERE table_name = 'gsc_site' ORDER BY id DESC LIMIT 1")
    assert again == TODAY - timedelta(days=3)
    assert db_query(database_url, "SELECT max(date) FROM gsc_site") == [(later,)]


async def test_sync_cleans_small_queries_after_month_closes(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    # 11月5日の時点では、10月はまだ整理しない（翌月8日から）
    await syncer(app, date(2026, 11, 5)).run({"gsc"})
    # 10月と11月に、表示回数が10回未満のクエリを置く。11月20日に取り込むと、10月の分だけ消える
    for day in ("2026-10-20", "2026-11-01"):
        db_query(
            database_url,
            "INSERT INTO gsc_query_page VALUES (%s, %s, 'まれなクエリ', '/', 0, 3, 5, 15)",
            (site["id"], day),
        )
    await syncer(app).run({"gsc"})
    assert db_query(database_url, "SELECT date FROM gsc_query_page WHERE query = 'まれなクエリ'") == [(date(2026, 11, 1),)]
    assert db_query(
        database_url, "SELECT start_date FROM sync_runs WHERE table_name = 'gsc_query_cleanup' AND rows > 0"
    ) == [(date(2026, 10, 1),)]


class FailingOnce(FakeGoogleClient):
    def __init__(self) -> None:
        super().__init__(latency=(0, 0))
        self.fail_on: date | None = TODAY - timedelta(days=5)

    async def gsc_search_analytics(self, site_url, search_type, start, end, dimensions, start_row, row_limit):  # type: ignore[no-untyped-def]
        if start == self.fail_on:
            raise TimeoutError("時間切れ")
        return await super().gsc_search_analytics(site_url, search_type, start, end, dimensions, start_row, row_limit)


@pytest.mark.parametrize("google", [FailingOnce()])
async def test_sync_stops_at_failure_and_resumes(app: FastAPI, google: FailingOnce, logged_in: AsyncClient, database_url: str) -> None:
    await linked_site(logged_in)
    outcomes = await syncer(app).run({"gsc"})
    failed = [o for o in outcomes if o.error]
    assert {o.table for o in failed} == {"gsc_site", "gsc_page", "gsc_query_page"}
    assert all("時間切れ" in (o.error or "") for o in failed)
    # クエリ表が途中で止まったときは、月の数字がそろっていないので、少ないクエリの整理をしない
    assert "gsc_query_cleanup" not in {o.table for o in outcomes}
    # 失敗した日の前の日までで止まる
    assert db_query(database_url, "SELECT max(date) FROM gsc_site") == [(TODAY - timedelta(days=6),)]
    google.fail_on = None
    assert all(o.error is None for o in await syncer(app).run({"gsc"}))
    assert db_query(database_url, "SELECT max(date) FROM gsc_site") == [(TODAY,)]


class QuotaTwice(FakeGoogleClient):
    """同じ日の1回目と2回目は上限に当たる。"""

    def __init__(self) -> None:
        super().__init__(latency=(0, 0))
        self.calls: dict[tuple, int] = {}

    async def gsc_search_analytics(self, site_url, search_type, start, end, dimensions, start_row, row_limit):  # type: ignore[no-untyped-def]
        key = (start, tuple(dimensions))
        self.calls[key] = self.calls.get(key, 0) + 1
        if self.calls[key] <= 2:
            raise GoogleQuotaExceeded("Quota exceeded")
        return await super().gsc_search_analytics(site_url, search_type, start, end, dimensions, start_row, row_limit)


@pytest.mark.parametrize("google", [QuotaTwice()])
async def test_sync_retries_on_quota(app: FastAPI, google: QuotaTwice, logged_in: AsyncClient, database_url: str) -> None:
    await linked_site(logged_in)
    assert all(o.error is None for o in await syncer(app).run({"gsc"}))
    assert set(google.calls.values()) == {3}
    assert db_query(database_url, "SELECT max(date) FROM gsc_site") == [(TODAY,)]


class NoDataUntil(FakeGoogleClient):
    """サイトを始める前（数字が無い）の期間がある。"""

    def __init__(self) -> None:
        super().__init__(latency=(0, 0))
        self.first = TODAY - timedelta(days=5)
        self.asked: list[date] = []

    async def gsc_search_analytics(self, site_url, search_type, start, end, dimensions, start_row, row_limit):  # type: ignore[no-untyped-def]
        self.asked.append(start)
        if start == TODAY:
            raise TimeoutError("時間切れ")
        if start < self.first:
            return []
        return await super().gsc_search_analytics(site_url, search_type, start, end, dimensions, start_row, row_limit)


@pytest.mark.parametrize("google", [NoDataUntil()])
async def test_sync_resumes_after_empty_period(app: FastAPI, google: NoDataUntil, logged_in: AsyncClient) -> None:
    await linked_site(logged_in)
    google.first = TODAY + timedelta(days=1)  # 1回目は、どの日も数字が無いうえ、今日で失敗する
    await syncer(app).run({"gsc"})
    google.asked.clear()
    await syncer(app).run({"gsc"})
    # 取り終えた日（昨日）の3日前から続ける。数字が無くても最初からは取り直さない
    assert min(google.asked) == TODAY - timedelta(days=4)


class CountingDays(FakeGoogleClient):
    """gsc_site の表で、どの日を頼んだかを数える。since より前の日は、数字が無い（サイトを始める前）。"""

    def __init__(self) -> None:
        super().__init__(latency=(0, 0))
        self.days: list[date] = []
        self.since = date.min

    async def gsc_search_analytics(self, site_url, search_type, start, end, dimensions, start_row, row_limit):  # type: ignore[no-untyped-def]
        if dimensions == ["date", "country", "device"]:
            self.days.append(start)
        if start < self.since:
            return []
        return await super().gsc_search_analytics(site_url, search_type, start, end, dimensions, start_row, row_limit)


@pytest.mark.parametrize("google", [CountingDays()])
async def test_sync_months_fills_only_missing_past_days(
    app: FastAPI, google: CountingDays, logged_in: AsyncClient, database_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(gsc, "MAX_MONTHS", 3)
    google.since = date(2026, 8, 10)  # サイトを始めた日。その前は Search Console に数字が無い
    await linked_site(logged_in)
    await syncer(app).run({"gsc"})  # 初めは2ヶ月前の月初（9月1日）から
    assert db_query(database_url, "SELECT min(date) FROM gsc_site") == [(date(2026, 9, 1),)]
    google.days.clear()

    # 過去分（コマンドの --months）: 3ヶ月前の月初（8月1日）から、まだ取っていない日と、ふだんの直近の分だけを取る
    past = make_syncer(app, at_noon(TODAY), months=3)
    assert all(o.error is None for o in await past.run({"gsc"}))
    august = [date(2026, 8, 1) + timedelta(days=i) for i in range(31)]
    recent = [TODAY - timedelta(days=3) + timedelta(days=i) for i in range(4)]
    assert google.days == [*august, *recent]
    assert db_query(database_url, "SELECT min(date), count(DISTINCT date) FROM gsc_site") == [
        (date(2026, 8, 10), (TODAY - date(2026, 8, 10)).days + 1)
    ]

    # もう一度流しても、数字の無かった日（8月1日〜9日）は聞き直さない（取得ログで取り終えている。2026-12-10 利用者の依頼）
    google.days.clear()
    assert all(o.error is None for o in await past.run({"gsc"}))
    assert google.days == recent


# --- ディスカバー -------------------------------------------------------------------------------


def _web_rows(database_url: str) -> list[list[tuple]]:
    return [db_query(database_url, f"SELECT * FROM {table} ORDER BY 1, 2, 3, 4") for table in ("gsc_site", "gsc_page", "gsc_query_page")]


async def test_discover_fills_its_own_table(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    await syncer(app).run({"gsc"})
    # 検索の回では、ディスカバーを取らない（SEO の画面の数字を待たせないため、別の回で取る）
    assert db_query(database_url, "SELECT count(*) FROM gsc_discover_page") == [(0,)]
    web = _web_rows(database_url)
    assert all(web)

    [outcome] = await syncer(app).run_gsc_discover([site["id"]])
    assert (outcome.table, outcome.error) == ("gsc_discover_page", None)
    start = months_ago(TODAY, 2)
    days = (TODAY - start).days + 1
    assert db_query(database_url, "SELECT min(date), max(date), count(*) FROM gsc_discover_page") == [(start, TODAY, days * 4)]
    assert ("/tools/倉庫/",) in db_query(database_url, "SELECT DISTINCT page FROM gsc_discover_page")
    assert _web_rows(database_url) == web  # 検索の数字は変わらない

    # もう一度取っても行は重ならず、取得済みの最終日の3日前から取り直す
    [again] = await syncer(app).run_gsc_discover([site["id"]])
    assert again.start == TODAY - timedelta(days=3)
    assert db_query(database_url, "SELECT count(*) FROM gsc_discover_page") == [(days * 4,)]

    # 紐づけ先を変えると、前の先の数字を消す
    await logged_in.put(f"/api/sites/{site['id']}/gsc", json={"site_url": "https://www.logishift.example/"})
    assert db_query(database_url, "SELECT count(*) FROM gsc_discover_page") == [(0,)]


async def test_discover_logs_users_that_are_not_allowed(app: FastAPI, logged_in: AsyncClient) -> None:
    await linked_site(logged_in)
    [outcome] = await make_syncer(app, at_noon(TODAY), allowed_emails=[]).run_gsc_discover(None)
    assert outcome.table == "gsc_discover_page" and "許可リストにいません" in (outcome.error or "")


class HoldDiscover(FakeGoogleClient):
    """ディスカバーは、放すまで返さず、そのあと失敗する。"""

    def __init__(self) -> None:
        super().__init__(latency=(0, 0))
        self.asked = asyncio.Event()
        self.release = asyncio.Event()

    async def gsc_search_analytics(self, site_url, search_type, start, end, dimensions, start_row, row_limit):  # type: ignore[no-untyped-def]
        if search_type == "discover":
            self.asked.set()
            await self.release.wait()
            raise TimeoutError("時間切れ")
        return await super().gsc_search_analytics(site_url, search_type, start, end, dimensions, start_row, row_limit)


@pytest.mark.parametrize("google", [HoldDiscover()])
async def test_open_shows_web_before_discover(
    app: FastAPI, google: HoldDiscover, logged_in: AsyncClient, database_url: str
) -> None:
    await add_site(logged_in, "900000001", "sc-domain:logishift.example")
    await logged_in.post("/api/sync", json={})
    await asyncio.wait_for(google.asked.wait(), timeout=30)
    # 検索を取り終えた所で終わった回数が増える（画面が SEO の数字を読み直す）。ディスカバーはまだ取っている
    status = (await logged_in.get("/api/sync")).json()
    assert "gsc" in status["running"] and status["finished"]["gsc"] == 1
    assert db_query(database_url, "SELECT max(date) IS NOT NULL FROM gsc_site") == [(True,)]
    google.release.set()
    await app.state.auto_sync.wait()
    status = (await logged_in.get("/api/sync")).json()
    assert status["running"] == [] and status["finished"]["gsc"] == 2
    # ディスカバーが失敗しても、検索の取得ログは成功のまま
    failed = db_query(database_url, "SELECT table_name FROM sync_runs WHERE source = 'gsc' AND NOT ok")
    assert failed == [("gsc_discover_page",)]


# --- GET /api/seo ----------------------------------------------------------------------------


async def test_seo_report(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    empty = (await logged_in.get("/api/seo")).json()
    assert (empty["sites"], empty["data_until"]) == ([], None)

    site = await linked_site(logged_in)
    await add_site(logged_in, "900000002")  # 紐づけていないサイトは出さない
    await syncer(app, date.today()).run({"gsc", "bing"})

    google = (await logged_in.get("/api/seo", params={"period": "last_7_days"})).json()
    assert [s["name"] for s in google["sites"]] == ["LogiShift"]
    assert google["data_until"] == date.today().isoformat()
    report = google["sites"][0]
    start, end = google["period"]["start"], google["period"]["end"]
    [(clicks, impressions, weighted)] = db_query(
        database_url,
        "SELECT sum(clicks), sum(impressions), sum(position_weighted) FROM gsc_site WHERE site_id = %s AND date BETWEEN %s AND %s",
        (site["id"], start, end),
    )
    assert report["totals"] == {"clicks": clicks, "impressions": impressions, "position": round(weighted / impressions, 1)}
    assert len(report["daily"]) == 7 and len(report["compare_daily"]) == 7
    assert sum(d["clicks"] for d in report["daily"]) == clicks
    # クエリ・ページはクリックの多い順。比べる期間のクリックが付く。GA4 を取り込む前は、ページのタイトルは無い（パスを出す）
    assert [q["clicks"] for q in report["queries"]] == sorted((q["clicks"] for q in report["queries"]), reverse=True)
    assert all(q["compare_clicks"] is not None for q in report["queries"])
    assert {p["path"] for p in report["pages"]} == {"/", "/glossary/wms/", "/news/2024-problem/", "/tools/倉庫/"}
    assert all(p["title"] is None for p in report["pages"])
    assert report["crawl"] is None
    # GA4 のページの表に同じパスがあれば、タイトルを付ける（2026-12-01 利用者の決定）
    await syncer(app, date.today()).run({"ga4"})
    titled = (await logged_in.get("/api/seo", params={"period": "last_7_days"})).json()["sites"][0]["pages"]
    assert all(p["title"] in ("WMS とは | ダミー", "2024年問題 | ダミー") for p in titled)

    bing = (await logged_in.get("/api/seo", params={"engine": "bing", "period": "last_28_days"})).json()
    report = bing["sites"][0]
    assert report["totals"]["position"] is None and report["queries"] == []
    assert len(report["crawl"]) == 28
    assert all(day["indexed"] is not None for day in report["crawl"])
    assert report["pages"] and all(p["position"] is not None for p in report["pages"])

    # 比べる期間に数字が1日もなければ、比べられない（compare_clicks は null）
    past = (await logged_in.get("/api/seo", params={"compare": "previous_year"})).json()["sites"][0]
    assert past["compare_totals"] == {"clicks": 0, "impressions": 0, "position": None}
    assert all(q["compare_clicks"] is None for q in past["queries"])


async def test_seo_report_discover(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    await syncer(app, date.today()).run({"gsc", "bing"})
    params = {"period": "last_7_days"}
    before = (await logged_in.get("/api/seo", params=params)).json()["sites"][0]
    # まだ取り込んでいなければ 0 で、比べられない
    assert before["discover"]["totals"] == {"clicks": 0, "impressions": 0, "position": None}
    assert before["discover"]["pages"] == []

    # 数字のある日が途切れている（期間の最初の日だけ）
    day = date.today() - timedelta(days=6)
    for path, clicks, impressions in (("/a", 5, 100), ("/b", 20, 300)):
        db_query(database_url, "INSERT INTO gsc_discover_page VALUES (%s, %s, %s, %s, %s)", (site["id"], day, path, clicks, impressions))
    body = (await logged_in.get("/api/seo", params=params)).json()
    # 期間は検索の最終日で決まる（Discover の最終日まで戻らない）
    assert body["period"]["end"] == body["data_until"] == date.today().isoformat()
    after = body["sites"][0]
    discover = after["discover"]
    assert discover["totals"] == {"clicks": 25, "impressions": 400, "position": None}
    assert [d["clicks"] for d in discover["daily"]] == [25, 0, 0, 0, 0, 0, 0]
    assert [(p["path"], p["clicks"], p["position"], p["compare_clicks"]) for p in discover["pages"]] == [
        ("/b", 20, None, None), ("/a", 5, None, None)
    ]
    # 検索の数字には足さない
    assert {k: v for k, v in after.items() if k != "discover"} == {k: v for k, v in before.items() if k != "discover"}

    # 比べる期間に Discover の数字があれば、その期間に無いページは 0 として比べる
    db_query(database_url, "INSERT INTO gsc_discover_page VALUES (%s, %s, '/b', 3, 50)", (site["id"], day - timedelta(days=1)))
    discover = (await logged_in.get("/api/seo", params=params)).json()["sites"][0]["discover"]
    assert discover["compare_totals"] == {"clicks": 3, "impressions": 50, "position": None}
    assert [p["compare_clicks"] for p in discover["pages"]] == [3, 0]

    bing = (await logged_in.get("/api/seo", params={"engine": "bing"})).json()
    assert bing["sites"][0]["discover"] is None


async def test_seo_report_is_per_tenant(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await linked_site(logged_in)
    other = other_tenant(database_url)
    db_query(database_url, "UPDATE users SET tenant_id = %s", (other,))
    assert (await logged_in.get("/api/seo")).json()["sites"] == []


async def test_seo_requires_login(client: AsyncClient) -> None:
    assert (await client.get("/api/seo")).status_code == 401


# --- サイトマップとインデックスの目安 --------------------------------------------------------


class Pages:
    def __init__(self, files: dict[str, bytes]) -> None:
        self.files = files

    async def fetch(self, url: str, allowed) -> bytes:  # type: ignore[no-untyped-def]
        return self.files[url]


async def test_sitemap_paths_follow_index_and_gzip() -> None:
    import gzip

    ns = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
    files = {
        "https://a.example/sitemap_index.xml": f"<sitemapindex {ns}><sitemap><loc>https://a.example/post.xml.gz</loc></sitemap>"
        f"<sitemap><loc> https://a.example/page.xml </loc></sitemap></sitemapindex>".encode(),
        "https://a.example/post.xml.gz": gzip.compress(
            f"<urlset {ns}><url><loc>https://a.example/%E5%80%89%E5%BA%AB/</loc></url></urlset>".encode()
        ),
        "https://a.example/page.xml": f"<urlset {ns}><url><loc>https://a.example/</loc></url>"
        f"<url><loc>https://www.a.example/about/?x=1</loc></url></urlset>".encode(),
    }
    assert await sitemap_paths(Pages(files), ["https://a.example/sitemap_index.xml"], "sc-domain:a.example") == {
        "/",
        "/about/",
        "/倉庫/",
    }


async def test_sitemap_paths_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    from glance.sync import sitemap

    monkeypatch.setattr(sitemap, "MAX_URLS", 1)
    with pytest.raises(ValueError, match="URL が 1 を超えました"):
        await sitemap_paths(FakeSitemapFetcher(), ["https://a.example/sitemap_index.xml"], "https://a.example/")


class NoSitemaps(FakeGoogleClient):
    async def gsc_sitemaps(self, site_url: str) -> list[str]:
        return []


async def test_seo_report_index(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    await syncer(app, date.today()).run({"gsc"})
    # 索引→2つのサイトマップから6ページ。パスにそろえる（エンコードを解除する）
    assert len(db_query(database_url, "SELECT path FROM sitemap_urls WHERE site_id = %s", (site["id"],))) == 6
    index = (await logged_in.get("/api/seo", params={"period": "last_7_days"})).json()["sites"][0]["index"]
    assert index["sitemap_urls"] == 6
    assert index["sitemap_checked_at"] == date.today().isoformat()
    # 検索に出ているのは4ページ（ダミーの Search Console のページ）で、どれもサイトマップにある
    assert (index["indexed"], index["pages_shown"]) == (4, 4)
    assert len(index["daily"]) == 7 and all(d["pages"] == 4 for d in index["daily"])
    # Bing は、同じサイトマップの URL 数と、Bing のインデックス数（期間の最後の日）
    await syncer(app, date.today()).run({"bing"})
    bing = (await logged_in.get("/api/seo", params={"engine": "bing"})).json()["sites"][0]
    assert bing["index"]["sitemap_urls"] == 6
    assert bing["index"]["indexed"] == next(d["indexed"] for d in reversed(bing["crawl"]) if d["indexed"] is not None)
    assert (bing["index"]["pages_shown"], bing["index"]["daily"]) == (None, None)


@pytest.mark.parametrize("google", [NoSitemaps(latency=(0, 0))])
async def test_sitemap_missing_is_logged(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await linked_site(logged_in)
    outcomes = await syncer(app, date.today()).run({"gsc"})
    [failed] = [o for o in outcomes if o.error]
    assert failed.table == "sitemap_urls" and "サイトマップが登録されていません" in failed.error
    index = (await logged_in.get("/api/seo")).json()["sites"][0]["index"]
    # サイトマップを読めていなければ、URL 数とサイトマップにあるページ数は出さない（検索に出たページ数は出す）
    assert (index["sitemap_urls"], index["indexed"], index["pages_shown"] > 0) == (None, None, True)


async def test_one_site_failure_does_not_stop_others(
    app: FastAPI, logged_in: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    first = await linked_site(logged_in)
    second = await add_site(logged_in, "900000002", "https://techshift.example/")
    original = GscSync._clean_queries

    async def broken(self, site, target, start, end):  # type: ignore[no-untyped-def]
        if site.id == first["id"]:
            raise RuntimeError("DB のエラー")
        return await original(self, site, target, start, end)

    monkeypatch.setattr(GscSync, "_clean_queries", broken)
    outcomes = await syncer(app).run({"gsc"})
    [failed] = [o for o in outcomes if o.error]
    assert (failed.site, failed.table, "DB のエラー" in failed.error) == ("LogiShift", "-", True)
    # もう1つのサイトは最後まで取れている
    assert {o.table for o in outcomes if o.site == second["name"] and o.error is None} >= {
        "gsc_site", "gsc_page", "gsc_query_page", "sitemap_urls"
    }


async def test_relinking_to_another_site_refetches(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    await syncer(app).run({"gsc", "bing"})

    def counts() -> tuple:
        return db_query(
            database_url,
            "SELECT (SELECT count(*) FROM gsc_site WHERE site_id = %s), (SELECT count(*) FROM bing_site_daily WHERE site_id = %s),"
            " (SELECT count(*) FROM sync_runs WHERE site_id = %s AND source = 'gsc')",
            (site["id"], site["id"], site["id"]),
        )[0]

    before = counts()
    assert all(before)
    # 外して同じ先に紐づけ直すだけなら、取り込んだ数字は残る（続きから取る）
    await logged_in.put(f"/api/sites/{site['id']}/gsc", json={"site_url": None})
    await logged_in.put(f"/api/sites/{site['id']}/gsc", json={"site_url": "sc-domain:logishift.example"})
    assert counts() == before
    # 別の先に変えると、前の先の Search Console の数字と取得ログを消す（Bing の数字は残る）
    await logged_in.put(f"/api/sites/{site['id']}/gsc", json={"site_url": "https://www.logishift.example/"})
    gsc_rows, bing_rows, gsc_runs = counts()
    assert (gsc_rows, gsc_runs) == (0, 0) and bing_rows == before[1]
    assert db_query(database_url, "SELECT count(*) FROM sitemap_urls WHERE site_id = %s", (site["id"],)) == [(0,)]
    # 次の取り込みは、新しい先の過去分から取る
    await syncer(app).run({"gsc"})
    assert db_query(database_url, "SELECT min(date) FROM gsc_site WHERE site_id = %s", (site["id"],)) == [(months_ago(TODAY, 2),)]
    assert db_query(database_url, "SELECT DISTINCT target FROM sync_runs WHERE site_id = %s AND source = 'gsc'", (site["id"],)) == [
        ("https://www.logishift.example/",)
    ]


async def test_bing_page_position_ignores_weeks_without_position(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await linked_site(logged_in)
    await syncer(app, date.today()).run({"bing"})
    db_query(database_url, "DELETE FROM bing_page_weekly")
    week = date.today() - timedelta(days=7)
    for day, position, impressions in ((week, 8.0, 100), (week - timedelta(days=7), None, 300)):
        db_query(
            database_url,
            "INSERT INTO bing_page_weekly VALUES (%s, %s, '/x/', 1, %s, %s, '{}')",
            (site["id"], day, impressions, position),
        )
    pages = (await logged_in.get("/api/seo", params={"engine": "bing"})).json()["sites"][0]["pages"]
    # 順位の分からない週（表示300回）を重みに入れると 2.0 になってしまう
    assert [(p["path"], p["impressions"], p["position"]) for p in pages] == [("/x/", 400, 8.0)]


class Redirecting:
    """http のやり取りを差し替える。転送とサイトの外を試す。"""

    def __init__(self, routes: dict[str, httpx.Response]) -> None:
        self.routes = routes
        self.asked: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.asked.append(str(request.url))
        return self.routes[str(request.url)]


async def test_sitemap_stays_inside_the_site() -> None:
    ns = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
    urlset = f"<urlset {ns}><url><loc>https://a.example/p/</loc></url></urlset>".encode()
    index = (
        f"<sitemapindex {ns}><sitemap><loc>https://a.example/post.xml</loc></sitemap>"
        f"<sitemap><loc>http://169.254.169.254/latest/</loc></sitemap>"
        f"<sitemap><loc>https://evil.example/s.xml</loc></sitemap></sitemapindex>"
    ).encode()
    web = Redirecting({
        "https://www.a.example/sitemap.xml": httpx.Response(200, content=index),
        "https://a.example/post.xml": httpx.Response(200, content=urlset),
    })
    fetcher = HttpSitemapFetcher(transport=httpx.MockTransport(web))
    # サイトの外（ほかのサイト・サーバーの内側の住所）は読まない
    assert await sitemap_paths(fetcher, ["https://www.a.example/sitemap.xml"], "https://www.a.example/") == {"/p/"}
    assert web.asked == ["https://www.a.example/sitemap.xml", "https://a.example/post.xml"]

    # サイトの外への転送は止める
    moved = Redirecting({"https://a.example/sitemap.xml": httpx.Response(301, headers={"location": "http://127.0.0.1:5432/"})})
    with pytest.raises(ValueError, match="サイトの外へ転送されました"):
        await sitemap_paths(HttpSitemapFetcher(transport=httpx.MockTransport(moved)), ["https://a.example/sitemap.xml"], "sc-domain:a.example")
    # 登録されたサイトマップが全部サイトの外なら、読めなかったことにする（空で入れ替えない）
    with pytest.raises(ValueError, match="サイトの外にあるサイトマップは読みません"):
        await sitemap_paths(fetcher, ["https://cdn.example/sitemap.xml"], "sc-domain:a.example")


def test_sitemap_urls_only_on_default_ports() -> None:
    assert within("https://a.example/s.xml", "a.example") and within("https://a.example:443/s.xml", "a.example")
    # ほかのポート（Glance 自身・同居するサービスなど）は読まない
    assert not within("https://a.example:8101/s.xml", "a.example")
    assert not within("http://a.example:5432/", "a.example")
    assert not within("https://a.example:x/", "a.example")


def test_only_public_addresses() -> None:
    assert all(is_public(ipaddress.ip_address(a)) for a in ["8.8.8.8", "2606:4700::1111"])
    inside = [
        "127.0.0.1", "10.0.0.1", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0",
        "224.0.0.1", "::1", "fe80::1", "fc00::1", "::ffff:127.0.0.1",
    ]
    assert not any(is_public(ipaddress.ip_address(a)) for a in inside)


@pytest.mark.parametrize("url", ["http://localhost/sitemap.xml", "http://127.0.0.1/sitemap.xml", "http://[::1]/sitemap.xml"])
async def test_sitemap_fetch_refuses_internal_hosts(url: str) -> None:
    # 本物の取得（差し替えない transport）で、名前解決した先がサーバーの内側なら、つながずに断る
    with pytest.raises(httpx.ConnectError, match="公開されていない住所"):
        await HttpSitemapFetcher().fetch(url, lambda _url: True)


def _addresses(*ips: str) -> list[tuple]:
    return [
        (socket.AF_INET6 if ":" in ip else socket.AF_INET, socket.SOCK_STREAM, 0, "", (ip, 443)) for ip in ips
    ]


async def test_public_only_backend_connects_to_the_checked_address(monkeypatch: pytest.MonkeyPatch) -> None:
    connected: list[tuple[str, int]] = []

    class Inner:
        async def connect_tcp(self, host: str, port: int, **_kwargs: object) -> str:
            connected.append((host, port))
            return "stream"

    backend = PublicOnlyBackend()
    backend._backend = Inner()  # type: ignore[assignment]

    async def resolve(host: str, port: int, **_kwargs: object) -> list[tuple]:
        return _addresses("2606:4700::1111", "8.8.8.8")

    monkeypatch.setattr(anyio, "getaddrinfo", resolve)
    # 確かめた IP（IPv4 から）に、名前ではなく IP でつなぐ（つなぐときに名前解決し直さない）
    assert await backend.connect_tcp("a.example", 443) == "stream"
    assert connected == [("8.8.8.8", 443)]

    # 1つでも内側の住所が混ざっていたら、つながない
    async def mixed(host: str, port: int, **_kwargs: object) -> list[tuple]:
        return _addresses("8.8.8.8", "10.0.0.5")

    monkeypatch.setattr(anyio, "getaddrinfo", mixed)
    with pytest.raises(httpcore.ConnectError, match="公開されていない住所"):
        await backend.connect_tcp("a.example", 443)
    assert len(connected) == 1


def test_parse_sitemap() -> None:
    ns = 'xmlns="http://www.sitemaps.org/schemas/sitemap/0.9"'
    body = f"<?xml version='1.0'?><urlset {ns}><url><loc> https://a.example/x </loc><lastmod>2026-11-01</lastmod></url></urlset>"
    assert parse_sitemap(body.encode()) == ("urlset", ["https://a.example/x"])
    # 名前空間に接頭辞を付けた書き方も読む
    prefixed = '<sm:urlset xmlns:sm="http://www.sitemaps.org/schemas/sitemap/0.9"><sm:url><sm:loc>https://a.example/</sm:loc></sm:url></sm:urlset>'
    assert parse_sitemap(prefixed.encode()) == ("urlset", ["https://a.example/"])
    # 実体の宣言があれば読まない（実体の展開でメモリを使わせる XML を断つ）
    bomb = b'<?xml version="1.0"?><!DOCTYPE u [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;">]><urlset><url><loc>&b;</loc></url></urlset>'
    with pytest.raises(ValueError, match="実体の宣言"):
        parse_sitemap(bomb)


def test_parse_sitemap_does_not_build_a_tree() -> None:
    # loc 以外の要素がどれだけあっても、メモリをほとんど使わない（木を作ると、この大きさで数十 MB 使う）
    body = b"<urlset>" + b"<a/>" * 300_000 + b"<url><loc>https://a.example/</loc></url></urlset>"
    tracemalloc.start()
    try:
        assert parse_sitemap(body) == ("urlset", ["https://a.example/"])
        _, peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()
    assert peak < 5 * 1024 * 1024


async def test_sync_skips_users_and_keys_that_are_not_allowed(
    app: FastAPI, logged_in: AsyncClient, database_url: str
) -> None:
    await linked_site(logged_in)
    other = other_tenant(database_url)
    # 許可リストから外した人の許可では、Search Console を取らない
    outcomes = await make_syncer(app, at_noon(TODAY), allowed_emails=[]).run({"gsc"})
    assert outcomes and all("許可リストにいません" in (o.error or "") for o in outcomes)
    # 取らなかった表は、サイトマップも含めて取得ログに残る
    assert {o.table for o in outcomes} == {"gsc_site", "gsc_page", "gsc_query_page", "sitemap_urls"}
    # キーがほかの顧客のものなら、Bing を取らない（API は必ず同じ顧客のキーを書くが、念のため）
    db_query(database_url, "UPDATE bing_keys SET tenant_id = %s", (other,))
    outcomes = await syncer(app).run({"bing"})
    assert outcomes and all("顧客のものではありません" in (o.error or "") for o in outcomes)
    assert db_query(database_url, "SELECT count(*) FROM gsc_site") == [(0,)]
    assert db_query(database_url, "SELECT count(*) FROM bing_site_daily") == [(0,)]


# ── 画面を開いたときの取り込み（POST /api/sync・GET /api/sync。glance/sync/auto.py）


def _synced(database_url: str) -> dict[str, int]:
    """取得ログの数（ソースごと）。"""
    return dict(db_query(database_url, "SELECT source, count(*) FROM sync_runs GROUP BY source"))


async def test_open_syncs_once_a_day(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await add_site(logged_in, "900000001", "sc-domain:logishift.example")
    response = await logged_in.post("/api/sync", json={})
    # サイトを追加すると GA4 も紐づく（サイトは GA4 のプロパティから作る）
    assert response.status_code == 200 and response.json()["running"] == ["gsc", "ga4"]
    await app.state.auto_sync.wait()
    assert (await logged_in.get("/api/sync")).json()["running"] == []
    first = _synced(database_url)
    assert set(first) == {"gsc", "ga4"}
    assert db_query(database_url, "SELECT count(*) > 0 FROM gsc_site") == [(True,)]
    assert db_query(database_url, "SELECT count(*) > 0 FROM ga4_totals") == [(True,)]

    # 同じ日に開き直しても、取り直さない
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == []
    await app.state.auto_sync.wait()
    assert _synced(database_url) == first

    # その日に新しく紐づけたもの（Bing）は、次に開いたときに取る。取り終えた Search Console は取り直さない
    key = (await logged_in.post("/api/bing/keys", json={"name": "k", "secret": "good-key-1234"})).json()
    linked = await logged_in.put(f"/api/sites/{site['id']}/bing", json={"key_id": key["id"], "site_url": "https://www.logishift.example/"})
    assert linked.status_code == 204
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == ["bing"]
    await app.state.auto_sync.wait()
    after = _synced(database_url)
    assert after["gsc"] == first["gsc"] and after["bing"] > 0


async def test_open_counts_failures_as_done(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await add_site(logged_in, "900000001", "sc-domain:logishift.example")
    # 紐づけた人がいない（失敗する）紐づけも、その日は取り直さない（同じ失敗で何度も呼ばない）
    db_query(database_url, "UPDATE connections SET user_id = NULL WHERE source = 'gsc'")
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == ["gsc", "ga4"]
    await app.state.auto_sync.wait()
    assert db_query(database_url, "SELECT bool_and(NOT ok) FROM sync_runs WHERE source = 'gsc'") == [(True,)]
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == []


async def test_refresh_retries_failed_search_console(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    # SEO の「更新」: 失敗したままの Search Console は取り直し、1時間以内に取り終えていれば取らない（2026-11-30 利用者の決定）
    await add_site(logged_in, "900000001", "sc-domain:logishift.example")
    [(user_id,)] = db_query(database_url, "SELECT user_id FROM connections WHERE source = 'gsc'")
    db_query(database_url, "UPDATE connections SET user_id = NULL WHERE source = 'gsc'")
    await logged_in.post("/api/sync", json={})
    await app.state.auto_sync.wait()
    db_query(database_url, "UPDATE connections SET user_id = %s WHERE source = 'gsc'", (user_id,))
    refresh = {"sources": ["gsc", "bing"]}
    assert (await logged_in.post("/api/sync/refresh", json=refresh)).json()["running"] == ["gsc"]
    await app.state.auto_sync.wait()
    assert db_query(database_url, "SELECT bool_or(ok) FROM sync_runs WHERE source = 'gsc'") == [(True,)]
    assert (await logged_in.post("/api/sync/refresh", json=refresh)).json()["running"] == []
    # 成功してから1時間たてば、「更新」で取り直す（直近の数字や新しい日が、1日の中でも入るため）
    db_query(database_url, "UPDATE sync_runs SET started_at = started_at - interval '61 minutes'")
    assert (await logged_in.post("/api/sync/refresh", json=refresh)).json()["running"] == ["gsc"]
    await app.state.auto_sync.wait()

async def test_refresh_always_fetches_ga4(app: FastAPI, logged_in: AsyncClient) -> None:
    # GA4 の「更新」は、取り終えていても毎回取り直す（今日の途中の数字を新しくするため。2026-12-01 利用者の決定）
    await add_site(logged_in, "900000001")
    await logged_in.post("/api/sync", json={})
    await app.state.auto_sync.wait()
    for _ in range(2):
        assert (await logged_in.post("/api/sync/refresh", json={"sources": ["ga4"]})).json()["running"] == ["ga4"]
        await app.state.auto_sync.wait()


async def test_open_syncs_only_own_sites(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    # ほかの顧客のサイト（Search Console を紐づけ済み）は取らない
    other = other_tenant(database_url)
    [(other_site,)] = db_query(
        database_url,
        "INSERT INTO sites (tenant_id, name, sort_order, timezone) VALUES (%s, '別の顧客のサイト', 1, 'Asia/Tokyo') RETURNING id",
        (other,),
    )
    db_query(
        database_url,
        "INSERT INTO connections (site_id, source, auth_method, target) VALUES (%s, 'gsc', 'google', 'sc-domain:other.example')",
        (other_site,),
    )
    # 自分のサイトに紐づけが無ければ、何も始めない
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == []
    await add_site(logged_in, "900000001", "sc-domain:logishift.example")
    assert (await logged_in.post("/api/sync", json={})).json()["running"] == ["gsc", "ga4"]
    await app.state.auto_sync.wait()
    assert db_query(database_url, "SELECT count(*) FROM sync_runs WHERE site_id = %s", (other_site,)) == [(0,)]
    assert _synced(database_url)["gsc"] > 0


async def test_open_sync_requires_login(client: AsyncClient) -> None:
    assert (await client.post("/api/sync", json={})).status_code == 401
    assert (await client.get("/api/sync")).status_code == 401


async def test_concurrent_gsc_syncs_do_not_collide(app: FastAPI, logged_in: AsyncClient) -> None:
    # 画面を開いたときの取り込みと、手で動かすコマンドが、同じサイトを同時に取っても、同じ日の行は重ならない（サイトマップも）
    await linked_site(logged_in)
    first, second = await asyncio.gather(syncer(app).run({"gsc"}), syncer(app).run({"gsc"}))
    assert all(o.error is None for o in [*first, *second]), [o.error for o in [*first, *second]]
