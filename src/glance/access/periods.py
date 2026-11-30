"""アクセスの画面の期間と区切り（本物 service.py とデモ demo.py で共通。screen_design.md §9）。

- 直近24時間は1時間ごと（24区切り。最後は今の時で、途中まで）
- 7日・30日は1日ごと（日本時間の1日。最後は今日で、途中まで）
- 比べる期間は、同じ長さだけ前にずらす（何番目の区切りかでそろえる）
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from glance.access.schemas import AccessCompare, AccessPeriod, AccessSpan
from glance.report import Bucket
from glance.jst import JST

HOUR = timedelta(hours=1)
DAY = timedelta(days=1)
HOURLY_SLOTS = 24  # 直近24時間の区切りの数
PERIOD_DAYS: dict[AccessPeriod, int] = {"last_7_days": 7, "last_30_days": 30}


@dataclass(frozen=True)
class Window:
    bucket: Bucket
    buckets: list[datetime]  # 区切りの始まり（日本時間）
    start: datetime
    end: datetime  # 今（比べる期間は、同じ長さだけ前）

    @property
    def step(self) -> timedelta:
        return HOUR if self.bucket == "hour" else DAY

    def bucket_of(self, at: datetime) -> datetime:
        """その時刻の入る区切りの始まり。"""
        at = at.astimezone(JST)
        hour = at.replace(minute=0, second=0, microsecond=0)
        return hour if self.bucket == "hour" else hour.replace(hour=0)

    def span(self) -> AccessSpan:
        return AccessSpan(start=self.start, end=self.end)


def window(period: AccessPeriod, now: datetime) -> Window:
    now = now.astimezone(JST)
    if period in PERIOD_DAYS:
        days = PERIOD_DAYS[period]
        today = now.replace(hour=0, minute=0, second=0, microsecond=0)
        buckets = [today - (days - 1 - i) * DAY for i in range(days)]
        return Window("day", buckets, buckets[0], now)
    now_hour = now.replace(minute=0, second=0, microsecond=0)
    buckets = [now_hour - (HOURLY_SLOTS - 1 - i) * HOUR for i in range(HOURLY_SLOTS)]
    return Window("hour", buckets, buckets[0], now)


def previous(w: Window) -> Window:
    """比べる期間（同じ長さだけ前）。"""
    shift = len(w.buckets) * w.step
    return Window(w.bucket, [b - shift for b in w.buckets], w.start - shift, w.end - shift)


def windows(period: AccessPeriod, compare: AccessCompare, now: datetime) -> tuple[Window, Window | None]:
    """期間と、比べる期間（比べないときは None）。"""
    w = window(period, now)
    return w, previous(w) if compare == "previous_period" else None
