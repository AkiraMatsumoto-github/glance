"""手元で Google を使わずに動かすためのダミー（GLANCE_FAKE_GOOGLE=1）。

数字はプロパティと「何時何分か」から決まる。同じ分に取り直すと同じ値になり、
時間が進むと分ごとの推移が左へずれていく。最後のプロパティ（エラー確認用）は、
リアルタイムを取ると必ず時間切れになる。
"""

import asyncio
import random
import time
from collections.abc import Callable
from datetime import date, timedelta

from glance.google.client import (
    AccountSummary,
    BreakdownDimension,
    BreakdownRow,
    EventRow,
    Ga4Match,
    Ga4Report,
    Ga4ReportRow,
    GooglePermissionDenied,
    GoogleUnavailable,
    GscRow,
    MinuteRow,
    PageRow,
    PropertyInfo,
    PropertySummary,
    SearchType,
    Totals,
)
from glance.ga4_data import HOUR_FORMAT
from glance.jst import HOURS_PER_DAY, day_start

# (プロパティ ID, 名前, 1分あたりの PV の目安)
_PROPERTIES = [
    ("900000001", "LogiShift", 7),
    ("900000002", "TechShift", 4),
    ("900000003", "ConShift", 3),
    ("900000004", "FinShift", 2),
    ("900000005", "LeadHub", 5),
    ("900000099", "エラー確認用（リアルタイムが必ず時間切れ）", 1),
]
_ACCOUNTS = [
    ("800000001", "ダミーのアカウント 1", ["900000001", "900000002", "900000003"]),
    ("800000002", "ダミーのアカウント 2", ["900000004", "900000005", "900000099"]),
]
ERROR_PROPERTY_ID = "900000099"

# ウェブのデータストリームのホストと、見られる Search Console のサイト（.example は実在しないドメイン）。
# 同じドメインのサイトの選び方（data_sources.md §3）を一通り試せるようにする:
# LogiShift はドメインと URL の両方（ドメインを選ぶ）、TechShift は URL だけ、ConShift は無し
_HOSTS = {
    "900000001": "www.logishift.example",
    "900000002": "techshift.example",
    "900000003": "conshift.example",
    "900000004": "finshift.example",
    "900000005": "leadhub.example",
}
FAKE_GSC_SITES = [
    "https://techshift.example/",
    "https://www.logishift.example/",
    "sc-domain:finshift.example",
    "sc-domain:leadhub.example",
    "sc-domain:logishift.example",
]

# デモ（ログインしない人に見せる画面）のサイト。実在のサイト名でダミーの数字を出すと本物と誤解されうるので、
# 名前は「デモサイト A〜E」にする。数字はダミーのプロパティ（エラー確認用を除く）から作る
DEMO_SITES = [
    ("900000001", "デモサイト A"),
    ("900000002", "デモサイト B"),
    ("900000003", "デモサイト C"),
    ("900000004", "デモサイト D"),
    ("900000005", "デモサイト E"),
]


def demo_domain(name: str) -> str:
    """デモのサイトのドメイン（デモサイト A → demo-a.example）。.example は例のために取ってあるもので、実在しない。"""
    return f"demo-{name[-1].lower()}.example"

_TOPICS = [
    "2024年問題",
    "WMS（倉庫管理システム）",
    "自動倉庫",
    "AGV と AMR の違い",
    "共同配送",
    "ラストワンマイル",
    "パレット輸送",
    "物流 DX",
    "3PL",
    "温度管理物流",
    "クロスドッキング",
    "モーダルシフト",
    "SCM",
    "在庫回転率",
    "ピッキングの効率化",
    "物流センターの立地",
    "ドローン配送",
    "トラックの積載率",
    "EC 物流",
    "返品物流",
    "フォークリフトの安全対策",
    "物流費の削減",
    "RFID",
    "需要予測",
]
_TITLE_FORMS = [
    "{t}とは？意味・仕組み・導入のポイントをわかりやすく解説",
    "{t}の最新動向まとめ",
    "{t}の事例10選",
    "{t}",
]


def _names() -> dict[str, tuple[str, int]]:
    return {pid: (name, rate) for pid, name, rate in _PROPERTIES}


class FakeGoogleClient:
    def __init__(
        self,
        latency: tuple[float, float] = (0.1, 0.5),
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._latency = latency
        self._clock = clock

    async def _wait(self) -> None:
        low, high = self._latency
        if high > 0:
            await asyncio.sleep(random.uniform(low, high))

    def _property(self, property_id: str) -> tuple[str, int]:
        found = _names().get(property_id)
        if found is None:
            raise GooglePermissionDenied(property_id)
        return found

    async def list_account_summaries(self) -> list[AccountSummary]:
        await self._wait()
        names = _names()
        return [
            AccountSummary(
                account_id=account_id,
                name=account_name,
                properties=[PropertySummary(pid, names[pid][0]) for pid in pids],
            )
            for account_id, account_name, pids in _ACCOUNTS
        ]

    async def get_property(self, property_id: str) -> PropertyInfo:
        await self._wait()
        name, _ = self._property(property_id)
        return PropertyInfo(property_id=property_id, name=name, time_zone="Asia/Tokyo")

    async def web_stream_hosts(self, property_id: str) -> list[str]:
        await self._wait()
        self._property(property_id)
        return [_HOSTS[property_id]] if property_id in _HOSTS else []

    async def list_gsc_sites(self) -> list[str]:
        await self._wait()
        return list(FAKE_GSC_SITES)

    async def gsc_sitemaps(self, site_url: str) -> list[str]:
        await self._wait()
        host = site_url.removeprefix("sc-domain:").removeprefix("https://").removesuffix("/")
        return [f"https://{host}/sitemap_index.xml"]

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
        # 1日ずつの決まった数字。日付・国・デバイス・ページ・クエリの組み合わせを、軸の数だけ作る
        await self._wait()
        # 本物と同じく、ディスカバーでは使えない軸を断る（2026-12-23 に本物で確かめた）
        if search_type == "discover" and (refused := {"device", "query"} & set(dimensions)):
            raise GoogleUnavailable(f"400: Requests for Discover cannot be grouped by {', '.join(sorted(refused))}")
        rows = [
            row
            for day in range((end - start).days + 1)
            for row in _fake_gsc_rows(site_url, search_type, start.toordinal() + day, dimensions)
        ]
        return rows[start_row : start_row + row_limit]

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
        # 1日分の決まった数字。軸の値の組み合わせを、軸の数だけ作る（GSC のダミーと同じ考え方）。絞り込みは、数字を変えて表す
        await self._wait()
        self._property(property_id)
        rows = _fake_ga4_rows(f"{property_id}:{match}", day, dimensions, metrics)
        return Ga4Report(rows=rows[offset : offset + limit], row_count=len(rows), other_row=False)

    def _minutes(self, property_id: str) -> list[MinuteRow]:
        _, rate = self._property(property_id)
        now_minute = int(self._clock() // 60)
        rows = []
        for minutes_ago in range(30):
            rng = random.Random(f"{property_id}:{now_minute - minutes_ago}")
            page_views = max(0, round(rng.gauss(rate, rate * 0.5)))
            active_users = min(page_views, max(0, round(page_views * rng.uniform(0.5, 0.9))))
            rows.append(MinuteRow(minutes_ago, page_views, active_users))
        return rows

    def _check_error(self, property_id: str) -> None:
        if property_id == ERROR_PROPERTY_ID:
            raise TimeoutError(property_id)

    async def realtime_totals(self, property_id: str) -> Totals:
        await self._wait()
        self._check_error(property_id)
        rows = self._minutes(property_id)
        rng = random.Random(f"{property_id}:{int(self._clock() // 60)}:key")
        # 同じ人が何分にもまたがるので、30分の人数は分ごとの人数の合計より少ない
        return Totals(
            page_views=sum(r.page_views for r in rows),
            active_users=round(sum(r.active_users for r in rows) * 0.6),
            key_events=rng.randint(0, 3),
        )

    async def realtime_per_minute(self, property_id: str) -> list[MinuteRow]:
        await self._wait()
        self._check_error(property_id)
        # 本物の API と同じく、値のない分は返さない
        return [r for r in self._minutes(property_id) if r.page_views > 0]

    async def realtime_top_pages(self, property_id: str, limit: int) -> list[PageRow]:
        await self._wait()
        self._check_error(property_id)
        total = sum(r.page_views for r in self._minutes(property_id))
        rng = random.Random(f"{property_id}:{int(self._clock() // 60)}:pages")
        topics = rng.sample(_TOPICS, k=min(limit, len(_TOPICS)))
        rows = []
        remaining = total
        for rank, topic in enumerate(topics):
            share = max(1, round(remaining * rng.uniform(0.15, 0.3))) if remaining > 0 else 0
            if share == 0:
                break
            remaining -= share
            # 題にサイト名を付けない（デモの画面にも出るので、ダミーのプロパティの名前（実在のサイト名）を出さない）
            title = rng.choice(_TITLE_FORMS).format(t=topic)
            rows.append(PageRow(title, share, max(1, round(share * rng.uniform(0.6, 0.9)))))
        rows.sort(key=lambda r: r.page_views, reverse=True)
        return rows[:limit]

    async def realtime_breakdown(
        self, property_id: str, dimension: BreakdownDimension, limit: int
    ) -> list[BreakdownRow]:
        await self._wait()
        self._check_error(property_id)
        # 30分の UU（realtime_totals と同じ考え方で、分ごとの人数の合計より少なくする）を区分に分ける
        total = round(sum(r.active_users for r in self._minutes(property_id)) * 0.6)
        rng = random.Random(f"{property_id}:{int(self._clock() // 60)}:{dimension}")
        if dimension == "deviceCategory":
            weights = {"mobile": rng.uniform(0.5, 0.75), "desktop": rng.uniform(0.2, 0.45), "tablet": rng.uniform(0.02, 0.07)}
        else:
            # 日本がほとんどで、Zaraz の判定のずれとボットで米国などが混ざる形にする
            weights = {
                "JP": rng.uniform(0.65, 0.85),
                "US": rng.uniform(0.08, 0.2),
                "CN": rng.uniform(0.0, 0.05),
                "SG": rng.uniform(0.0, 0.03),
                "KR": rng.uniform(0.0, 0.02),
                "(not set)": rng.uniform(0.0, 0.01),
            }
        scale = sum(weights.values())
        rows = []
        for key, weight in weights.items():
            active_users = round(total * weight / scale)
            if active_users > 0:
                rows.append(BreakdownRow(key, active_users))
        rows.sort(key=lambda r: r.active_users, reverse=True)
        return rows[:limit]

    async def realtime_events(self, property_id: str, limit: int) -> list[EventRow]:
        await self._wait()
        self._check_error(property_id)
        rows = self._minutes(property_id)
        page_views = sum(r.page_views for r in rows)
        users = sum(r.active_users for r in rows)
        rng = random.Random(f"{property_id}:{int(self._clock() // 60)}:events")
        # page_view は PV と同じ。ほかは GA4 が自動で送るものと、独自のイベントの例
        counts = {
            "page_view": page_views,
            "user_engagement": round(page_views * rng.uniform(0.6, 0.9)),
            "scroll": round(page_views * rng.uniform(0.2, 0.4)),
            "session_start": round(users * rng.uniform(0.5, 0.7)),
            "first_visit": round(users * rng.uniform(0.2, 0.4)),
            "click": round(page_views * rng.uniform(0.02, 0.08)),
            "cta_click": round(page_views * rng.uniform(0.01, 0.05)),
            "form_start": rng.randint(0, 3),
            "generate_lead": rng.randint(0, 2),
            "file_download": rng.randint(0, 2),
            "video_start": rng.randint(0, 2),
            "view_search_results": rng.randint(0, 4),
        }
        result = [EventRow(name, count) for name, count in counts.items() if count > 0]
        result.sort(key=lambda r: r.event_count, reverse=True)
        return result[:limit]


_GSC_VALUES = {
    "country": ["jpn", "usa", "zzz"],
    "device": ["MOBILE", "DESKTOP"],
    "page": ["/", "/glossary/wms/", "/news/2024-problem/", "/tools/%E5%80%89%E5%BA%AB/"],
    "query": ["wms とは", "2024年問題", "倉庫 管理", "物流 dx"],
}


def _fake_gsc_rows(site_url: str, search_type: SearchType, ordinal: int, dimensions: list[str]) -> list[GscRow]:
    day = date.fromordinal(ordinal)
    combos: list[list[str]] = [[]]
    for dim in dimensions:
        if dim == "date":
            values = [day.isoformat()]
        elif dim == "page":
            host = site_url.removeprefix("sc-domain:").removeprefix("https://").removesuffix("/")
            values = [f"https://{host}{path}" for path in _GSC_VALUES["page"]]
        else:
            values = _GSC_VALUES[dim]
        combos = [combo + [value] for combo in combos for value in values]
    rows = []
    for keys in combos:
        rng = random.Random(f"{site_url}:{'|'.join(keys)}")
        impressions = rng.randint(5, 400)
        clicks = rng.randint(0, impressions // 8)
        position = round(rng.uniform(1, 30), 1) if search_type == "web" else None
        rows.append(GscRow(keys=keys, clicks=clicks, impressions=impressions, position=position))
    return rows


# GA4 の軸のダミーの値（取り込みで、そろえ方・上位でまとめる処理を通せる形にする。ランディングページはクエリ文字列つきも混ぜる）
_GA4_VALUES = {
    "sessionDefaultChannelGroup": ["Organic Search", "Direct"],
    "deviceCategory": ["mobile", "desktop"],
    "newVsReturning": ["new", "returning"],
    "countryId": ["JP", "US"],
    "sessionSource": ["google", "(direct)"],
    "sessionMedium": ["organic"],
    "sessionCampaignName": ["(organic)"],
    "sessionManualTerm": ["(not set)"],
    "sessionManualAdContent": ["(not set)"],
    "eventName": ["page_view", "scroll"],
    "language": ["Japanese", "English"],
    "landingPage": ["/", "/glossary/wms/", "/glossary/wms/?utm_source=x", "/news/2024-problem/", "/tools/%E5%80%89%E5%BA%AB/", "(not set)"],
    "pagePath": ["/", "/glossary/wms/", "/news/2024-problem/", "/tools/%E5%80%89%E5%BA%AB/"],
    "pageTitle": ["WMS とは | ダミー", "2024年問題 | ダミー"],
}


def _fake_ga4_rows(seed: str, day: date, dimensions: list[str], metrics: list[str]) -> list[Ga4ReportRow]:
    combos: list[list[str]] = [[]]
    for dim in dimensions:
        # 1時間ごと（dateHour）は、その日の24時間
        hours = [(day_start(day) + timedelta(hours=h)).strftime(HOUR_FORMAT) for h in range(HOURS_PER_DAY)]
        values = hours if dim == "dateHour" else _GA4_VALUES[dim]
        combos = [combo + [value] for combo in combos for value in values]
    rows = []
    for dims in combos:
        rng = random.Random(f"{seed}:{day.isoformat()}:{'|'.join(dims)}")
        rows.append(Ga4ReportRow(dims=dims, metrics=[float(rng.randint(0, 50)) for _ in metrics]))
    return rows
