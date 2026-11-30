"""デモの数字の元（いくつかの画面のデモで共通）。

- ページ（SEO・GA4）: 話題ごとに、用語・事例・動向・ツールの4つのページ
- 時刻ごとの多さ（アクセス・GA4）
"""

TOPICS = [
    ("2024年問題", "2024-problem"), ("WMS", "wms"), ("自動倉庫", "automated-warehouse"), ("AMR", "amr"),
    ("共同配送", "joint-delivery"), ("ラストワンマイル", "last-one-mile"), ("物流 DX", "logistics-dx"),
    ("3PL", "3pl"), ("クロスドッキング", "cross-docking"), ("モーダルシフト", "modal-shift"), ("SCM", "scm"),
    ("在庫回転率", "inventory-turnover"), ("ピッキング", "picking"), ("ドローン配送", "drone-delivery"),
    ("積載率", "load-factor"), ("EC 物流", "ec-logistics"), ("返品物流", "reverse-logistics"),
    ("フォークリフト", "forklift"), ("物流費", "logistics-cost"), ("RFID", "rfid"), ("需要予測", "demand-forecast"),
    ("TMS", "tms"), ("パレット", "pallet"), ("冷凍倉庫", "cold-storage"),
]
PAGE_FORMS = [
    ("{t}とは？意味・仕組み・導入のポイントをわかりやすく解説", "/glossary/{s}"),
    ("{t}の事例10選", "/case/{s}"),
    ("{t}の最新動向まとめ", "/news/{s}-trend"),
    ("{t}のツール比較", "/tools/{s}"),
]


def demo_pages(site_name: str) -> list[tuple[str, str]]:
    """サイトのページの（タイトル, パス）。タイトルの末尾にサイト名を付ける（本物の GA4 のタイトルと同じ形）。"""
    return [(f"{title.format(t=t)} | {site_name}", path.format(s=s)) for t, s in TOPICS for title, path in PAGE_FORMS]


# 時刻（日本時間の時）ごとの多さ。昼に多く、明け方に少ない
DIURNAL = [0.35, 0.3, 0.27, 0.25, 0.25, 0.3, 0.42, 0.6, 0.78, 0.9, 0.96, 1.0,
           0.97, 1.0, 0.98, 0.95, 0.9, 0.86, 0.82, 0.8, 0.76, 0.68, 0.56, 0.44]
