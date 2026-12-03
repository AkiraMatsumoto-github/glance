"""アクセスの画面のデモの API（GET /api/demo/access…。glance/access/）。"""

from datetime import datetime, timedelta

from httpx import AsyncClient

from glance.access.bots import BotMatcher, bots_from_radar
from tests.conftest import db_query

SITES = ["デモサイト A", "デモサイト B", "デモサイト C", "デモサイト D", "デモサイト E"]


async def test_demo_overview_needs_no_login_and_touches_no_data(client: AsyncClient, database_url: str) -> None:
    response = await client.get("/api/demo/access?period=last_24_hours&compare=previous_period")
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    body = response.json()
    assert body["bucket"] == "hour"
    assert [s["name"] for s in body["sites"]] == SITES
    site = body["sites"][0]
    assert len(site["series"]) == len(site["compare_series"]) == 24
    assert site["totals"]["requests"] == sum(p["requests"] for p in site["series"])
    # デモサイト A は、9〜1時間前に無いページを探り回るアクセスがあるので、4xx が前の期間より多い
    assert site["totals"]["status_4xx"] > site["compare_totals"]["status_4xx"]
    assert site["totals"]["challenged"] > 0 and site["totals"]["blocked"] > 0
    assert db_query(database_url, "SELECT (SELECT count(*) FROM users), (SELECT count(*) FROM sites)") == [(0, 0)]


async def test_demo_periods(client: AsyncClient) -> None:
    week = (await client.get("/api/demo/access?period=last_7_days&compare=none")).json()
    # 直近7日・30日は1日ごと（1時間ごとは直近24時間だけ）
    assert week["bucket"] == "day" and len(week["sites"][0]["series"]) == 7
    assert week["compare"] is None and week["sites"][0]["compare_series"] is None
    month = (await client.get("/api/demo/access?period=last_30_days")).json()
    assert month["bucket"] == "day" and len(month["sites"][0]["series"]) == len(month["sites"][0]["compare_series"]) == 30
    assert (await client.get("/api/demo/access?period=last_90_days")).status_code == 422
    assert (await client.get("/api/demo/access?shift=1")).status_code == 422


async def test_demo_shift(client: AsyncClient) -> None:
    # ‹ で動かすと、期間の長さずつ前に。動かした期間は、最後の区切りの終わりまでそろった期間（2026-12-03 利用者の決定）
    now = (await client.get("/api/demo/access?period=last_7_days")).json()
    moved = (await client.get("/api/demo/access?period=last_7_days&shift=-1")).json()
    start, end = (datetime.fromisoformat(moved["period"][k]) for k in ("start", "end"))
    assert end - start == timedelta(days=7) and end == datetime.fromisoformat(now["period"]["start"])
    assert moved["compare"]["end"] == moved["period"]["start"]
    assert len(moved["sites"][0]["series"]) == len(moved["sites"][0]["compare_series"]) == 7
    day = (await client.get("/api/demo/access?period=last_24_hours&shift=-1")).json()
    start, end = (datetime.fromisoformat(day["period"][k]) for k in ("start", "end"))
    assert end - start == timedelta(hours=24) and len(day["sites"][0]["series"]) == 24
    assert day["sites"][0]["totals"]["requests"] == sum(p["requests"] for p in day["sites"][0]["series"])
    assert (await client.get("/api/demo/access?compare=previous_year")).status_code == 422


async def test_demo_site_tables(client: AsyncClient) -> None:
    body = (await client.get("/api/demo/access/sites/1")).json()
    assert set(body) == {"agents", "pages"}
    # 同じ UA でも、ボット判定の有無で別の行（偽物と見分けるため）
    assert {a["verified"] for a in body["agents"] if a["name"] == "Googlebot/2.1"} == {"Search Engine Crawler", None}
    gpt = next(a for a in body["agents"] if a["name"] == "GPTBot/1.3")
    assert gpt["blocked"] == gpt["status_403"] == gpt["requests"] > 0
    scanner = next(a for a in body["agents"] if a["name"] == "python-requests/2.32.3")
    assert scanner["compare_requests"] == 0 and scanner["status_404"] == scanner["requests"]
    probe = next(p for p in body["pages"] if p["path"] == "/wp-login.php")
    assert probe["status_404"] == probe["requests"] > 0
    assert [a["requests"] for a in body["agents"]] == sorted((a["requests"] for a in body["agents"]), reverse=True)
    assert (await client.get("/api/demo/access/sites/99")).status_code == 404


async def item(client: AsyncClient, kind: str, value: str, site: int = 1) -> dict:
    response = await client.get(f"/api/demo/access/sites/{site}/item", params={"kind": kind, "value": value})
    assert response.status_code == 200, response.text
    return response.json()


async def test_demo_agent_item(client: AsyncClient) -> None:
    # UA の中身は、返したステータスの内訳を出す。チャレンジで諦めた送り元（UA なし）は、チャレンジだけ
    gave_up = await item(client, "agent", "no-ua")
    assert [(s["status"], s["action"]) for s in gave_up["statuses"]] == [(403, "challenge")]
    # Googlebot と名乗る偽物（ボット判定なし）は、本物のページと、無いページ（404）に来ている
    fake = await item(client, "agent", "googlebot-unverified")
    assert fake["verified"] is None
    assert {(p["path"], p["status"]) for p in fake["pages"]} >= {("/glossary/wms", 200), ("/wp-login.php", 404)}
    assert {(s["status"], s["action"]) for s in fake["statuses"]} == {(200, None), (404, None)}
    # 表の数と、行を押したときの数はそろう
    table = (await client.get("/api/demo/access/sites/1")).json()
    row = next(a for a in table["agents"] if a["key"] == "googlebot-unverified")
    assert (fake["totals"]["requests"], fake["compare_requests"]) == (row["requests"], row["compare_requests"])
    assert sum(s["count"] for s in fake["statuses"]) == fake["totals"]["requests"]
    assert len(fake["series"]) == 24 and set(fake) >= {"statuses", "pages", "agents"}


async def test_demo_page_item(client: AsyncClient) -> None:
    table = (await client.get("/api/demo/access/sites/1")).json()
    # 無いページを探るアクセス: 返したのは 404 だけで、探り回った UA が出る
    probe = await item(client, "page", "/wp-login.php")
    assert [(s["status"], s["action"]) for s in probe["statuses"]] == [(404, None)]
    # 来た UA は、行の印でその UA の中身を開ける
    key = next(a["key"] for a in probe["agents"] if a["name"] == "python-requests/2.32.3")
    assert (await item(client, "agent", key))["title"] == "python-requests/2.32.3"
    row = next(p for p in table["pages"] if p["path"] == "/wp-login.php")
    assert (probe["totals"]["requests"], probe["totals"]["status_4xx"]) == (row["requests"], row["status_404"])
    # 本物のページ: ふつうに返した分、GPTBot をブロックした分、チャレンジを出した分
    top = await item(client, "page", "/")
    assert {(s["status"], s["action"]) for s in top["statuses"]} == {(200, None), (403, "block"), (403, "challenge")}
    assert top["pages"] == []
    assert (await client.get("/api/demo/access/sites/1/item", params={"kind": "page", "value": "/nothing"})).status_code == 404


async def test_demo_item_not_found(client: AsyncClient) -> None:
    url = "/api/demo/access/sites/1/item"
    # 押せる行は UA とページだけ
    assert (await client.get(url, params={"kind": "other", "value": "x"})).status_code == 422
    # 探り回る curl は、デモサイト B にだけ来る
    assert (await client.get(url, params={"kind": "agent", "value": "curl"})).status_code == 404
    assert (await client.get("/api/demo/access/sites/2/item", params={"kind": "agent", "value": "curl"})).status_code == 200
    assert (await client.get(url, params={"kind": "agent", "value": ""})).status_code == 422


# ── クローラー（Cloudflare Radar のボットの一覧で、UA を運営会社にまとめる。glance/access/bots.py）


def test_bot_matcher_uses_the_longest_pattern() -> None:
    matcher = BotMatcher(bots_from_radar([
        {"slug": "google", "name": "GoogleBot", "operator": "Google", "categories": [], "userAgentPatterns": ["Googlebot/"]},
        {"slug": "images", "name": "Google Images", "operator": "Google", "categories": [], "userAgentPatterns": ["Googlebot-Image"]},
        {"slug": "ads", "name": "AdSense", "operator": "Google", "categories": [],
         "userAgentPatterns": ["AppleWebKit/[WEBKIT_VERSION] (KHTML, like Gecko, GoogleAdSenseInfeed)"]},
        {"slug": "agent", "name": "Agent", "operator": "X", "categories": [], "userAgentPatterns": []},
    ]))
    assert matcher.match("Mozilla/5.0 (compatible; Googlebot/2.1; +http://www.google.com/bot.html)").name == "GoogleBot"
    assert matcher.match("Googlebot-Image/1.0").name == "Google Images"
    # 型の中の [WEBKIT_VERSION] のような印は、何にでも合う
    assert matcher.match("Mozilla/5.0 AppleWebKit/537.36 (KHTML, like Gecko, GoogleAdSenseInfeed) Chrome/1").name == "AdSense"
    assert matcher.match("Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/145.0.0.0 Safari/537.36") is None
    assert matcher.match("") is None


async def test_demo_crawlers_by_operator_and_site(client: AsyncClient) -> None:
    body = (await client.get("/api/demo/access/crawlers")).json()
    # 列のサイトは、画面が上のカードで選んだサイト（応答には持たない）
    assert set(body) == {"crawlers"}
    crawlers = {c["key"]: c for c in body["crawlers"]}
    google = crawlers["Google"]
    # 全サイトの列（サイトの並び順）。合計は画面が選んだサイトから出すので、API は返さない（2026-11-30）
    assert [s["site_id"] for s in google["sites"]] == [1, 2, 3, 4, 5]
    assert "totals" not in google and "compare_totals" not in google
    # Googlebot と名乗る偽物（ボット判定なし）は、デモサイト A の Google の「判定なし」に出る
    assert google["sites"][0]["unverified_requests"] > 0 and google["sites"][1]["unverified_requests"] == 0
    assert google["bots"][0] == "GoogleBot"
    assert sum(s["blocked"] for s in crawlers["OpenAI"]["sites"]) > 0
    # Radar の一覧に無いが、ボット判定のあるもの（PerplexityBot）は、最後の「一覧に無いボット」
    assert body["crawlers"][-1]["key"] == "other" and body["crawlers"][-1]["title"] == "一覧に無いボット"
    assert crawlers["Google"]["title"] == "Google"
    assert "PerplexityBot/1.0" in body["crawlers"][-1]["bots"]
    # 人のブラウザと道具（判定も一覧も無いもの）は入れない
    assert not any("Chrome" in b or "python" in b for c in body["crawlers"] for b in c["bots"])
    # 比べる期間の数は、サイトごと・指標ごとに返す（選んだサイトで、指標を切り替えても「前と比べて」を出すため）
    site_a = google["sites"][0]
    assert site_a["compare"]["unverified_requests"] < site_a["unverified_requests"]
    item = (await client.get("/api/demo/access/crawlers/item", params={"key": "Google", "sites": [1, 2, 3, 4, 5]})).json()
    assert sum(s["compare"]["requests"] for s in google["sites"]) == item["compare_requests"]
    none = (await client.get("/api/demo/access/crawlers?compare=none")).json()
    assert all(s["compare"] is None for s in none["crawlers"][0]["sites"])


async def test_demo_crawler_item(client: AsyncClient) -> None:
    url = "/api/demo/access/crawlers/item"
    every = [1, 2, 3, 4, 5]
    table = (await client.get("/api/demo/access/crawlers")).json()
    row = next(c for c in table["crawlers"] if c["key"] == "OpenAI")
    response = await client.get(url, params={"key": "OpenAI", "sites": every})
    assert response.status_code == 200
    item = response.json()
    # サイト×クローラーの、時間ごとの推移（全サイトを選んだとき）。表の数とそろう
    assert [s["site_id"] for s in item["sites"]] == [1, 2, 3, 4, 5]
    assert all(len(s["series"]) == 24 for s in item["sites"])
    assert [sum(p["requests"] for p in s["series"]) for s in item["sites"]] == [s["requests"] for s in row["sites"]]
    # 全サイトを選んだときの表の合計とそろう
    assert item["totals"] == {k: sum(s[k] for s in row["sites"]) for k in item["totals"]}
    assert (403, "block") in {(s["status"], s["action"]) for s in item["statuses"]}
    assert item["agents"][0]["name"] == "GPTBot/1.3"
    # 選んだサイトだけで作る（表と同じサイトの数にするため。2026-11-30 利用者の依頼）
    picked = (await client.get(url, params={"key": "OpenAI", "sites": [1, 3]})).json()
    mine = [s for s in row["sites"] if s["site_id"] in (1, 3)]
    assert [s["site_id"] for s in picked["sites"]] == [1, 3]
    assert picked["totals"] == {k: sum(s[k] for s in mine) for k in picked["totals"]}
    assert picked["compare_requests"] == sum(s["compare"]["requests"] for s in mine)
    assert sum(st["count"] for st in picked["statuses"]) == picked["totals"]["requests"]
    # 選ばないと断る。無いサイトが入っていれば、無いのと同じ
    assert (await client.get(url, params={"key": "OpenAI"})).status_code == 422
    assert (await client.get(url, params={"key": "OpenAI", "sites": [1, 99]})).status_code == 404
    other = (await client.get(url, params={"key": "other", "sites": every})).json()
    assert other["title"] == "一覧に無いボット"
    assert (await client.get(url, params={"key": "Nobody", "sites": every})).status_code == 404
