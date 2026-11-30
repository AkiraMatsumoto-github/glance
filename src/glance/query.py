"""API の問い合わせ（URL の ? の後ろ）で受ける文字列の型。長すぎるものは入口で断る（422）。"""

from typing import Annotated

from fastapi import Query

SHORT_TEXT_MAX_LENGTH = 200  # 名前・行の印など、短い文字列の長さの上限

ShortText = Annotated[str, Query(min_length=1, max_length=SHORT_TEXT_MAX_LENGTH)]
