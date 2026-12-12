"""Buffer（SNS の画面）: キーと紐づけの API、取り込み（glance.sync.buffer）、貯めた投稿と GA4 の流入からの集計
（glance.sns.service・GET /api/sns…）、画面を開いたときの1日1回の取り込み。"""

import json
from datetime import UTC, date, datetime, timedelta

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from glance.buffer.client import BufferKeyInvalid, BufferUnavailable, RealBufferClient, SentPosts
from glance.jst import JST
from glance.sync.buffer import FETCH_DAYS, TRUNCATED_NOTE, post_link
from glance.sync.common import months_ago
from tests.conftest import add_site, at_noon, db_query, make_syncer, other_tenant

# API は今日（日本時間）で期間を決め、ダミーの Buffer も今日（日本時間）までの投稿を返す
TODAY = datetime.now(JST).date()
NOW = at_noon(TODAY)
KEY = "good-buffer-key-0123456789"


async def _link(client: AsyncClient, site_id: int, organization: str = "org-logishift") -> dict:
    key = (await client.post("/api/buffer/keys", json={"name": "LogiShift 用", "secret": KEY})).json()
    response = await client.put(f"/api/sites/{site_id}/buffer", json={"key_id": key["id"], "organization": organization})
    assert response.status_code == 204, response.text
    return key


def test_post_link() -> None:
    text = "要約です。\n\nリンク: https://www.logishift.example/2026/12/09/post-1/?utm_source=x&utm_medium=social\n\n#物流"
    assert post_link(text) == ("/2026/12/09/post-1/", "x")
    # UTM の無い URL はパスだけ。URL の無い本文は何も無い
    assert post_link("リンク: https://www.logishift.example/%E7%89%A9%E6%B5%81/") == ("/物流/", None)
    assert post_link("URL なし") == (None, None)


async def test_buffer_keys(logged_in: AsyncClient, database_url: str) -> None:
    bad = await logged_in.post("/api/buffer/keys", json={"name": "k", "secret": "bad-key-0123456789"})
    assert bad.status_code == 400
    key = (await logged_in.post("/api/buffer/keys", json={"name": "k", "secret": KEY})).json()
    assert key == {"id": key["id"], "name": "k", "last4": KEY[-4:]}
    [(stored,)] = db_query(database_url, "SELECT key_encrypted FROM buffer_keys")
    assert KEY not in stored
    # 紐づけ先は組織。値は ID、画面には名前と中の SNS（X を先に）
    organizations = (await logged_in.get(f"/api/buffer/keys/{key['id']}/organizations")).json()
    assert organizations == [
        {"value": "org-logishift", "label": "LogiShift（X・Threads）"},
        {"value": "org-other", "label": "別の組織（Threads）"},
    ]


async def test_buffer_requires_login(client: AsyncClient) -> None:
    assert (await client.get("/api/buffer/keys")).status_code == 401
    assert (await client.get("/api/sns")).status_code == 401
    assert (await client.get("/api/sns/posts/item", params={"id": "x"})).status_code == 401


async def test_link_buffer(logged_in: AsyncClient) -> None:
    site = await add_site(logged_in, "900000001")
    key = await _link(logged_in, site["id"])
    links = (await logged_in.get("/api/sites")).json()[0]["links"]
    assert (links["buffer_organization"], links["buffer_key_id"]) == ("org-logishift", key["id"])
    # そのキーで見られない組織は受け付けない。外せる
    bad = await logged_in.put(f"/api/sites/{site['id']}/buffer", json={"key_id": key["id"], "organization": "org-nope"})
    assert bad.status_code == 400
    assert (await logged_in.put(f"/api/sites/{site['id']}/buffer", json={"organization": None})).status_code == 204
    links = (await logged_in.get("/api/sites")).json()[0]["links"]
    assert (links["buffer_organization"], links["buffer_key_id"]) == (None, None)


async def test_sync_reads_posts_and_rewrites_latest(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await add_site(logged_in, "900000001")
    await _link(logged_in, site["id"])
    [outcome] = await make_syncer(app, NOW).run({"buffer"})
    # 初めては3ヶ月前の月初から。X と Threads の投稿を、記事ごとに1件ずつ
    assert outcome.error is None and outcome.start == months_ago(TODAY, 3) and outcome.end == TODAY
    days = (TODAY - months_ago(TODAY, 3)).days + 1
    assert outcome.rows == days * 2 * 2
    rows = db_query(
        database_url,
        "SELECT network, views, clicks, quotes, path, utm_source FROM buffer_posts WHERE post_id LIKE %s ORDER BY network",
        (f"org-logishift-{TODAY:%Y%m%d}-0-%",),
    )
    path = f"/{TODAY:%Y/%m/%d}/post-{TODAY:%m%d}0/"
    assert [(r[0], r[2] is not None, r[3] is not None, r[4], r[5]) for r in rows] == [
        ("threads", False, True, path, "threads"),
        ("x", True, False, path, "x"),
    ]
    # 2回目からは、送信から14日以内だけを読み、同じ投稿は書き換える（行は増えない）
    db_query(database_url, "UPDATE buffer_posts SET views = 0")
    [again] = await make_syncer(app, NOW).run({"buffer"})
    assert again.start == TODAY - timedelta(days=FETCH_DAYS - 1) and again.rows == FETCH_DAYS * 2 * 2
    assert db_query(database_url, "SELECT count(*) FROM buffer_posts") == [(days * 2 * 2,)]
    [(refreshed, kept)] = db_query(
        database_url,
        "SELECT count(*) FILTER (WHERE views > 0), count(*) FILTER (WHERE views = 0) FROM buffer_posts",
    )
    assert (refreshed, kept) == (FETCH_DAYS * 2 * 2, (days - FETCH_DAYS) * 2 * 2)


async def test_relinking_to_another_organization_refetches(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await add_site(logged_in, "900000001")
    key = await _link(logged_in, site["id"])
    await make_syncer(app, NOW).run({"buffer"})
    linked = await logged_in.put(f"/api/sites/{site['id']}/buffer", json={"key_id": key["id"], "organization": "org-other"})
    assert linked.status_code == 204
    # 前の組織の投稿と取得ログを消し、次は新しい組織の過去分から取る
    assert db_query(database_url, "SELECT count(*) FROM buffer_posts") == [(0,)]
    [outcome] = await make_syncer(app, NOW).run({"buffer"})
    assert outcome.start == months_ago(TODAY, 3)
    assert db_query(database_url, "SELECT DISTINCT network FROM buffer_posts") == [("threads",)]


def _add_inflow(database_url: str, site_id: int, day: date, source: str, path: str, sessions: int) -> None:
    """記事（path）への GA4 の流入。ランディングページは、本物の GA4 と同じく末尾の / を外して入れる
    （記事の URL が /2026/12/09/post-1/ でも、GA4 の landingPage は /2026/12/09/post-1）。"""
    db_query(
        database_url,
        "INSERT INTO ga4_utm_device (site_id, date, source, medium, campaign, term, content, device, language, landing_page,"
        " sessions, engaged_sessions, page_views, engagement_seconds, key_events)"
        " VALUES (%s, %s, %s, 'social', '(not set)', '(not set)', '(not set)', 'mobile', 'ja', %s, %s, 0, 0, 0, 0)",
        (site_id, day, source, path.rstrip("/"), sessions),
    )


async def test_sns_report(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await add_site(logged_in, "900000001")
    await _link(logged_in, site["id"])
    # まだ取り込んでいなければ、数字の最終日は無い（画面は「まだ取り込んでいない」と出す）
    before = (await logged_in.get("/api/sns?period=last_7_days")).json()
    assert before["data_until"] is None and [s["name"] for s in before["sites"]] == ["LogiShift"]
    await make_syncer(app, NOW).run({"buffer"})
    # 記事への流入: 4日前の X の投稿の記事に、x / social で投稿の日と次の日に来た分。ほかの参照元は数えない
    sent = TODAY - timedelta(days=4)
    path = f"/{sent:%Y/%m/%d}/post-{sent:%m%d}0/"
    _add_inflow(database_url, site["id"], sent, "x", path, 3)
    _add_inflow(database_url, site["id"], sent + timedelta(days=1), "x", path, 2)
    _add_inflow(database_url, site["id"], sent + timedelta(days=1), "google", path, 9)
    body = (await logged_in.get("/api/sns?period=last_7_days&compare=previous_period")).json()
    # 数字の最終日は前日（Buffer は数字を1日1回読む）
    until = TODAY - timedelta(days=1)
    assert body["data_until"] == until.isoformat()
    assert body["period"] == {"start": (until - timedelta(days=6)).isoformat(), "end": until.isoformat()}
    [sns] = body["sites"]
    assert sns["totals"]["posts"] == 7 * 2 * 2 and sns["compare_totals"]["posts"] == 7 * 2 * 2
    assert sns["totals"]["inflow"] == 5
    x_post = next(p for p in sns["posts"] if p["id"] == f"org-logishift-{sent:%Y%m%d}-0-twitter")
    assert x_post["inflow"] == 5 and x_post["network"] == "x" and x_post["clicks"] is not None
    threads_post = next(p for p in sns["posts"] if p["id"] == f"org-logishift-{sent:%Y%m%d}-0-threads")
    assert threads_post["inflow"] == 0
    # Threads だけを選ぶと、Threads の投稿だけ
    threads = (await logged_in.get("/api/sns?period=last_7_days&network=threads")).json()
    assert {p["network"] for p in threads["sites"][0]["posts"]} == {"threads"}

    # 投稿の中身: 流入の日ごと（投稿の日から、数字の最終日まで）と、同じ記事の Threads の投稿
    item = (await logged_in.get("/api/sns/posts/item", params={"id": x_post["id"]})).json()
    assert item["site_name"] == "LogiShift" and item["post"] == x_post
    assert [d["sessions"] for d in item["inflow_daily"]] == [3, 2, 0, 0]
    assert [d["date"] for d in item["inflow_daily"]] == [(sent + timedelta(days=i)).isoformat() for i in range(4)]
    assert item["sibling"]["id"] == threads_post["id"]
    assert (await logged_in.get("/api/sns/posts/item", params={"id": "nothing"})).status_code == 404


async def test_sns_is_per_tenant(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await add_site(logged_in, "900000001")
    await _link(logged_in, site["id"])
    await make_syncer(app, NOW).run({"buffer"})
    [(post_id,)] = db_query(database_url, "SELECT post_id FROM buffer_posts LIMIT 1")
    # ほかの顧客に移すと、見えない（無いのと同じ）
    db_query(database_url, "UPDATE sites SET tenant_id = %s", (other_tenant(database_url),))
    assert (await logged_in.get("/api/sns")).json()["sites"] == []
    assert (await logged_in.get("/api/sns/posts/item", params={"id": post_id})).status_code == 404


async def test_open_and_refresh_sync_buffer_once_a_day(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await add_site(logged_in, "900000001")
    await _link(logged_in, site["id"])
    assert "buffer" in (await logged_in.post("/api/sync", json={})).json()["running"]
    await app.state.auto_sync.wait()
    # 同じ日は、開き直しても「更新」でも取り直さない（Buffer は数字を1日1回しか新しくせず、回数の枠を投稿と分け合うため）
    assert "buffer" not in (await logged_in.post("/api/sync", json={})).json()["running"]
    assert (await logged_in.post("/api/sync/refresh", json={"sources": ["buffer"]})).json()["running"] == []
    # 今日の回が失敗していれば、「更新」で取り直す
    db_query(database_url, "UPDATE sync_runs SET ok = false WHERE source = 'buffer'")
    assert (await logged_in.post("/api/sync/refresh", json={"sources": ["buffer"]})).json()["running"] == ["buffer"]
    await app.state.auto_sync.wait()


async def test_sync_logs_bad_key(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    site = await add_site(logged_in, "900000001")
    await _link(logged_in, site["id"])
    db_query(database_url, "UPDATE buffer_keys SET key_encrypted = %s", (app.state.cipher.encrypt("bad-key-0123456789"),))
    [outcome] = await make_syncer(app, NOW).run({"buffer"})
    assert outcome.error is not None and "BufferKeyInvalid" in outcome.error
    assert db_query(database_url, "SELECT count(*) FROM buffer_posts") == [(0,)]


async def test_real_client_pages_and_errors() -> None:
    since = datetime(2026, 12, 7, tzinfo=UTC)
    calls: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        calls.append(body["variables"])
        assert request.headers["Authorization"] == "Bearer k"
        node = {
            "id": f"p{len(calls)}", "channelId": "c", "channelService": "twitter", "text": "t",
            "sentAt": "2026-12-08T00:00:00.000Z", "dueAt": "2026-12-08T00:00:00.000Z", "externalLink": None,
            "metrics": [{"type": "impressions", "value": 12.0}],
        }
        more = len(calls) == 1
        page = {"edges": [{"node": node}], "pageInfo": {"hasNextPage": more, "endCursor": "next" if more else None}}
        return httpx.Response(200, json={"data": {"posts": page}})

    sent = await RealBufferClient(httpx.MockTransport(handler)).sent_posts("k", "org", since)
    posts = sent.posts
    # 1ページ100件で、次のページは endCursor から。日付は dueAt の範囲で絞る
    assert [p.id for p in posts] == ["p1", "p2"] and posts[0].metrics == {"impressions": 12} and not sent.truncated
    assert [c["after"] for c in calls] == [None, "next"] and calls[0]["first"] == 100
    assert calls[0]["start"] == "2026-12-07T00:00:00+00:00"

    def denied(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={})

    with pytest.raises(BufferKeyInvalid):
        await RealBufferClient(httpx.MockTransport(denied)).organizations("k")

    def limited(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "30"}, json={})

    with pytest.raises(BufferUnavailable):
        await RealBufferClient(httpx.MockTransport(limited)).organizations("k")

    def unauthenticated(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"errors": [{"message": "no", "extensions": {"code": "UNAUTHENTICATED"}}]})

    with pytest.raises(BufferKeyInvalid):
        await RealBufferClient(httpx.MockTransport(unauthenticated)).organizations("k")

    # JSON でない応答（障害中のページなど）と、data の無い応答は、接続できないのと同じに扱う（500 にしない）
    def html(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>maintenance</html>")

    def empty(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={})

    for broken in (html, empty):
        with pytest.raises(BufferUnavailable):
            await RealBufferClient(httpx.MockTransport(broken)).organizations("k")


async def test_real_client_marks_truncated() -> None:
    # 読むページの上限に達したら、読み切れなかったことを返す
    def endless(_request: httpx.Request) -> httpx.Response:
        page = {"edges": [], "pageInfo": {"hasNextPage": True, "endCursor": "next"}}
        return httpx.Response(200, json={"data": {"posts": page}})

    sent = await RealBufferClient(httpx.MockTransport(endless)).sent_posts("k", "org", datetime(2026, 12, 1, tzinfo=UTC))
    assert sent.truncated


def test_post_link_picks_the_article() -> None:
    # 出典など別のサイトの URL が先にあっても、UTM の付いた記事の URL を選ぶ
    text = "出典 https://news.example/a 詳しくは https://www.logishift.example/x/?utm_source=x&utm_medium=social"
    assert post_link(text) == ("/x/", "x")
    # 全角のかっこ・句点は URL に含めない。終わりの ASCII のかっこも外す
    assert post_link("（https://www.logishift.example/y/?utm_medium=social&utm_source=threads）。") == ("/y/", "threads")
    assert post_link("(https://www.logishift.example/z/?utm_source=x)") == ("/z/", "x")


async def test_sync_reads_from_last_fetch_after_a_gap(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    # 間が空いたら（画面を開かなかった・失敗が続いた）、前に取り込んだ日から読む（その間に送った投稿を抜かさない）
    site = await add_site(logged_in, "900000001")
    await _link(logged_in, site["id"])
    await make_syncer(app, NOW).run({"buffer"})
    gap = TODAY - timedelta(days=30)
    db_query(database_url, "UPDATE sync_runs SET end_date = %s WHERE source = 'buffer'", (gap,))
    [outcome] = await make_syncer(app, NOW).run({"buffer"})
    assert outcome.start == gap


async def test_sync_notes_truncation(app: FastAPI, logged_in: AsyncClient, database_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    site = await add_site(logged_in, "900000001")
    await _link(logged_in, site["id"])

    async def truncated(_self: object, api_key: str, organization_id: str, since: datetime) -> SentPosts:
        return SentPosts([], truncated=True)

    monkeypatch.setattr(type(app.state.buffer_client), "sent_posts", truncated)
    [outcome] = await make_syncer(app, NOW).run({"buffer"})
    assert outcome.error is None and outcome.note == TRUNCATED_NOTE


async def test_one_organization_per_site(logged_in: AsyncClient) -> None:
    # 同じ組織は、顧客の中で1つのサイトにだけ紐づけられる（投稿の ID が重ならないように）
    a = await add_site(logged_in, "900000001")
    b = await add_site(logged_in, "900000002")
    key = await _link(logged_in, a["id"])
    taken = await logged_in.put(f"/api/sites/{b['id']}/buffer", json={"key_id": key["id"], "organization": "org-logishift"})
    assert taken.status_code == 409 and "LogiShift" in taken.json()["message"]
    # 同じサイトに紐づけ直すのはよい
    again = await logged_in.put(f"/api/sites/{a['id']}/buffer", json={"key_id": key["id"], "organization": "org-logishift"})
    assert again.status_code == 204


async def test_data_until_stops_with_the_last_success(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    # 取り込みが止まっていれば、数字の最終日は、最後に成功した取り込みの日の前日（止まった後の日を投稿0として出さない）
    site = await add_site(logged_in, "900000001")
    await _link(logged_in, site["id"])
    await make_syncer(app, NOW).run({"buffer"})
    stopped = TODAY - timedelta(days=5)
    db_query(database_url, "UPDATE sync_runs SET end_date = %s WHERE source = 'buffer'", (stopped,))
    body = (await logged_in.get("/api/sns?period=last_7_days")).json()
    assert body["data_until"] == (stopped - timedelta(days=1)).isoformat()
    assert body["period"]["end"] == body["data_until"]


async def test_inflow_goes_to_the_latest_post_of_the_same_article(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    # 同じ記事を同じ SNS に2回送ったら、その日の流入は、その日までに送った、いちばん新しい投稿だけに数える（二重に数えない）
    site = await add_site(logged_in, "900000001")
    await _link(logged_in, site["id"])
    await make_syncer(app, NOW).run({"buffer"})
    first, second = TODAY - timedelta(days=6), TODAY - timedelta(days=4)
    path = f"/{first:%Y/%m/%d}/post-{first:%m%d}0/"
    # 2本目（4日前の朝の X の投稿）の記事を、1本目と同じ記事にする
    db_query(
        database_url,
        "UPDATE buffer_posts SET path = %s WHERE post_id = %s",
        (path, f"org-logishift-{second:%Y%m%d}-0-twitter"),
    )
    for i in range(6):
        _add_inflow(database_url, site["id"], first + timedelta(days=i), "x", path, 10)
    body = (await logged_in.get("/api/sns?period=last_7_days")).json()
    posts = {p["id"]: p for p in body["sites"][0]["posts"]}
    assert posts[f"org-logishift-{first:%Y%m%d}-0-twitter"]["inflow"] == 20  # 送った日と次の日（2本目の前日まで）
    assert posts[f"org-logishift-{second:%Y%m%d}-0-twitter"]["inflow"] == 40  # 2本目の日から4日
    assert body["sites"][0]["totals"]["inflow"] == 60  # GA4 の合計と同じ
