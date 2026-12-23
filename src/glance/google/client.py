"""Google（GA4 と Search Console）の呼び出しの入口。

本物は glance.google.real（Data API・Admin API・Search Console API）、手元とテスト用のダミーは glance.google.fake。
"""

from dataclasses import dataclass
from datetime import date
from typing import Literal, Protocol


class ReauthRequired(Exception):
    """更新トークンが失効した。ログインし直しが要る。"""


class GooglePermissionDenied(Exception):
    """プロパティを見る権限がない。"""


class GoogleQuotaExceeded(Exception):
    """GA4 の API の上限に当たった。"""


class GscApiDisabled(Exception):
    """Search Console API が、ログインに使う GCP のプロジェクトで有効になっていない。"""


class GoogleUnavailable(Exception):
    """Google に届かない（通信の失敗・時間切れ）、または Google 側のエラー（5xx）。"""


@dataclass(frozen=True)
class PropertySummary:
    property_id: str
    name: str


@dataclass(frozen=True)
class AccountSummary:
    account_id: str
    name: str
    properties: list[PropertySummary]


@dataclass(frozen=True)
class PropertyInfo:
    property_id: str
    name: str
    time_zone: str


@dataclass(frozen=True)
class Totals:
    page_views: int
    active_users: int
    key_events: int


@dataclass(frozen=True)
class MinuteRow:
    minutes_ago: int
    page_views: int
    active_users: int


@dataclass(frozen=True)
class PageRow:
    title: str
    page_views: int
    active_users: int


# 内訳に使う軸（data_sources.md §5 の4回目・5回目）
BreakdownDimension = Literal["deviceCategory", "countryId"]


@dataclass(frozen=True)
class BreakdownRow:
    """デバイス・国はユーザーの属性なので、UU だけを持つ。"""

    key: str  # deviceCategory の値（mobile など）、または countryId（ISO 3166-1 の2文字。JP など）
    active_users: int


# Search Console の検索タイプ（data_sources.md §3）
SearchType = Literal["web", "discover"]


@dataclass(frozen=True)
class GscRow:
    """Search Console の検索パフォーマンスの1行。keys は、頼んだ軸（dimensions）の順の値。"""

    keys: list[str]
    clicks: int
    impressions: int
    position: float | None  # ディスカバーでは返らない（None）


@dataclass(frozen=True)
class Ga4ReportRow:
    """GA4 の日ごとの数（runReport）の1行。dims・metrics は、頼んだ軸・指標の順の値（指標は GA4 が返す数のまま）。"""

    dims: list[str]
    metrics: list[float]


@dataclass(frozen=True)
class Ga4Match:
    """GA4 の絞り込み（軸の値が value と同じ行。negate なら、それ以外の行）。1時間ごとの表で、ランディングページなしのセッションと
    それ以外を分けて取るのに使う（data_sources.md §2.1）。"""

    dimension: str
    value: str
    negate: bool


@dataclass(frozen=True)
class Ga4Report:
    rows: list[Ga4ReportRow]
    row_count: int  # 全部の行の数（offset・limit で続きを取る）
    other_row: bool  # GA4 が一部の行を (other) にまとめた（dataLossFromOtherRow。data_sources.md §2）


@dataclass(frozen=True)
class EventRow:
    name: str  # イベント名（page_view、独自のイベントなど）
    event_count: int


class GoogleClient(Protocol):
    """1人の利用者の権限で GA4（と Search Console のサイトの一覧）を呼ぶ。"""

    async def list_account_summaries(self) -> list[AccountSummary]:
        """見られるアカウントとプロパティの一覧（Admin API の accountSummaries.list）。"""
        ...

    async def get_property(self, property_id: str) -> PropertyInfo:
        """プロパティの名前とタイムゾーン（Admin API の properties.get）。"""
        ...

    async def web_stream_hosts(self, property_id: str) -> list[str]:
        """プロパティのウェブのデータストリームのホスト（Admin API の properties.dataStreams.list）。

        Search Console のサイトを同じドメインで選ぶのに使う（data_sources.md §3）。
        """
        ...

    async def list_gsc_sites(self) -> list[str]:
        """見られる Search Console のサイト（Search Console API の sites.list）。確認していないサイトは除く。"""
        ...

    async def gsc_sitemaps(self, site_url: str) -> list[str]:
        """Search Console に登録したサイトマップの URL（sitemaps.list）。"""
        ...

    async def gsc_search_analytics(
        self,
        site_url: str,
        search_type: SearchType,
        start: date,
        end: date,
        dimensions: list[str],
        start_row: int,
        row_limit: int,
    ) -> list[GscRow]:
        """検索パフォーマンス（searchAnalytics.query。確定データのみ）。検索タイプごとに取る。ディスカバーは、軸にデバイスと
        クエリを使えず、掲載順位が返らない（data_sources.md §3）。"""
        ...

    async def ga4_report(
        self,
        property_id: str,
        day: date,
        dimensions: list[str],
        metrics: list[str],
        match: Ga4Match | None,
        offset: int,
        limit: int,
    ) -> Ga4Report:
        """1日分の数（Data API の runReport。data_sources.md §2）。match で絞る。行の並びは決まっていないので、続きは offset で取る。"""
        ...

    async def realtime_totals(self, property_id: str) -> Totals:
        """直近30分の合計（軸なし。data_sources.md §5 の1回目）。"""
        ...

    async def realtime_per_minute(self, property_id: str) -> list[MinuteRow]:
        """分ごとの PV・UU（minutesAgo。2回目）。値のない分は含まれない。"""
        ...

    async def realtime_top_pages(self, property_id: str, limit: int) -> list[PageRow]:
        """PV の多いページ（unifiedScreenName。3回目）。"""
        ...

    async def realtime_breakdown(
        self, property_id: str, dimension: BreakdownDimension, limit: int
    ) -> list[BreakdownRow]:
        """軸ごとの UU（deviceCategory が4回目、countryId が5回目）。UU の多い順。"""
        ...

    async def realtime_events(self, property_id: str, limit: int) -> list[EventRow]:
        """イベント名ごとの回数（eventName。6回目）。回数の多い順。"""
        ...
