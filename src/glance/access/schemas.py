"""アクセスの画面（Cloudflare のリクエスト）の API の応答の形（technical_design.md §6.6、screen_design.md §9）。

いまはデモ（GET /api/demo/access…。glance/access/demo.py）だけ。本物（Cloudflare の GraphQL Analytics API の
httpRequestsAdaptiveGroups。Free プランで取れる項目は data_sources.md §8）を作るときも、同じ形にする。
回数は Cloudflare の抜き取りからの推計なので、正確な件数ではなく、多い・少ないを比べるのに使う。
"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel

AccessPeriod = Literal["last_24_hours", "last_7_days", "last_30_days"]
AccessCompare = Literal["previous_period", "none"]
Bucket = Literal["hour", "day"]  # グラフの1つの区切り。直近24時間・7日は1時間、30日は1日
SecurityAction = Literal["block", "challenge"]  # Cloudflare がしたこと（ブロック・チャレンジを出した）
ItemKind = Literal["ip", "agent", "page"]  # 押した行の種類

TOP = 100  # 表は、多い順に100件まで


class AccessTotals(BaseModel):
    requests: int
    verified_bots: int  # Cloudflare が本物と確かめたボット（verifiedBotCategory があるもの）のリクエスト
    status_4xx: int
    status_5xx: int
    blocked: int  # Cloudflare がブロックした
    challenged: int  # Cloudflare がチャレンジを出した。通ったかどうかは Free プランの API では取れない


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
    """全サイトの様子（GET /api/demo/access）。"""

    period: AccessSpan
    compare: AccessSpan | None
    bucket: Bucket
    fetched_at: dt.datetime  # 本物は、その場で Cloudflare に聞いた時刻
    sites: list[AccessSite]


class AgentRow(BaseModel):
    """名乗っている名前（UA）ごと。同じ名前でも、Cloudflare の確認の有無で別の行にする（偽物と見分けるため）。"""

    key: str  # 行の印。中身を聞くとき（…/item?kind=agent&value=）に渡す
    name: str  # 短い名前（Googlebot/2.1、Chrome 145 / Windows など）。UA が空なら「（UA なし）」
    user_agent: str  # UA の全体（空なら ""）
    verified: str | None  # Cloudflare が確かめたボットの種類（Search Engine Crawler など）。確かめていなければ None
    bot: str | None  # Cloudflare Radar のボットの一覧で、UA が合ったボット（GoogleBot など。glance/access/bots.py）
    operator: str | None  # そのボットの運営会社（Google など）
    requests: int
    compare_requests: int | None  # 比べないときは None。比べる期間に来ていなければ 0
    status_403: int
    status_404: int
    blocked: int
    challenged: int


class IpRow(BaseModel):
    ip: str
    country: str  # 国のコード（US など）
    requests: int
    compare_requests: int | None
    agent: str  # いちばん多く名乗った名前
    agent_verified: str | None
    status_404: int
    blocked: int
    challenged: int
    last_seen: dt.datetime


class PageRow(BaseModel):
    path: str
    requests: int
    status_403: int
    status_404: int
    ips: int  # 来た IP の数


class AccessSiteDetail(BaseModel):
    """1つのサイトの中身（GET /api/demo/access/sites/{id}）。"""

    site_id: int
    name: str
    agents: list[AgentRow]  # 多い順
    ips: list[IpRow]  # 多い順
    pages: list[PageRow]  # 多い順


class StatusRun(BaseModel):
    """同じ返し方が続いたまとまり（時刻順）。チャレンジの後にふつうに見られたかを、人が見て判断するため。"""

    start: dt.datetime
    end: dt.datetime
    status: int
    action: SecurityAction | None
    count: int


class ItemAgent(BaseModel):
    key: str  # UA の行の印（AgentRow.key と同じ）。押すと、その UA の中身を聞く
    name: str
    user_agent: str
    verified: str | None
    requests: int


class ItemIp(BaseModel):
    ip: str
    country: str
    requests: int


class ItemPage(BaseModel):
    path: str
    status: int
    requests: int


class ItemPoint(BaseModel):
    time: dt.datetime
    requests: int


class StatusCount(BaseModel):
    """返したステータスの内訳（ページのとき）。"""

    status: int
    action: SecurityAction | None
    count: int


class AccessItem(BaseModel):
    """表の行を押したときの中身（GET /api/demo/access/sites/{id}/item）。IP・名前（UA）・ページ。"""

    kind: ItemKind
    value: str  # IP、名前の行の印（AgentRow.key）、ページのパス
    title: str  # IP なら「203.0.113.24（US）」、名前なら短い名前、ページならパス
    verified: str | None  # 名前のとき、Cloudflare が確かめたボットの種類
    totals: AccessTotals
    compare_requests: int | None
    first_seen: dt.datetime
    last_seen: dt.datetime
    series: list[ItemPoint]  # 期間の全部の区切り
    runs: list[StatusRun]  # IP のときだけ（名前・ページは IP が多いので空）
    statuses: list[StatusCount]  # ページのときだけ（多い順）
    agents: list[ItemAgent]  # IP のとき名乗った名前、ページのとき来た名前（多い順）
    ips: list[ItemIp]  # 名前・ページのとき、来た IP（多い順）
    pages: list[ItemPage]  # IP・名前のとき（多い順）


# --- クローラー（UA を Cloudflare Radar のボットの一覧で運営会社にまとめたもの。glance/access/bots.py）


class CrawlerCounts(BaseModel):
    requests: int
    unverified_requests: int  # ボット判定の無い分（会社のボットの UA を名乗るのに判定が無い。偽物の疑い）
    blocked: int
    challenged: int


class CrawlerSite(CrawlerCounts):
    site_id: int


class CrawlerRow(BaseModel):
    """クローラーの表の1行（GET /api/demo/access/crawlers）。"""

    key: str  # 行の印。運営会社の名前、一覧に無いボットは "other"。中身を聞くとき（…/crawlers/item?key=）に渡す
    operator: str | None  # None は、ボット判定はあるが Radar の一覧に合わないもの（一覧に無いボット）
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
    """クローラーの行を押したときの中身（GET /api/demo/access/crawlers/item）。"""

    key: str
    operator: str | None
    title: str  # 運営会社の名前、または「一覧に無いボット」
    bots: list[str]
    totals: CrawlerCounts
    compare_requests: int | None
    bucket: Bucket
    sites: list[CrawlerSiteSeries]  # サイト×このクローラーの、時間ごとの推移（全サイト）
    statuses: list[StatusCount]  # 返したステータスの内訳（多い順）
    agents: list[CrawlerAgent]  # このクローラーの UA（多い順）
