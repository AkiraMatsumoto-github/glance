"""アクセスの画面（Cloudflare のリクエスト）の API の応答の形（technical_design.md §6.6、screen_design.md §9）。

本物（GET /api/access…。取り込んで貯めた数から作る。glance/access/service.py）とデモ（GET /api/demo/access…。
glance/access/demo.py）は同じ形。数のもとは Cloudflare の GraphQL Analytics API の httpRequestsAdaptiveGroups
（Free プランで取れる項目は data_sources.md §8）。
回数は Cloudflare の抜き取りからの推計なので、正確な件数ではなく、多い・少ないを比べるのに使う。
"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel

AccessPeriod = Literal["last_24_hours", "last_7_days", "last_30_days"]
AccessCompare = Literal["previous_period", "none"]
Bucket = Literal["hour", "day"]  # グラフの1つの区切り。直近24時間は1時間、7日・30日は1日
SecurityAction = Literal["block", "challenge"]  # Cloudflare がしたこと（ブロック・チャレンジを出した）
ItemKind = Literal["agent", "page"]  # 押した行の種類（UA・ページ。IP は取らない。2026-11-29 利用者の決定）

TOP = 100  # 表は、多い順に100件まで
ITEM_TOP = 10  # 行の中身の「来たページ」「来た UA」は、多い順に10件まで


class AccessTotals(BaseModel):
    requests: int = 0
    verified_bots: int = 0  # Cloudflare が本物と確かめたボット（verifiedBotCategory があるもの）のリクエスト
    status_4xx: int = 0
    status_5xx: int = 0
    blocked: int = 0  # Cloudflare がブロックした
    challenged: int = 0  # Cloudflare がチャレンジを出した。通ったかどうかは Free プランの API では取れない


class AccessPoint(AccessTotals):
    time: dt.datetime  # 区切りの始まり（日本時間）


class AccessSite(BaseModel):
    site_id: int
    name: str
    totals: AccessTotals
    compare_totals: AccessTotals | None  # 比べないときは None
    series: list[AccessPoint]  # 期間の全部の区切り（比べる期間と、何番目かでそろえる）
    compare_series: list[AccessPoint] | None


class AccessSpan(BaseModel):
    start: dt.datetime
    end: dt.datetime  # この時刻の直前まで（日本時間）


class Access(BaseModel):
    """全サイトの様子（GET /api/access）。"""

    period: AccessSpan
    compare: AccessSpan | None
    bucket: Bucket
    fetched_at: dt.datetime | None  # 本物は、いちばん新しく取り込んだ時刻。まだ取り込んでいなければ None
    sites: list[AccessSite]


class AgentRow(BaseModel):
    """名乗っている名前（UA）ごと。同じ名前でも、Cloudflare の確認の有無で別の行にする（偽物と見分けるため）。"""

    key: str  # 行の印（本物は UA の番号）。中身を聞くとき（…/item?kind=agent&value=）に渡す
    name: str  # 短い名前（Googlebot/2.1、Chrome 145 / Windows など）。UA が空なら「（UA なし）」
    user_agent: str  # UA の全体（空なら ""）
    verified: str | None  # Cloudflare が確かめたボットの種類（Search Engine Crawler など）。確かめていなければ None
    requests: int
    compare_requests: int | None  # 比べないときは None。比べる期間に来ていなければ 0
    status_403: int
    status_404: int
    blocked: int
    challenged: int


class PageRow(BaseModel):
    path: str
    requests: int
    status_403: int
    status_404: int


class AccessSiteDetail(BaseModel):
    """1つのサイトの中身（GET /api/access/sites/{id}）。"""

    agents: list[AgentRow]  # 多い順
    pages: list[PageRow]  # 多い順


class ItemAgent(BaseModel):
    key: str  # UA の行の印（AgentRow.key と同じ）。押すと、その UA の中身を聞く
    name: str
    user_agent: str
    verified: str | None
    requests: int


class ItemPage(BaseModel):
    path: str
    status: int
    requests: int


class ItemPoint(BaseModel):
    time: dt.datetime
    requests: int


class StatusCount(BaseModel):
    """返したステータスの内訳。"""

    status: int
    action: SecurityAction | None
    count: int


class ItemTotals(BaseModel):
    """行の中身の数（中身のダイアログが出すものだけ）。"""

    requests: int = 0
    status_4xx: int = 0
    blocked: int = 0
    challenged: int = 0


class AccessItem(BaseModel):
    """表の行を押したときの中身（GET /api/access/sites/{id}/item）。UA・ページ。"""

    title: str  # UA なら短い名前、ページならパス
    verified: str | None  # UA のとき、Cloudflare が確かめたボットの種類
    totals: ItemTotals
    compare_requests: int | None
    first_seen: dt.datetime  # 最初にリクエストのあった区切り（1時間・1日）の始まり
    last_seen: dt.datetime  # 最後にリクエストのあった区切りの始まり
    series: list[ItemPoint]  # 期間の全部の区切り
    statuses: list[StatusCount]  # 返したステータスの内訳（多い順）
    agents: list[ItemAgent]  # ページのとき、来た UA（多い順）
    pages: list[ItemPage]  # UA のとき、来たページ（多い順）


# --- クローラー（UA を Cloudflare Radar のボットの一覧で運営会社にまとめたもの。glance/access/bots.py）


class CrawlerCounts(BaseModel):
    requests: int = 0
    unverified_requests: int = 0  # ボット判定の無い分（会社のボットの UA を名乗るのに判定が無い。偽物の疑い）
    blocked: int = 0
    challenged: int = 0


class CrawlerSite(CrawlerCounts):
    site_id: int


class CrawlerRow(BaseModel):
    """クローラーの表の1行（GET /api/access/crawlers）。"""

    key: str  # 行の印。運営会社の名前、一覧に無いボットは "other"。中身を聞くとき（…/crawlers/item?key=）に渡す
    title: str  # 運営会社の名前、または「一覧に無いボット」（ボット判定はあるが Radar の一覧に合わないもの）
    bots: list[str]  # ボットの名前（多い順）。一覧に無いボットは UA の短い名前
    totals: CrawlerCounts  # 全サイトの合計
    compare_totals: CrawlerCounts | None  # 比べる期間の全サイトの合計（指標ごとの「前と比べて」に使う）。比べないときは None
    sites: list[CrawlerSite]  # 全サイト（サイトの並び順。来ていなければ 0）


class SiteRef(BaseModel):
    site_id: int
    name: str


class AccessCrawlers(BaseModel):
    sites: list[SiteRef]  # 列の並び
    crawlers: list[CrawlerRow]  # 多い順。一覧に無いボットは最後


class CrawlerSiteSeries(BaseModel):
    site_id: int
    name: str
    requests: int
    series: list[ItemPoint]  # 期間の全部の区切り
    compare_series: list[ItemPoint] | None


class CrawlerAgent(BaseModel):
    name: str
    user_agent: str
    verified: str | None
    requests: int  # 全サイトの合計


class CrawlerItem(BaseModel):
    """クローラーの行を押したときの中身（GET /api/access/crawlers/item）。"""

    title: str  # 運営会社の名前、または「一覧に無いボット」
    bots: list[str]
    totals: CrawlerCounts
    compare_requests: int | None
    bucket: Bucket
    sites: list[CrawlerSiteSeries]  # サイト×このクローラーの、時間ごとの推移（全サイト）
    statuses: list[StatusCount]  # 返したステータスの内訳（多い順）
    agents: list[CrawlerAgent]  # このクローラーの UA（多い順）
