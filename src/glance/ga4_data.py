"""GA4 の取り込み（glance/sync/ga4.py）と画面の API（glance/ga4/）で共通の値（database_design.md §3）。"""

from datetime import date, timedelta

from sqlalchemy import ColumnElement

from glance.db.models import Ga4Hourly, Ga4Users
from glance.jst import day_start

NOT_SET = "(not set)"  # GA4 の、値の無い行（ランディングページなし＝ページを見ていないセッションなど）。GA4 の値のまま
OTHER = "(その他)"  # 上位に入らなかった分をまとめた行（ランディングページ・閲覧ページは、取り込みで上位300に入らなかった分）

# 1時間ごとの表は、昨日までの14日と今日だけ持つ（過去7日を前の期間と比べられる長さ。2026-11-30 利用者の決定。初めは31日。
# 今日（途中）は 2026-12-01 から）
HOURLY_DAYS = 14
HOUR_FORMAT = "%Y%m%d%H"  # GA4 の dateHour

# ユーザー数の表で、いま取るのは日ごとの全体（言語ごと）だけ（週・月・内訳は、使うときに足す）
USERS_PERIOD = "day"
USERS_BREAKDOWN = "total"
USERS_DAILY_TOTAL = (Ga4Users.period == USERS_PERIOD, Ga4Users.breakdown == USERS_BREAKDOWN)


def hourly_first_day(today: date) -> date:
    """1時間ごとの数字がある最初の日（昨日までの HOURLY_DAYS 日の初日。そこから今日まで持つ）。"""
    return today - timedelta(days=HOURLY_DAYS)


def hours_between(first: date, last: date) -> list[ColumnElement[bool]]:
    """1時間ごとの表の、first から last までの日（日本時間）の行。"""
    return [Ga4Hourly.hour >= day_start(first), Ga4Hourly.hour < day_start(last + timedelta(days=1))]
