"""SEO の画面の検索エンジンと、データのある最終日の既定（screen_design.md §7）。期間の決め方は glance/periods.py（GA4 と共通）。"""

from datetime import date, timedelta
from typing import Literal

Engine = Literal["google", "bing"]
# 数字の面。Discover は Google の一部なので、画面の切り替え（Engine）には足さず、Google の画面の中に出す（screen_design.md §7）
Surface = Literal["google", "discover", "bing"]


def default_data_until(engine: Engine, today: date) -> date:
    """データがある最終日の既定。GSC は確定まで2〜3日、Bing は前日まで。

    デモはいつもこれを使う。本物は取り込んだ数字の最終日を使い、まだ何も無いときだけこれを使う。
    """
    return today - timedelta(days=3 if engine == "google" else 1)
