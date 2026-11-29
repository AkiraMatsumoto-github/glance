"""画面の主な流れを、ブラウザで確かめる（GLANCE_E2E=1 のときだけ。tests/e2e/conftest.py）。"""

from playwright.sync_api import Page, expect


def _idle(page: Page) -> None:
    """取得中の印が消えるまで待つ。"""
    expect(page.get_by_text("取得中…")).to_have_count(0, timeout=20_000)


def test_demo_screens(page: Page, base_url: str) -> None:
    # ログインせずに見られる。数字はダミー
    page.goto(f"{base_url}/login")
    page.get_by_role("link", name="ログインせずにデモを見る").click()
    expect(page.get_by_text("デモサイト A").first).to_be_visible(timeout=20_000)
    _idle(page)

    page.get_by_role("navigation").get_by_role("link", name="SEO").click()
    expect(page.get_by_role("heading", name="日ごとの推移")).to_be_visible(timeout=20_000)
    _idle(page)
    headings = page.get_by_role("heading", level=2).all_inner_texts()
    assert headings[:2] == ["日ごとの推移", "インデックス"]
    page.get_by_role("button", name="Bing").click()
    _idle(page)
    expect(page.get_by_role("group", name="指標").last).to_contain_text("クロールエラー")

    # アクセス（Cloudflare）: 全サイトの様子と、1つのサイトの内訳。IP を押すと、時刻順の返し方のまとめが出る
    page.get_by_role("navigation").get_by_role("link", name="アクセス").click()
    expect(page.get_by_role("heading", name="リクエストの推移")).to_be_visible(timeout=20_000)
    _idle(page)
    headings = page.get_by_role("heading", level=2).all_inner_texts()
    assert headings == ["リクエストの推移", "クローラー", "サイト別", "UA", "IP アドレス", "ページ"]
    # クローラー（運営会社×全サイト）の行を押すと、サイトごとの推移などの中身が出る
    crawlers = page.locator("section").filter(has=page.get_by_role("heading", name="クローラー"))
    crawlers.get_by_role("row").filter(has_text="GoogleBot").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="サイトごとの推移（1時間ごと）")).to_be_visible(timeout=20_000)
    expect(dialog.get_by_role("cell", name="Googlebot-Image/1.0")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    page.get_by_role("button", name="192.0.2.45").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("cell", name="チャレンジ", exact=True)).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    # ページを押すと、返したステータスの内訳と、来た IP が出る
    page.get_by_role("button", name="/wp-login.php").click()
    expect(dialog.get_by_role("heading", name="IP", exact=True)).to_be_visible(timeout=20_000)
    # ページの中身の UA の表から、その UA の中身に移る
    dialog.get_by_role("row").filter(has_text="python-requests/2.32.3").click()
    expect(dialog.get_by_role("heading", name="python-requests/2.32.3")).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    # 行のどこを押しても開く（名前ではなく、回数のセルを押す）
    page.get_by_role("row").filter(has_text="2001:db8:5::3a").get_by_role("cell").nth(3).click()
    expect(dialog.get_by_role("cell", name="チャレンジ", exact=True)).to_be_visible(timeout=20_000)
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    page.get_by_label("表示するサイト").select_option(label="デモサイト B")
    _idle(page)
    expect(page.get_by_role("button", name="curl/8.5.0")).to_be_visible(timeout=20_000)

    # サイト設定は見るだけ
    page.get_by_role("navigation").get_by_role("link", name="サイト設定").click()
    expect(page.get_by_label("デモサイト Aの名前")).to_be_visible(timeout=20_000)
    assert page.get_by_role("button", name="削除").first.is_disabled()


def test_policy_pages(page: Page, base_url: str) -> None:
    # ログインせずに見られる（Google の同意画面の設定に、この URL とロゴを入れる。screen_design.md §8）
    page.goto(f"{base_url}/login")
    page.get_by_role("link", name="プライバシーポリシー").click()
    expect(page.get_by_role("heading", level=1, name="プライバシーポリシー")).to_be_visible(timeout=20_000)
    page.get_by_role("contentinfo").get_by_role("link", name="利用規約").click()
    expect(page.get_by_role("heading", level=1, name="利用規約")).to_be_visible(timeout=20_000)
    assert page.request.get(f"{base_url}/logo.png").headers["content-type"] == "image/png"


def test_link_import_and_seo(page: Page, base_url: str) -> None:
    # ログイン（フェイク）→ サイトを追加（同じドメインの Search Console も一緒に）
    page.goto(f"{base_url}/login")
    page.get_by_text("Google でログイン").click()
    page.wait_for_url(f"{base_url}/")
    page.get_by_role("navigation").get_by_role("link", name="サイト設定").click()
    page.get_by_role("button", name="サイトを追加").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_text("LogiShift", exact=True)).to_be_visible(timeout=20_000)
    expect(dialog.get_by_label("LogiShiftと一緒に紐づける Search Console のサイト")).to_have_value("sc-domain:logishift.example")
    dialog.locator("li").filter(has=page.get_by_text("LogiShift", exact=True)).get_by_role("button", name="追加").click()
    expect(dialog).to_be_hidden(timeout=20_000)

    # Bing: キーを入れて、サイトを選ぶ
    row = page.get_by_role("row").filter(has=page.get_by_label("LogiShiftの名前"))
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
    expect(page.get_by_text("までのデータ").first).to_be_visible(timeout=40_000)
    expect(page.get_by_text("取り込み中…")).to_have_count(0)
    _idle(page)
    expect(page.get_by_role("checkbox", name="LogiShift")).to_be_visible()
    index = page.locator("section").filter(has=page.get_by_role("heading", name="インデックス", exact=True))
    expect(index.get_by_role("row").nth(1)).to_contain_text("LogiShift")
