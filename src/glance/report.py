"""数字の画面（SEO・アクセス・GA4）の応答で共通の形と件数。"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel

from glance.periods import Range

Bucket = Literal["hour", "day"]  # 推移の1つの区切り（アクセス・GA4）
TOP = 100  # 表は、多い順に100件まで（SEO のクエリ・ページは、サイトごとに）


class Span(BaseModel):
    """日付で数える画面（SEO・GA4）の期間。"""

    start: dt.date
    end: dt.date

    @classmethod
    def of(cls, r: Range) -> "Span":
        return cls(start=r.start, end=r.end)
