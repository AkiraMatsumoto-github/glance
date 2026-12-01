"""DB の番号（PostgreSQL の integer。サイト・キー・トークン・UA の番号）の範囲。

範囲の外の番号を DB に渡すとエラー（500）になるので、API の入口で断る（422）か、「無い」と同じに扱う（2026-11-29 レビューの対応）。
画面で選んだサイト（sites=1&sites=2）の受け方と、選んだサイトへの絞り方もここに置く（アクセス・GA4 の中身のダイアログ）。
"""

import re
from typing import Annotated, Protocol

from fastapi import Path, Query
from pydantic import Field

MAX_ID = 2_147_483_647

IdPath = Annotated[int, Path(ge=1, le=MAX_ID)]  # URL の中の番号
IdField = Annotated[int, Field(ge=1, le=MAX_ID)]  # 本文の中の番号
IdQuery = Annotated[int | None, Query(ge=1, le=MAX_ID)]  # 問い合わせの番号（省けば None）
# 画面で選んだサイトの番号（sites=1&sites=2。1つ以上。表と中身のダイアログの数を、同じサイトでそろえるため。2026-11-30）
SitesQuery = Annotated[list[IdField], Query(min_length=1)]

_DIGITS = re.compile(r"[0-9]{1,10}")


def parse_id(text: str) -> int | None:
    """文字列（行の印など）を番号にする。番号でない・範囲の外なら None。"""
    if not _DIGITS.fullmatch(text):
        return None
    value = int(text)
    return value if 1 <= value <= MAX_ID else None


class HasSiteId(Protocol):
    @property
    def site_id(self) -> int: ...


def selected_sites[S: HasSiteId](sites: list[S], wanted: list[int]) -> list[S] | None:
    """画面で選んだサイト（wanted）を、sites の並びのまま返す。sites に無い番号があれば None（無いのと同じに扱う）。"""
    ids = set(wanted)
    picked = [s for s in sites if s.site_id in ids]
    return picked if len(picked) == len(ids) else None
