"""日本時間。画面の期間と、取り込みの日・時の区切りは、日本時間で数える。"""

from zoneinfo import ZoneInfo

JST = ZoneInfo("Asia/Tokyo")
