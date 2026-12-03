"""API の問い合わせ（URL の ? の後ろ）で受ける型。長すぎるもの・大きすぎるものは入口で断る（422）。"""

from typing import Annotated

from fastapi import Query

from glance.periods import MAX_SHIFT

SHORT_TEXT_MAX_LENGTH = 200  # 名前・行の印など、短い文字列の長さの上限

ShortText = Annotated[str, Query(min_length=1, max_length=SHORT_TEXT_MAX_LENGTH)]
# 固定バーの ‹ › で動かした数（いまの期間から何回前か。0 はいまの期間で、先へは動かせない。SEO・GA4・アクセスで共通）
Shift = Annotated[int, Query(ge=-MAX_SHIFT, le=0)]
