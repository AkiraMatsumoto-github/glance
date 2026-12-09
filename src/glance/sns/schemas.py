"""SNS の画面の API（GET /api/sns…・GET /api/demo/sns…）の応答の形（sns_design.md §3、technical_design.md §6.8）。

本物（Buffer から取り込んだ投稿。glance/sns/service.py）とデモ（glance/sns/demo.py）で同じ形にし、組み立ては
glance/sns/build.py で共通にする。
"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel

from glance.report import Span

Network = Literal["x", "threads"]  # 投稿した SNS
NetworkFilter = Literal["all", "x", "threads"]  # フィルターの SNS（すべて・X・Threads）


class SnsTotals(BaseModel):
    """投稿の数字の合計。どれも、その期間に送った投稿の、今の値（投稿ごとに最新の値だけを持つ。sns_design.md §1）。"""

    posts: int
    views: int  # 表示（X のインプレッションと、Threads の閲覧数）
    reactions: int  # いいね
    comments: int  # 返信
    # リポストは合計しない（カード・推移に出さない。2026-12-09 利用者の決定。投稿ごとの数は SnsPost にある）
    inflow: int | None  # 記事への流入（GA4 のセッション）。数えられる投稿（UTM あり・GA4 連携あり）が1つも無ければ None


class SnsDay(SnsTotals):
    date: dt.date  # 送った日（日本時間）


class SnsPost(BaseModel):
    id: str
    network: Network
    sent_at: dt.datetime
    text: str
    path: str | None  # 記事のパス（本文の URL から）。サイトの URL が無ければ None
    url: str | None  # X・Threads の投稿の URL（デモは None。実在しない投稿を指さないため）
    views: int
    reactions: int
    comments: int
    reposts: int
    clicks: int | None  # X だけ（Threads は None）
    quotes: int | None  # Threads だけ（X は None）
    inflow: int | None  # 記事への流入。UTM が無い・GA4 を連携していないときは None


class SnsSite(BaseModel):
    site_id: int
    name: str
    totals: SnsTotals
    compare_totals: SnsTotals | None
    daily: list[SnsDay]  # 期間の全部の日（比べる期間と、何日目かでそろえる）
    compare_daily: list[SnsDay] | None
    posts: list[SnsPost]  # 期間に送った投稿の、表示の多い順に100件


class Sns(BaseModel):
    network: NetworkFilter
    period: Span
    compare: Span | None
    data_until: dt.date | None  # 数字がある最終日。まだ何も取り込んでいなければ None（デモはいつもある）
    sites: list[SnsSite]  # Buffer を連携していて、選んだ SNS のチャンネルがあるサイト


class InflowDay(BaseModel):
    date: dt.date
    sessions: int


class SnsPostItem(BaseModel):
    """投稿の行を押したときの中身（sns_design.md §3 のダイアログ）。"""

    site_id: int
    site_name: str
    post: SnsPost
    inflow_daily: list[InflowDay] | None  # 投稿の日から、記事への流入を数える日数分（データのある最終日まで）。数えられなければ None
    sibling: SnsPost | None  # 同じ記事を、もう片方の SNS に送った投稿
