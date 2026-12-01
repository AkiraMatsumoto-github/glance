"""GA4 の画面の API の応答の形（screen_design.md §10、technical_design.md §6.7）。

本物（GET /api/ga4…。取り込んだ表から作る。glance/ga4/service.py）とデモ（GET /api/demo/ga4…。glance/ga4/demo.py）で同じ形。
数字は、言語のフィルターと「ランディングページなしを除く」を当てたあとのもの。
"""

import datetime as dt
from typing import Literal

from pydantic import BaseModel

from glance.report import Bucket, Span
from glance.sync.values import NOT_SET

RowKind = Literal["landing", "page", "country", "event"]  # 表の種類（ランディングページ・閲覧ページ・国・イベント）
FlowKind = Literal["channel", "source_medium"]  # 流入の表の種類（チャネル・参照元/メディア）

# 1時間ごとに出せるのは、比べる期間も含めて直近14日（1時間ごとの表は、直近14日だけ持つ。直近7日を前の期間と比べられる長さ。
# 2026-11-30 利用者の決定。初めは31日。database_design.md §3）
HOURLY_DAYS = 14
OTHER = "(その他)"  # 上位に入らなかった分をまとめた行（ランディングページ・閲覧ページは、取り込みで上位300に入らなかった分）
NO_LANDING_PAGE = NOT_SET  # ランディングページなし（ページを見ていないセッション。GA4 の値のまま）


class Ga4Counts(BaseModel):
    """推移・流入の表の数（PV・セッション・滞在時間）。PV/セッション・滞在時間（セッションあたり）は画面で割って出す。"""

    page_views: int = 0
    sessions: int = 0
    engagement_seconds: int = 0  # エンゲージメント時間（秒）の合計


class Ga4Point(Ga4Counts):
    time: dt.datetime  # 区切りの始まり（日本時間）


class Ga4Totals(Ga4Counts):
    """カードの数（期間の合計）。"""

    users: int = 0  # 延べ（日ごとの人数の足し算）。1時間ごとの表は人数を持たないので、推移には無い


class Ga4Site(BaseModel):
    site_id: int
    name: str
    totals: Ga4Totals
    compare_totals: Ga4Totals | None  # 比べないときは None
    series: list[Ga4Point]  # 期間の全部の区切り（比べる期間と、何番目かでそろえる）
    compare_series: list[Ga4Point] | None


class SiteCounts(Ga4Counts):
    site_id: int
    compare: Ga4Counts | None  # 比べる期間の、このサイトの数（「前と比べて」に使う）。比べないときは None


class FlowRow(BaseModel):
    """流入の表（チャネル・参照元/メディア × サイト）の1行。合計と「前と比べて」は、画面が選んだサイトの数を足して出す。"""

    key: str  # チャネル（Organic Search など）・参照元/メディア（google / organic など）。GA4 の値のまま（英語）
    sites: list[SiteCounts]  # 全サイト（サイトの並び順。来ていなければ 0）


class FlowPoint(BaseModel):
    time: dt.datetime  # 区切りの始まり（日本時間）
    sessions: int


class FlowSite(BaseModel):
    site_id: int
    name: str
    series: list[FlowPoint]  # 期間の全部の区切り
    compare_series: list[FlowPoint] | None  # 比べないときは None


class Share(BaseModel):
    key: str  # デバイス（desktop など）・新規/リピーター（new・returning）。GA4 の値のまま
    sessions: int


class SiteShares(BaseModel):
    """サイトごとの割合の帯の元（セッションの多い順）。"""

    site_id: int
    device: list[Share]
    new_vs_returning: list[Share]


class Ga4(BaseModel):
    """全サイトの様子（GET /api/demo/ga4）。"""

    period: Span
    compare: Span | None
    bucket: Bucket
    data_until: dt.date | None  # 数字がある最終日（今日は途中なので昨日まで）。本物で、まだ何も取り込んでいなければ None
    hourly_from: dt.date  # 1時間ごとの数字がある最初の日（1時間ごとは、期間も比べる期間もこの日から後のときだけ）
    languages: list[str]  # 言語のフィルターで1つ選べる言語（期間のセッションの多い順）
    sites: list[Ga4Site]
    channels: list[FlowRow]  # 全サイトのセッションの多い順
    source_medium: list[FlowRow]  # 全サイトのセッションの多い順。サイトごとの上位 TOP 件を合わせたもの
    shares: list[SiteShares]  # サイトの並び順


class Ga4Row(BaseModel):
    """表の1行。値は、ランディングページ・国はセッション、閲覧ページは PV、イベントは回数。"""

    site_id: int | None  # どのサイトの行か。OTHER の行は None（どのサイトの分も足す）
    key: str  # パス・国のコード（JP など）・イベント名・OTHER
    title: str | None  # ページのタイトル（閲覧ページ・ランディングページだけ。無ければ None）
    value: int
    compare_value: int | None  # 比べないときは None。比べる期間に無ければ 0
    page_views: int | None  # ランディングページ・国だけ（PV。行の値はセッション）
    engagement_seconds: int | None  # ランディングページ・国だけ（エンゲージメント時間（秒）の合計）


class Ga4Rows(BaseModel):
    """ページ・国・イベントの表（GET /api/demo/ga4/rows）。多い順に TOP 件と、OTHER の1行。"""

    kind: RowKind
    rows: list[Ga4Row]


class FlowItem(BaseModel):
    """チャネル・参照元/メディアの行を押したときの中身（GET /api/demo/ga4/flows/item）。画面で選んだサイトだけで作る。"""

    bucket: Bucket
    totals: Ga4Counts  # 選んだサイトの合計
    compare_totals: Ga4Counts | None
    sites: list[FlowSite]  # 選んだサイト（サイトの並び順）。サイトごとのセッションの推移
    landing: list[Ga4Row]  # そのチャネル・参照元/メディアから入ったランディングページ（選んだサイト。表と同じく TOP 件と OTHER）
