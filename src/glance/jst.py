"""日本時間。画面の期間と、取り込みの日・時の区切りは、日本時間で数える。"""

from datetime import date, datetime, time
from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
HOURS_PER_DAY = 24


def day_start(day: date) -> datetime:
    """その日の0時（日本時間）。"""
    return datetime.combine(day, time(), JST)
