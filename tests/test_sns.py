"""SNS の画面のデモの API（GET /api/demo/sns・GET /api/demo/sns/posts/item）と、共通の組み立て（glance/sns/build.py）。
本物（Buffer の取り込みと GET /api/sns…）は tests/test_buffer.py。"""

from datetime import date, datetime

from httpx import AsyncClient

from glance.jst import JST
from glance.periods import Range
from glance.report import TOP
from glance.sns.build import PostRow, SiteInfo, build_sns, inflow_range
from glance.sync.buffer import FETCH_DAYS
from tests.conftest import db_query

SITES = ["デモサイト A", "デモサイト B", "デモサイト C"]
TOTAL_KEYS = ("posts", "views", "reactions", "comments")


async def test_demo_overview_needs_no_login_and_touches_no_data(client: AsyncClient, database_url: str) -> None:
    response = await client.get("/api/demo/sns?period=last_28_days&compare=previous_period")
    assert response.status_code == 200
    body = response.json()
    assert body["network"] == "all"
    assert [s["name"] for s in body["sites"]] == SITES
    for site in body["sites"]:
        assert len(site["daily"]) == len(site["compare_daily"]) == 28
        # 合計は、日ごとの和。投稿の表は表示の多い順に TOP 件まで
        for key in TOTAL_KEYS:
            assert site["totals"][key] == sum(d[key] for d in site["daily"])
        views = [p["views"] for p in site["posts"]]
        assert views == sorted(views, reverse=True) and len(views) <= TOP
        # クリックは X だけ、引用は Threads だけ
        for post in site["posts"]:
            assert (post["clicks"] is not None) == (post["network"] == "x")
            assert (post["quotes"] is not None) == (post["network"] == "threads")
            assert post["url"] is None  # デモは、実在しない投稿を指さない
            assert "site_id" not in post  # 組み立ての中のサイト ID は、応答に出さない（応答の型は SnsPost）
    # GA4 を連携していないサイト（デモサイト C）は、記事への流入を数えられない
    assert body["sites"][2]["totals"]["inflow"] is None
    assert body["sites"][0]["totals"]["inflow"] is not None
    # 同じ条件なら同じ数字
    again = (await client.get("/api/demo/sns?period=last_28_days&compare=previous_period")).json()
    assert again == body
    assert db_query(database_url, "SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM sites)") == [(0, 0)]


async def test_demo_network_filter(client: AsyncClient) -> None:
    every = (await client.get("/api/demo/sns?period=last_7_days&compare=none")).json()
    x = (await client.get("/api/demo/sns?period=last_7_days&compare=none&network=x")).json()
    threads = (await client.get("/api/demo/sns?period=last_7_days&compare=none&network=threads")).json()
    assert every["compare"] is None and every["sites"][0]["compare_totals"] is None
    # サイトは SNS の絞り込みに関係なく全部出す。X だけのサイト（デモサイト C）は、Threads を選ぶと 0
    assert [s["name"] for s in x["sites"]] == [s["name"] for s in threads["sites"]] == SITES
    assert threads["sites"][2]["totals"]["posts"] == 0 and threads["sites"][2]["posts"] == []
    assert {p["network"] for s in threads["sites"] for p in s["posts"]} == {"threads"}
    # すべて ＝ X ＋ Threads
    for site, x_site, threads_site in zip(every["sites"], x["sites"], threads["sites"], strict=True):
        for key in TOTAL_KEYS:
            assert site["totals"][key] == x_site["totals"][key] + threads_site["totals"][key]


async def test_demo_post_item(client: AsyncClient) -> None:
    body = (await client.get("/api/demo/sns?period=last_7_days")).json()
    post = body["sites"][1]["posts"][0]  # デモサイト B（X と Threads の両方に送る）
    response = await client.get("/api/demo/sns/posts/item", params={"id": post["id"]})
    assert response.status_code == 200
    item = response.json()
    assert item["site_name"] == "デモサイト B"
    assert item["post"] == post
    # 同じ記事を、もう片方の SNS に送った投稿
    assert item["sibling"]["network"] != post["network"]
    assert item["sibling"]["path"] == post["path"]
    # 流入の日ごとを足すと、表の流入になる。数える日は投稿の日から FETCH_DAYS 日まで
    assert sum(d["sessions"] for d in item["inflow_daily"]) == post["inflow"]
    assert 1 <= len(item["inflow_daily"]) <= FETCH_DAYS
    # GA4 を連携していないサイトは、流入の日ごとも無い。X だけなので、もう片方の投稿も無い
    other = body["sites"][2]["posts"][0]
    item = (await client.get("/api/demo/sns/posts/item", params={"id": other["id"]})).json()
    assert item["inflow_daily"] is None and item["sibling"] is None


async def test_demo_post_item_not_found(client: AsyncClient) -> None:
    url = "/api/demo/sns/posts/item"
    for post_id in ("nothing", "9-20261201-0-x", "1-20261301-0-x", "1-29991201-0-x", "3-20261201-0-threads"):
        assert (await client.get(url, params={"id": post_id})).status_code == 404
    assert (await client.get(url)).status_code == 422


async def test_demo_rejects_bad_period(client: AsyncClient) -> None:
    assert (await client.get("/api/demo/sns?period=custom&start=2026-11-10&end=2026-11-01")).status_code == 400
    assert (await client.get("/api/demo/sns?period=last_7_days&shift=1")).status_code == 422
    assert (await client.get("/api/demo/sns?network=facebook")).status_code == 422


def _row(site_id: int, post_id: str, sent: datetime, views: int, inflow: int | None) -> PostRow:
    return PostRow(
        site_id=site_id, id=post_id, network="x", sent_at=sent, text="", path=None, url=None,
        views=views, reactions=1, comments=0, reposts=0, clicks=0, quotes=None, inflow=inflow,
    )


def test_build_cuts_by_sent_day_in_jst() -> None:
    # 日本時間で数える（12/2 0:30 JST は、UTC では 12/1）
    early = datetime(2026, 12, 2, 0, 30, tzinfo=JST)
    rows = [_row(1, "a", early, 10, None), _row(1, "b", datetime(2026, 11, 30, 12, 0, tzinfo=JST), 99, 3)]
    sns = build_sns("all", [SiteInfo(1, "S")], rows, Range(date(2026, 12, 1), date(2026, 12, 2)), None, date(2026, 12, 2))
    site = sns.sites[0]
    assert [d.posts for d in site.daily] == [0, 1]
    assert site.totals.posts == 1 and site.totals.views == 10
    # 期間の投稿に、流入を数えられるものが1つも無ければ None（0 ではない）
    assert site.totals.inflow is None
    assert [p.id for p in site.posts] == ["a"]


def test_inflow_range() -> None:
    sent = date(2026, 12, 1)
    assert inflow_range(sent, date(2026, 12, 31)) == Range(sent, date(2026, 12, 14))
    # データのある最終日まで
    assert inflow_range(sent, date(2026, 12, 3)) == Range(sent, date(2026, 12, 3))
