"""アクセスの画面のデモの API（GET /api/demo/access…。glance/access/）。"""

from httpx import AsyncClient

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
    assert week["bucket"] == "hour" and len(week["sites"][0]["series"]) == 168
    assert week["compare"] is None and week["sites"][0]["compare_series"] is None
    month = (await client.get("/api/demo/access?period=last_30_days")).json()
    assert month["bucket"] == "day" and len(month["sites"][0]["series"]) == len(month["sites"][0]["compare_series"]) == 30
    assert (await client.get("/api/demo/access?period=last_90_days")).status_code == 422
    assert (await client.get("/api/demo/access?compare=previous_year")).status_code == 422


async def test_demo_site_tables(client: AsyncClient) -> None:
    body = (await client.get("/api/demo/access/sites/1")).json()
    # 同じ名前でも、Cloudflare の確認の有無で別の行（偽物と見分けるため）
    assert {a["verified"] for a in body["agents"] if a["name"] == "Googlebot/2.1"} == {"Search Engine Crawler", None}
    gpt = next(a for a in body["agents"] if a["name"] == "GPTBot/1.3")
    assert gpt["blocked"] == gpt["status_403"] == gpt["requests"] > 0
    scanner = next(i for i in body["ips"] if i["agent"] == "python-requests/2.32.3")
    assert scanner["compare_requests"] == 0 and scanner["status_404"] == scanner["requests"]
    probe = next(p for p in body["pages"] if p["path"] == "/wp-login.php")
    assert probe["status_404"] == probe["requests"] > 0
    assert [i["requests"] for i in body["ips"]] == sorted((i["requests"] for i in body["ips"]), reverse=True)
    assert (await client.get("/api/demo/access/sites/99")).status_code == 404


async def item(client: AsyncClient, kind: str, value: str, site: int = 1) -> dict:
    response = await client.get(f"/api/demo/access/sites/{site}/item", params={"kind": kind, "value": value})
    assert response.status_code == 200, response.text
    return response.json()


async def test_demo_item(client: AsyncClient) -> None:
    # チャレンジの後にふつうに見た IP と、チャレンジで諦めた IP は、時刻順のまとめで見分けられる
    passed = await item(client, "ip", "192.0.2.45")
    assert [(r["status"], r["action"]) for r in passed["runs"]] == [(403, "challenge"), (200, None)]
    gave_up = await item(client, "ip", "2001:db8:5::3a")
    assert [(r["status"], r["action"]) for r in gave_up["runs"]] == [(403, "challenge")]
    # 名前の行は、その名前で来た IP を返す
    fake = await item(client, "agent", "googlebot-unverified")
    assert fake["verified"] is None and [i["ip"] for i in fake["ips"]] == ["198.51.100.7"]
    # 表の数と、行を押したときの数はそろう
    table = (await client.get("/api/demo/access/sites/1")).json()
    row = next(i for i in table["ips"] if i["ip"] == "192.0.2.45")
    assert (passed["totals"]["requests"], passed["compare_requests"]) == (row["requests"], row["compare_requests"])
    assert len(passed["series"]) == 24


async def test_demo_page_item(client: AsyncClient) -> None:
    table = (await client.get("/api/demo/access/sites/1")).json()
    # 無いページを探るアクセス: 返したのは 404 だけで、探り回った IP が出る
    probe = await item(client, "page", "/wp-login.php")
    assert [(s["status"], s["action"]) for s in probe["statuses"]] == [(404, None)]
    assert "203.0.113.24" in [i["ip"] for i in probe["ips"]]
    # 来た UA は、行の印でその UA の中身を開ける
    key = next(a["key"] for a in probe["agents"] if a["name"] == "python-requests/2.32.3")
    assert (await item(client, "agent", key))["title"] == "python-requests/2.32.3"
    row = next(p for p in table["pages"] if p["path"] == "/wp-login.php")
    assert (probe["totals"]["requests"], probe["totals"]["status_4xx"]) == (row["requests"], row["status_404"])
    # 本物のページ: ふつうに返した分、GPTBot をブロックした分、チャレンジを出した分
    top = await item(client, "page", "/")
    assert {(s["status"], s["action"]) for s in top["statuses"]} == {(200, None), (403, "block"), (403, "challenge")}
    assert top["pages"] == [] and top["runs"] == []
    assert (await client.get("/api/demo/access/sites/1/item", params={"kind": "page", "value": "/nothing"})).status_code == 404


async def test_demo_item_not_found(client: AsyncClient) -> None:
    url = "/api/demo/access/sites/1/item"
    assert (await client.get(url, params={"kind": "ip", "value": "203.0.113.250"})).status_code == 404
    # 探り回る curl は、デモサイト B にだけ来る
    assert (await client.get(url, params={"kind": "agent", "value": "curl"})).status_code == 404
    assert (await client.get("/api/demo/access/sites/2/item", params={"kind": "agent", "value": "curl"})).status_code == 200
    assert (await client.get(url, params={"kind": "query", "value": "/"})).status_code == 422
    assert (await client.get(url, params={"kind": "ip", "value": ""})).status_code == 422


# ── クローラー（Cloudflare Radar のボットの一覧で、UA を運営会社にまとめる。glance/access/bots.py）


def test_bot_matcher_uses_the_longest_pattern() -> None:
    from glance.access.bots import BotMatcher, bots_from_radar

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
    assert [s["name"] for s in body["sites"]] == SITES
    crawlers = {c["key"]: c for c in body["crawlers"]}
    google = crawlers["Google"]
    # 全サイトの列（サイトの並び順）と合計
    assert [s["site_id"] for s in google["sites"]] == [1, 2, 3, 4, 5]
    assert google["totals"]["requests"] == sum(s["requests"] for s in google["sites"])
    # Googlebot と名乗る偽物（ボット判定なし）は、デモサイト A の Google の「判定なし」に出る
    assert google["sites"][0]["unverified_requests"] > 0 and google["sites"][1]["unverified_requests"] == 0
    assert google["bots"][0] == "GoogleBot"
    assert crawlers["OpenAI"]["totals"]["blocked"] > 0
    # Radar の一覧に無いが、ボット判定のあるもの（PerplexityBot）は、最後の「一覧に無いボット」
    assert body["crawlers"][-1]["key"] == "other" and body["crawlers"][-1]["operator"] is None
    assert "PerplexityBot/1.0" in body["crawlers"][-1]["bots"]
    # 人のブラウザと道具（判定も一覧も無いもの）は入れない
    assert not any("Chrome" in b or "python" in b for c in body["crawlers"] for b in c["bots"])
    # UA の行にも、合ったボットと運営会社が入る
    site = (await client.get("/api/demo/access/sites/1")).json()
    row = next(a for a in site["agents"] if a["key"] == "googlebot-unverified")
    assert (row["bot"], row["operator"], row["verified"]) == ("GoogleBot", "Google", None)
    # 比べる期間の数は、指標ごとに返す（指標を切り替えても「前と比べて」を出すため）
    assert google["compare_totals"]["unverified_requests"] < google["totals"]["unverified_requests"]
    item = (await client.get("/api/demo/access/crawlers/item", params={"key": "Google"})).json()
    assert google["compare_totals"]["requests"] == item["compare_requests"]
    none = (await client.get("/api/demo/access/crawlers?compare=none")).json()
    assert none["crawlers"][0]["compare_totals"] is None


async def test_demo_crawler_item(client: AsyncClient) -> None:
    table = (await client.get("/api/demo/access/crawlers")).json()
    row = next(c for c in table["crawlers"] if c["key"] == "OpenAI")
    response = await client.get("/api/demo/access/crawlers/item", params={"key": "OpenAI"})
    assert response.status_code == 200
    item = response.json()
    # サイト×クローラーの、時間ごとの推移（全サイト）。表の数とそろう
    assert [s["site_id"] for s in item["sites"]] == [1, 2, 3, 4, 5]
    assert all(len(s["series"]) == 24 for s in item["sites"])
    assert [sum(p["requests"] for p in s["series"]) for s in item["sites"]] == [s["requests"] for s in row["sites"]]
    assert item["totals"] == row["totals"]
    assert (403, "block") in {(s["status"], s["action"]) for s in item["statuses"]}
    assert item["agents"][0]["name"] == "GPTBot/1.3"
    other = (await client.get("/api/demo/access/crawlers/item", params={"key": "other"})).json()
    assert other["title"] == "一覧に無いボット" and other["operator"] is None
    assert (await client.get("/api/demo/access/crawlers/item", params={"key": "Nobody"})).status_code == 404
