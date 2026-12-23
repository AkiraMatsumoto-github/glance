"""画面の主な流れを、ブラウザで確かめる（GLANCE_E2E=1 のときだけ。tests/e2e/conftest.py）。"""

import re

from playwright.sync_api import Locator, Page, expect


def _idle(page: Page) -> None:
    """取得中の印が消えるまで待つ。"""
    expect(page.get_by_text("取得中…")).to_have_count(0, timeout=20_000)


def _pull(page: Page, distance: int) -> None:
    """スマホで、中身を指で下に distance だけ引っ張って離す（Playwright に指で引く操作が無いので、Chrome に直接送る）。"""
    cdp = page.context.new_cdp_session(page)
    cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
    x, y = 195, 200
    cdp.send("Input.dispatchTouchEvent", {"type": "touchStart", "touchPoints": [{"x": x, "y": y}]})
    for step in range(1, 11):
        cdp.send("Input.dispatchTouchEvent", {"type": "touchMove", "touchPoints": [{"x": x, "y": y + distance * step / 10}]})
    cdp.send("Input.dispatchTouchEvent", {"type": "touchEnd", "touchPoints": []})
    cdp.send("Emulation.setTouchEmulationEnabled", {"enabled": False})
    cdp.detach()


def _site_card(page: Page, name: str) -> Locator:
    """サイトのカード。カードのどこを押しても切り替わるよう、チェックボックスはカードを覆う label の下にあるので、label を押す。"""
    return page.locator("label").filter(has=page.get_by_role("checkbox", name=name))


def test_demo_screens(page: Page, base_url: str) -> None:
    # ログインせずに見られる。数字はダミー
    page.goto(f"{base_url}/login")
    page.get_by_role("link", name="ログインせずにデモを見る").click()
    expect(page.get_by_text("デモサイト A").first).to_be_visible(timeout=20_000)
    _idle(page)

    # メニューの「GA4」は、リアルタイムとレポートを持ち、固定バーの［リアルタイム｜レポート］で移る（sns_design.md §2。
    # 2026-12-09 利用者の決定）。「GA4」を押すと、前に開いていた方を開く（初めはリアルタイム）
    nav = page.get_by_role("navigation")
    expect(nav.get_by_role("link")).to_have_count(5)
    expect(nav.get_by_role("link", name="GA4")).to_have_attribute("href", "/demo")
    page.get_by_role("button", name="レポート").click()
    page.wait_for_url(f"{base_url}/demo/ga4")
    expect(page.get_by_role("heading", name="推移", exact=True)).to_be_visible(timeout=20_000)
    expect(page.get_by_role("button", name="レポート")).to_have_attribute("aria-pressed", "true")
    expect(nav.get_by_role("link", name="GA4")).to_have_attribute("href", "/demo/ga4")
    _idle(page)

    page.get_by_role("navigation").get_by_role("link", name="SEO").click()
    expect(page.get_by_role("heading", name="日ごとの推移", exact=True)).to_be_visible(timeout=20_000)
    _idle(page)
    headings = page.get_by_role("heading", level=2).all_inner_texts()
    assert headings[:2] == ["日ごとの推移", "インデックス"]
    page.get_by_role("button", name="Bing").click()
    _idle(page)
    expect(page.get_by_role("group", name="指標").last).to_contain_text("クロールエラー")

    # アクセス（Cloudflare）: 全サイトの様子と、1つのサイトの内訳（UA・ページ。IP は取らない）
    page.get_by_role("navigation").get_by_role("link", name="アクセス").click()
    expect(page.get_by_role("heading", name="リクエストの推移")).to_be_visible(timeout=20_000)
    _idle(page)
    headings = page.get_by_role("heading", level=2).all_inner_texts()
    assert headings == ["リクエストの推移", "クローラー", "サイト別", "UA", "ページ"]
    # クローラー（運営会社×全サイト）の行を押すと、サイトごとの推移などの中身が出る
    crawlers = page.locator("section").filter(has=page.get_by_role("heading", name="クローラー"))
    crawlers.get_by_role("row").filter(has_text="GoogleBot").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="サイトごとの推移（1時間ごと）")).to_be_visible(timeout=20_000)
    expect(dialog.get_by_role("cell", name="Googlebot-Image/1.0")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    # 見出しを押すと、その列で並べ替える（2026-12-01 利用者の決定）。初めは合計の多い順で、もう一度押すと逆向き
    total = crawlers.get_by_role("columnheader", name="合計")
    expect(total).to_have_attribute("aria-sort", "descending")
    total.get_by_role("button").click()
    expect(total).to_have_attribute("aria-sort", "ascending")
    crawlers.get_by_role("columnheader", name="クローラー").get_by_role("button").click()
    expect(crawlers.get_by_role("columnheader", name="クローラー")).to_have_attribute("aria-sort", "ascending")
    # 上のカードで外したサイトは、クローラーの表の列と合計、押したときの中身から外れる（2026-11-30 利用者の依頼）
    expect(crawlers.get_by_role("columnheader", name="デモサイト A")).to_be_visible()
    _site_card(page, "デモサイト A").click()
    expect(crawlers.get_by_role("columnheader", name="デモサイト A")).to_have_count(0)
    crawlers.get_by_role("row").filter(has_text="GoogleBot").click()
    expect(dialog.get_by_role("heading", name="サイトごとの推移（1時間ごと）")).to_be_visible(timeout=20_000)
    expect(dialog.get_by_text("デモサイト B").first).to_be_visible()
    expect(dialog.get_by_text("デモサイト A")).to_have_count(0)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    _site_card(page, "デモサイト A").click()
    expect(crawlers.get_by_role("columnheader", name="デモサイト A")).to_be_visible()
    # UA の行のどこを押しても開く（名前ではなく、回数のセルを押す）。返したステータスの内訳が出る
    ua = page.locator("section").filter(has=page.get_by_role("heading", name="UA", exact=True))
    ua.get_by_role("row").filter(has_text="Chrome 145 / Windows").first.get_by_role("cell").nth(3).click()
    expect(dialog.get_by_role("cell", name="チャレンジ", exact=True)).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    # ページを押すと、返したステータスの内訳と、来た UA が出る。UA の表から、その UA の中身に移る
    page.get_by_role("button", name="/wp-login.php").click()
    expect(dialog.get_by_role("heading", name="UA", exact=True)).to_be_visible(timeout=20_000)
    dialog.get_by_role("row").filter(has_text="python-requests/2.32.3").click()
    expect(dialog.get_by_role("heading", name="python-requests/2.32.3")).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    page.get_by_label("サイト", exact=True).select_option(label="デモサイト B")
    _idle(page)
    expect(page.get_by_role("button", name="curl/8.5.0")).to_be_visible(timeout=20_000)

    # GA4: 全サイトの様子（カード・推移・チャネル・内訳）と、ページ・国・イベントの表（国とイベントは別々の表）。
    # 前に開いていたレポートが開く
    page.get_by_role("navigation").get_by_role("link", name="GA4").click()
    page.wait_for_url(f"{base_url}/demo/ga4")
    expect(page.get_by_role("heading", name="推移", exact=True)).to_be_visible(timeout=20_000)
    _idle(page)
    headings = page.get_by_role("heading", level=2).all_inner_texts()
    assert headings[:3] == ["推移", "チャネル", "参照元/メディア"]
    assert headings[-3:] == ["ページ", "国", "イベント"]
    channels = page.locator("section").filter(has=page.get_by_role("heading", name="チャネル"))
    expect(channels.get_by_role("cell", name="Organic Search")).to_be_visible()
    # 推移のカード（と縦の線・大きい点）は、いちばん上の線より下にあるときだけ出し、スクロールしたら消す。次に動かすと、また出す
    # （2026-12-06 利用者の依頼。スマホで、線の無い所に触れただけでカードが出て、残っていた。PC のマウスも同じ決まり）
    chart = page.locator(".recharts-wrapper").first
    chart.scroll_into_view_if_needed()
    plot = chart.locator(".recharts-cartesian-grid").bounding_box()
    assert plot is not None
    cursor = chart.locator(".recharts-tooltip-cursor")
    # いちばん上の線がいちばん低い区切り（線の点の位置から選ぶ）。その上には、線の無い所がある
    x, top = chart.evaluate(
        """c => {
          const tops = new Map();
          for (const dot of c.querySelectorAll(".recharts-line-dots circle")) {
            const r = dot.getBoundingClientRect();
            const x = Math.round(r.x + r.width / 2);
            tops.set(x, Math.min(tops.get(x) ?? Infinity, r.y + r.height / 2));
          }
          return [...tops].reduce((a, b) => (b[1] > a[1] ? b : a));
        }"""
    )
    assert top > plot["y"] + 40
    page.mouse.move(x, plot["y"] + plot["height"] - 3)  # 横軸のすぐ上（どの線より下）
    expect(cursor).to_have_count(1)
    page.mouse.move(x + 1, plot["y"] + 3)  # いちばん上の目盛りのすぐ下（線より上）
    expect(cursor).to_have_count(0)
    page.mouse.move(x, plot["y"] + plot["height"] - 3)
    expect(cursor).to_have_count(1)
    page.get_by_role("main").evaluate("m => { m.scrollBy(0, 1); window.scrollBy(0, 1); }")
    expect(cursor).to_have_count(0)
    page.mouse.move(x + 1, plot["y"] + plot["height"] - 3)
    expect(cursor).to_have_count(1)
    # 上のカードで外したサイトは、チャネルの表の列と合計から外れる（2026-11-30 利用者の依頼）
    expect(channels.get_by_role("columnheader", name="デモサイト A")).to_be_visible()
    _site_card(page, "デモサイト A").click()
    expect(channels.get_by_role("columnheader", name="デモサイト A")).to_have_count(0)
    _site_card(page, "デモサイト A").click()
    expect(channels.get_by_role("columnheader", name="デモサイト A")).to_be_visible()
    # チャネル・参照元/メディアの行を押すと、サイトごとの推移と、そこから入ったランディングページが出る
    channels.get_by_role("row").filter(has_text="Organic Search").get_by_role("cell").nth(3).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="サイトごとの推移（1時間ごと）")).to_be_visible(timeout=20_000)
    expect(dialog.get_by_role("columnheader", name="ページ（タイトル / パス）")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    page.get_by_role("button", name="chatgpt.com / referral").click()
    expect(dialog.get_by_text("参照元/メディア", exact=True)).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    # 推移は、今日・昨日・7日間（既定）なら1時間ごとで始まる（2026-12-01 利用者の決定）。1時間ごとは、比べる期間も昨日までの
    # 14日と今日に入るときだけ（28日間は押せず、日ごとで出る）。期間を変えると、区切りはその期間の初めに戻る
    hourly = page.get_by_role("button", name="1時間ごと", exact=True)
    daily = page.get_by_role("button", name="日ごと", exact=True)
    period = page.get_by_label("期間", exact=True)
    expect(period).to_have_value("last_7_days")
    expect(hourly).to_have_attribute("aria-pressed", "true")
    daily.click()
    _idle(page)
    expect(daily).to_have_attribute("aria-pressed", "true")
    period.select_option("last_28_days")
    _idle(page)
    expect(daily).to_have_attribute("aria-pressed", "true")
    expect(hourly).to_be_disabled()
    # 今日（途中）・昨日（丸1日。2026-12-03 利用者の依頼）も1時間ごとで始まる
    for day in ("today", "yesterday"):
        period.select_option(day)
        _idle(page)
        expect(hourly).to_have_attribute("aria-pressed", "true")
    period.select_option("last_7_days")
    _idle(page)
    expect(hourly).to_have_attribute("aria-pressed", "true")
    # 固定バーの ‹ › で、期間の長さずつ動かす。いまの期間より先へは動かせない（2026-12-03 利用者の決定）。前の7日は、比べる
    # 期間が1時間ごとの数字のある日の外なので、日ごとで出る。› で戻ると、また1時間ごと
    back = page.get_by_role("button", name="期間を前へ")
    forward = page.get_by_role("button", name="期間を次へ")
    shown = back.locator("..")
    expect(forward).to_be_disabled()
    latest = shown.inner_text()
    back.click()
    _idle(page)
    expect(shown).not_to_have_text(latest)
    expect(forward).to_be_enabled()
    expect(daily).to_have_attribute("aria-pressed", "true")
    expect(hourly).to_be_disabled()
    forward.click()
    _idle(page)
    expect(shown).to_have_text(latest)
    expect(forward).to_be_disabled()
    expect(hourly).to_have_attribute("aria-pressed", "true")
    # 表は見出しで並べ替える（多い順・増えた順の切り替えは無い）。「前と比べて」は差の大きい順から
    landing = page.locator("section").filter(has=page.get_by_role("heading", name="ページ", exact=True))
    expect(landing.get_by_role("columnheader", name="セッション")).to_have_attribute("aria-sort", "descending")
    change = landing.get_by_role("columnheader", name="前と比べて")
    change.get_by_role("button").click()
    expect(change).to_have_attribute("aria-sort", "descending")
    expect(landing.get_by_role("columnheader", name="セッション")).to_have_attribute("aria-sort", "none")
    # 比べる期間は、フィルターの印を押して選ぶ。比べないと「前と比べて」の列が無くなる
    page.get_by_role("button", name="フィルター").click()
    compare = page.get_by_label("比べる", exact=True)
    compare.select_option("none")
    _idle(page)
    expect(change).to_have_count(0)
    compare.select_option("previous_period")
    _idle(page)
    expect(change).to_be_visible()
    page.keyboard.press("Escape")
    expect(compare).to_be_hidden()
    # ページ・国・イベントの表は、上のカードで選んだサイトだけで作る（2026-12-01 利用者の依頼）。2つ以上ならサイトの列を出す。
    # 国は日本語の名前で出す
    others = page.locator("section").filter(has=page.get_by_role("heading", name="国", exact=True))
    expect(others.get_by_role("columnheader", name="サイト")).to_be_visible()
    expect(others.get_by_role("cell", name="デモサイト A").first).to_be_visible()
    for name in ("デモサイト A", "デモサイト C", "デモサイト D", "デモサイト E"):
        _site_card(page, name).click()
    _idle(page)
    expect(others.get_by_role("columnheader", name="サイト")).to_have_count(0)
    expect(others.get_by_role("cell", name="日本", exact=True)).to_be_visible()
    # 1つも選ばなければ、表の代わりに「サイトを選んでください」
    _site_card(page, "デモサイト B").click()
    expect(others.get_by_text("サイトを選んでください。")).to_be_visible()

    # 条件はブラウザに保存し、画面を移っても読み込み直しても前の条件で開く（2026-12-01 利用者の決定）。SEO と GA4 は別々に持つ。
    # ‹ › で動かした位置は保存しない（開き直すと、いまの期間。2026-12-03 利用者の決定）。言語はフィルターの中
    page.get_by_label("期間", exact=True).select_option("this_month")
    page.get_by_role("button", name="フィルター").click()
    page.get_by_label("言語", exact=True).select_option("all")
    page.keyboard.press("Escape")
    _idle(page)
    page.get_by_role("button", name="期間を前へ").click()
    _idle(page)
    page.get_by_role("navigation").get_by_role("link", name="SEO").click()
    expect(page.get_by_label("期間", exact=True)).to_have_value("last_28_days")
    page.get_by_role("navigation").get_by_role("link", name="GA4").click()
    expect(page.get_by_label("期間", exact=True)).to_have_value("this_month")
    page.reload()
    expect(page.get_by_label("期間", exact=True)).to_have_value("this_month")
    expect(page.get_by_role("button", name="期間を次へ")).to_be_disabled()
    page.get_by_role("button", name="フィルター").click()
    expect(page.get_by_label("言語", exact=True)).to_have_value("all")
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="推移", exact=True)).to_be_visible(timeout=20_000)

    # リアルタイムに戻すと、メニューの「GA4」もリアルタイムを開く（読み込み直しても覚えている）。レポートに戻しておく
    page.get_by_role("button", name="リアルタイム").click()
    page.wait_for_url(f"{base_url}/demo")
    expect(page.get_by_role("heading", name="分ごとの推移")).to_be_visible(timeout=20_000)
    page.reload()
    nav.get_by_role("link", name="SEO").click()
    expect(page.get_by_role("heading", name="日ごとの推移", exact=True)).to_be_visible(timeout=20_000)
    nav.get_by_role("link", name="GA4").click()
    page.wait_for_url(f"{base_url}/demo")
    expect(page.get_by_role("heading", name="分ごとの推移")).to_be_visible(timeout=20_000)
    page.get_by_role("button", name="レポート").click()
    page.wait_for_url(f"{base_url}/demo/ga4")

    # SNS（Buffer の投稿。sns_design.md §3）: カード・推移・投稿の表と、投稿を押したときの中身
    page.get_by_role("navigation").get_by_role("link", name="SNS").click()
    expect(page.get_by_role("heading", name="投稿")).to_be_visible(timeout=20_000)
    _idle(page)
    assert page.get_by_role("heading", level=2).all_inner_texts() == ["推移", "投稿"]
    posts = page.locator("section").filter(has=page.get_by_role("heading", name="投稿"))
    expect(posts.get_by_role("columnheader", name="SNS")).to_be_visible()
    # フィルターの SNS で Threads を選ぶと、SNS の列を出さない。X だけのサイト（デモサイト C）も、0 のまま出す
    page.get_by_role("button", name="フィルター").click()
    page.get_by_label("SNS", exact=True).select_option("threads")
    page.keyboard.press("Escape")
    _idle(page)
    expect(_site_card(page, "デモサイト C")).to_have_count(1)
    expect(posts.get_by_role("columnheader", name="SNS")).to_have_count(0)
    # 行を押すと中身。同じ記事を、もう片方の SNS に送った投稿に移れる
    posts.get_by_role("row").nth(1).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="記事への流入（日ごと）")).to_be_visible(timeout=20_000)
    expect(dialog.get_by_role("heading", name="同じ記事の X の投稿")).to_be_visible()
    dialog.get_by_role("button").filter(has_text="表示").click()
    expect(dialog.get_by_role("heading", name="同じ記事の Threads の投稿")).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    page.get_by_role("button", name="フィルター").click()
    page.get_by_label("SNS", exact=True).select_option("all")
    page.keyboard.press("Escape")
    _idle(page)

    # 設定は見るだけ（デモにはログアウトも無く、その所に「ログイン」がある。2026-12-03 利用者の決定）
    page.get_by_role("navigation").get_by_role("link", name="設定", exact=True).click()
    expect(page.get_by_label("デモサイト Aの名前")).to_be_visible(timeout=20_000)
    expect(page.get_by_role("button", name="ログアウト")).to_have_count(0)
    expect(page.get_by_role("main").get_by_role("link", name="ログイン")).to_be_visible()
    assert page.get_by_role("button", name="削除").first.is_disabled()
    # Cloudflare の列: トークンと、そのトークンで見られるドメインが出る。保存はできない
    row = page.get_by_role("row").filter(has=page.get_by_label("デモサイト Aの名前"))
    row.get_by_role("cell").nth(5).get_by_role("button", name="変更").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("Cloudflare を設定")).to_be_visible(timeout=20_000)
    expect(dialog.get_by_label("demo-a.example")).to_be_checked()
    expect(dialog.get_by_text("末尾 demo")).to_be_visible()
    assert dialog.get_by_role("button", name="保存", exact=True).is_disabled()
    page.keyboard.press("Escape")
    # Buffer の列（SNS の画面）: キーと、そのキーで見られる組織が出る。D・E は「連携なし」
    row.get_by_role("cell").nth(6).get_by_role("button", name="変更").click()
    expect(dialog.get_by_text("Buffer を設定")).to_be_visible(timeout=20_000)
    expect(dialog.get_by_label("デモサイト A の組織（X・Threads）")).to_be_checked()
    assert dialog.get_by_role("button", name="保存", exact=True).is_disabled()
    page.keyboard.press("Escape")
    row_d = page.get_by_role("row").filter(has=page.get_by_label("デモサイト Dの名前"))
    expect(row_d.get_by_role("cell").nth(6)).to_contain_text("連携なし")

    # スマホでは、ヘッダーを出さず、メニューを画面の下に印だけで並べ、固定バーはそのすぐ上に置く（2026-12-03 利用者の決定）。
    # 印を押すと画面を移る
    page.set_viewport_size({"width": 390, "height": 700})
    nav = page.get_by_role("navigation")
    box = nav.bounding_box()
    assert box is not None and box["y"] + box["height"] == 700
    expect(page.get_by_role("link", name="Glance")).to_be_hidden()
    nav.get_by_role("link", name="SEO").click()
    expect(page.get_by_role("heading", name="日ごとの推移", exact=True)).to_be_visible(timeout=20_000)
    # SEO の固定バーは2行（1行目が Google/Bing、2行目が期間の操作と「更新」）で、2行目がメニューのすぐ上
    refresh = page.get_by_role("button", name="更新").bounding_box()
    engine = page.get_by_role("button", name="Google").bounding_box()
    assert refresh is not None and engine is not None
    assert engine["y"] < refresh["y"] < box["y"] < refresh["y"] + refresh["height"] + 20
    # ページ全体はスクロールせず、中身だけがスクロールする。メニューと固定バーは動かない（2026-12-04 の不具合。ページ全体を
    # スクロールしていて、iPhone の Safari でツールバーが縮むとメニューがずれた）。画面を移ると、中身はいちばん上に戻る
    main = page.get_by_role("main")
    main.evaluate("m => m.scrollBy(0, 2000)")
    assert main.evaluate("m => m.scrollTop") > 0 and page.evaluate("window.scrollY") == 0
    assert nav.bounding_box() == box
    assert page.get_by_role("button", name="更新").bounding_box() == refresh
    nav.get_by_role("link", name="GA4").click()
    expect(page.get_by_role("heading", name="推移", exact=True)).to_be_visible(timeout=20_000)
    assert main.evaluate("m => m.scrollTop") == 0

    # GA4 のレポートの固定バーも、1行目が［リアルタイム｜レポート］、2行目が期間の操作と「更新」。［リアルタイム｜レポート］は
    # ［Google｜Bing］より幅が要るので、540px でも2行に分け、期間と「更新」を同じ行に置く（2026-12-09。初めは 512px で分けていて、
    # 512〜550px ほどで「更新」だけが2行目に落ちた）
    _idle(page)
    for width in (390, 540):
        page.set_viewport_size({"width": width, "height": 700})
        switch = page.get_by_role("button", name="レポート").bounding_box()
        period = page.get_by_label("期間", exact=True).bounding_box()
        refresh = page.get_by_role("button", name="更新").bounding_box()
        assert switch is not None and period is not None and refresh is not None
        assert switch["y"] + switch["height"] < period["y"], width
        assert abs((period["y"] + period["height"] / 2) - (refresh["y"] + refresh["height"] / 2)) < 4, width
    page.set_viewport_size({"width": 390, "height": 700})

    # 中身をいちばん上から引っ張って離すと、「更新」と同じく数字を取り直す（2026-12-10 利用者の依頼。中身だけをスクロールする
    # 作りなので、ブラウザの「引っ張って再読み込み」が効かない）
    _idle(page)
    with page.expect_request(lambda r: "/api/demo/ga4?" in r.url):
        _pull(page, 300)
    _idle(page)

    # 国・イベントの表は、名前の列を中身の幅にし、数の列（初めの1つ）が画面に入る（2026-12-06 利用者の報告。ページの表と
    # 同じ幅にしていて、名前の列が広がり、数の列が画面の外に出ていた）
    _idle(page)
    for title, value in (("国", "セッション"), ("イベント", "回数")):
        section = page.locator("section").filter(has=page.get_by_role("heading", name=title, exact=True))
        head = section.get_by_role("columnheader", name=value).bounding_box()
        assert head is not None and head["x"] + head["width"] <= 390, title

    # 表とグラフの節は、画面の端から端まで広げる。表は列を中身の幅にし、長い題の列だけ幅を決めて省略する（2026-12-09 利用者の
    # 決定。初めは左右に余白と枠を取り、表も PC と同じ幅（760px）で、横にスクロールする量が多かった）
    pages = page.locator("section").filter(has=page.get_by_role("heading", name="ページ", exact=True))
    panel = pages.bounding_box()
    assert panel is not None and panel["x"] == 0 and panel["width"] == 390
    assert pages.locator("table").evaluate("t => t.scrollWidth") < 760

    # 表の行を押して開く中身は、スマホでは画面の下に付け、上に暗い所を残す（押すと閉じる）。スクロールしても × は消えず、
    # 下の端の「閉じる」でも閉じる（2026-12-06 利用者の報告。ダイアログ全体がスクロールして × が流れ、外も押せなかった）
    channels = page.locator("section").filter(has=page.get_by_role("heading", name="チャネル", exact=True))
    channels.locator("tbody tr").first.click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="ランディングページ")).to_be_visible(timeout=20_000)
    dialog.evaluate("d => Promise.all(d.getAnimations().map(a => a.finished))")  # 開く動きが終わってから測る
    sheet = dialog.bounding_box()
    assert sheet is not None and sheet["y"] >= 700 * 0.1 - 1 and sheet["y"] + sheet["height"] == 700
    close = dialog.get_by_role("button", name="Close")
    before = close.bounding_box()
    body = dialog.locator(".overflow-y-auto").first
    body.evaluate("b => b.scrollBy(0, 2000)")
    assert body.evaluate("b => b.scrollTop") > 0 and close.bounding_box() == before
    dialog.get_by_role("button", name="閉じる", exact=True).click()
    expect(dialog).to_be_hidden()
    channels.locator("tbody tr").first.click()
    expect(dialog.get_by_role("heading", name="ランディングページ")).to_be_visible(timeout=20_000)
    page.mouse.click(195, 30)
    expect(dialog).to_be_hidden()


def test_policy_pages(page: Page, base_url: str) -> None:
    # ログインせずに見られる（Google の同意画面の設定に、この URL とロゴを入れる。screen_design.md §8）
    page.goto(f"{base_url}/login")
    page.get_by_role("link", name="プライバシーポリシー").click()
    expect(page.get_by_role("heading", level=1, name="プライバシーポリシー")).to_be_visible(timeout=20_000)
    page.get_by_role("contentinfo").get_by_role("link", name="利用規約").click()
    expect(page.get_by_role("heading", level=1, name="利用規約")).to_be_visible(timeout=20_000)
    assert page.request.get(f"{base_url}/logo.png").headers["content-type"] == "image/png"


def _login_and_add_site(page: Page, base_url: str) -> Locator:
    """ログイン（フェイク）→ サイトを追加（同じドメインの Search Console も一緒に）。設定の画面の、そのサイトの行を返す。"""
    page.goto(f"{base_url}/login")
    page.get_by_text("Google でログイン").click()
    page.wait_for_url(f"{base_url}/")
    # ログアウトはヘッダーに無く、設定の画面にある（2026-12-01 利用者の決定）
    expect(page.get_by_role("banner").get_by_role("button", name="ログアウト")).to_have_count(0)
    page.get_by_role("navigation").get_by_role("link", name="設定", exact=True).click()
    expect(page.get_by_text("でログイン中")).to_be_visible(timeout=20_000)
    page.get_by_role("button", name="サイトを追加").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("LogiShift", exact=True)).to_be_visible(timeout=20_000)
    expect(dialog.get_by_label("LogiShiftと一緒に紐づける Search Console のサイト")).to_have_value("sc-domain:logishift.example")
    dialog.locator("li").filter(has=page.get_by_text("LogiShift", exact=True)).get_by_role("button", name="追加").click()
    expect(dialog).to_be_hidden(timeout=20_000)
    return page.get_by_role("row").filter(has=page.get_by_label("LogiShiftの名前"))


def test_link_import_and_seo(page: Page, base_url: str) -> None:
    row = _login_and_add_site(page, base_url)

    # Bing: キーを入れて、サイトを選ぶ
    row.get_by_role("cell").nth(4).get_by_role("button", name="設定する").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("キーの名前").fill("テスト")
    dialog.get_by_label("API キー").fill("good-key-1111")
    dialog.get_by_role("button", name="キーを保存").click()
    expect(dialog.get_by_text("末尾 1111")).to_be_visible(timeout=20_000)
    dialog.get_by_label("https://www.logishift.example/").check()
    dialog.get_by_role("button", name="保存", exact=True).click()
    expect(dialog).to_be_hidden(timeout=20_000)
    expect(row.get_by_text("連携あり")).to_have_count(2)

    # SEO: 画面を開くと、紐づけたサイトを裏で取り込み（ダミーの Google・Bing・サイトマップ）、終わると数字が出る
    page.get_by_role("navigation").get_by_role("link", name="SEO").click()
    expect(page.get_by_text("取り込み中…")).to_be_visible(timeout=20_000)
    expect(page.get_by_text("取り込み中…")).to_have_count(0, timeout=40_000)
    _idle(page)
    expect(page.get_by_role("checkbox", name="LogiShift")).to_be_visible()
    index = page.locator("section").filter(has=page.get_by_role("heading", name="インデックス", exact=True))
    expect(index.get_by_role("row").nth(1)).to_contain_text("LogiShift")

    # Discover: Google の画面の下に、カード・推移・ページを出す（掲載順位の列は無い）。Bing には出さない
    expect(page.get_by_role("heading", name="Discover", exact=True)).to_be_visible()
    expect(page.get_by_role("heading", name="Discover の日ごとの推移")).to_be_visible()
    pages = page.locator("section").filter(has=page.get_by_role("heading", name="Discover のページ"))
    expect(pages.get_by_role("row").nth(1)).to_contain_text("LogiShift")
    expect(pages.get_by_role("columnheader", name="掲載順位")).to_have_count(0)
    page.get_by_role("button", name="Bing", exact=True).click()
    expect(page.get_by_role("heading", name="Discover", exact=True)).to_have_count(0, timeout=20_000)


def test_link_cloudflare_and_access(page: Page, base_url: str) -> None:
    row = _login_and_add_site(page, base_url)

    # Cloudflare: トークンを入れて、ドメインを選ぶ（ダミーの Cloudflare）
    row.get_by_role("cell").nth(5).get_by_role("button", name="設定する").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_label("トークンの名前").fill("テスト")
    dialog.get_by_label("API トークン").fill("good-token-0123456789-2222")
    dialog.get_by_role("button", name="トークンを保存").click()
    expect(dialog.get_by_text("末尾 2222")).to_be_visible(timeout=20_000)
    dialog.get_by_label("demo-a.example").check()
    dialog.get_by_role("button", name="保存", exact=True).click()
    expect(dialog).to_be_hidden(timeout=20_000)
    expect(row.get_by_role("cell").nth(5)).to_contain_text("連携あり")

    # アクセス: 画面を開くと裏で取り込み（「取り込み中…」）、終わると数字が出る。クローラーの行を押すと中身が出る
    page.get_by_role("navigation").get_by_role("link", name="アクセス").click()
    expect(page.get_by_text("取り込み中…")).to_be_visible(timeout=20_000)
    expect(page.get_by_text("取り込み中…")).to_have_count(0, timeout=40_000)
    _idle(page)
    expect(page.get_by_role("checkbox", name="LogiShift")).to_be_visible()
    crawlers = page.locator("section").filter(has=page.get_by_role("heading", name="クローラー"))
    crawlers.get_by_role("row").filter(has_text="GoogleBot").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="サイトごとの推移（1時間ごと）")).to_be_visible(timeout=20_000)
    expect(dialog.get_by_role("cell", name="Googlebot/2.1").first).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()

    # 設定の画面の「ログアウト」で、ログイン画面に戻る
    page.get_by_role("navigation").get_by_role("link", name="設定", exact=True).click()
    page.get_by_role("button", name="ログアウト").click()
    page.wait_for_url(f"{base_url}/login")


def test_link_buffer_and_sns(page: Page, base_url: str) -> None:
    row = _login_and_add_site(page, base_url)

    # Buffer: キーを入れて、組織を選ぶ（ダミーの Buffer。組織は名前と中の SNS で出る）
    row.get_by_role("cell").nth(6).get_by_role("button", name="設定する").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("Buffer を設定")).to_be_visible(timeout=20_000)
    dialog.get_by_label("キーの名前").fill("テスト")
    dialog.get_by_label("API キー").fill("good-buffer-key-0123456789")
    dialog.get_by_role("button", name="キーを保存").click()
    expect(dialog.get_by_text("末尾 6789")).to_be_visible(timeout=20_000)
    dialog.get_by_label("LogiShift（X・Threads）").check()
    dialog.get_by_role("button", name="保存", exact=True).click()
    expect(dialog).to_be_hidden(timeout=20_000)
    expect(row.get_by_role("cell").nth(6)).to_contain_text("連携あり")

    # SNS: 画面を開くと裏で取り込み、終わると数字が出る。投稿の行を押すと、同じ記事のもう片方の SNS の投稿が出る
    page.get_by_role("navigation").get_by_role("link", name="SNS").click()
    expect(page.get_by_text("取り込み中…")).to_have_count(0, timeout=40_000)
    _idle(page)
    expect(page.get_by_role("checkbox", name="LogiShift")).to_be_visible(timeout=20_000)
    posts = page.locator("section").filter(has=page.get_by_role("heading", name="投稿"))
    posts.get_by_role("row").nth(1).click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="記事への流入（日ごと）")).to_be_visible(timeout=20_000)
    expect(dialog.get_by_role("heading", name=re.compile("^同じ記事の"))).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
