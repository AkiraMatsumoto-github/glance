"""DB の番号（PostgreSQL の integer。サイト・キー・トークン・UA の番号）の範囲。

範囲の外の番号を DB に渡すとエラー（500）になるので、API の入口で断る（422）か、「無い」と同じに扱う（2026-11-29 レビューの対応）。
"""

import re
from typing import Annotated

from fastapi import Path, Query
from pydantic import Field

MAX_ID = 2_147_483_647

IdPath = Annotated[int, Path(ge=1, le=MAX_ID)]  # URL の中の番号
IdField = Annotated[int, Field(ge=1, le=MAX_ID)]  # 本文の中の番号
IdQuery = Annotated[int | None, Query(ge=1, le=MAX_ID)]  # 問い合わせの番号（省けば None）

_DIGITS = re.compile(r"[0-9]{1,10}")


def parse_id(text: str) -> int | None:
    """文字列（行の印など）を番号にする。番号でない・範囲の外なら None。"""
    if not _DIGITS.fullmatch(text):
        return None
    value = int(text)
    return value if 1 <= value <= MAX_ID else None
