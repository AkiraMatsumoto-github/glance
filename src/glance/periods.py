"""日付で数える画面（SEO・GA4）の期間と比べる期間（screen_design.md §7・§10、api_design.md §1 の period・compare と同じ解釈）。

期間の終わりは、そのソースのデータがある最終日（data_until）まで。デモと本物、SEO と GA4 で共通に使う。
固定バーの ‹ › で、期間を前に動かせる（shift_range。2026-12-03 利用者の決定）。
GA4 は、今日（途中）と昨日も選べる（DayName。今日の数字があるのは GA4 だけ。2026-12-01 利用者の決定。昨日は 2026-12-03 利用者の依頼）。
"""

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from glance.errors import AppError

PeriodName = Literal["last_7_days", "last_28_days", "this_month", "last_month", "custom"]
DayName = Literal["today", "yesterday"]
CompareName = Literal["previous_period", "previous_year", "none"]
_MONTH_PERIODS: tuple[PeriodName, ...] = ("this_month", "last_month")  # 月で決める期間（前の期間・‹ › は1ヶ月ずつ）


class PeriodError(ValueError):
    """期間の指定がおかしい（画面にそのまま出す文を持つ）。"""

    def app_error(self) -> AppError:
        return AppError(400, "invalid_period", str(self))


# 指定の期間の上限。長い期間は、日を全部並べる集計が重くなり、ほかの要求を止めてしまう（ログイン不要のデモもある）。
# GSC の保存期間（16ヶ月）が収まる長さにする（GA4 も同じ）
MAX_CUSTOM_DAYS = 500
# 指定の期間の始まりは、データがある最終日の3年前まで（それより前のデータは、どのソースにも無い）
EARLIEST_YEARS = 3
# ‹ で戻れる回数の上限（1日ずつ戻して3年ほど。366 は1年の日数の多いほう。日付の計算があふれないように、入口で断る。
# アクセスの画面も同じ）
MAX_SHIFT = EARLIEST_YEARS * 366


@dataclass(frozen=True)
class Range:
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1

    def dates(self) -> list[date]:
        return [self.start + timedelta(days=i) for i in range(self.days)]


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _previous_month(d: date) -> Range:
    end = _month_start(d) - timedelta(days=1)
    return Range(_month_start(end), end)


def _minus_year(d: date) -> date:
    try:
        return d.replace(year=d.year - 1)
    except ValueError:  # 2/29
        return d.replace(year=d.year - 1, day=28)


def resolve_period(
    period: PeriodName, data_until: date, start: date | None = None, end: date | None = None
) -> Range:
    if period == "last_7_days":
        return Range(data_until - timedelta(days=6), data_until)
    if period == "last_28_days":
        return Range(data_until - timedelta(days=27), data_until)
    if period == "this_month":
        return Range(_month_start(data_until), data_until)
    if period == "last_month":
        return _previous_month(data_until)
    if start is None or end is None:
        raise PeriodError("期間の始まりと終わりを指定してください")
    if start > end:
        raise PeriodError("期間の始まりが終わりより後になっています")
    if start > data_until:
        raise PeriodError(f"{data_until.isoformat()} より後のデータはまだありません")
    _check_earliest(start, data_until)
    # 終わりはデータがある最終日まで
    current = Range(start, min(end, data_until))
    if current.days > MAX_CUSTOM_DAYS:
        raise PeriodError(f"期間は {MAX_CUSTOM_DAYS} 日までにしてください")
    return current


def _check_earliest(start: date, data_until: date) -> None:
    earliest = data_until
    for _ in range(EARLIEST_YEARS):
        earliest = _minus_year(earliest)
    if start < earliest:
        raise PeriodError(f"{earliest.isoformat()} より前は指定できません")


def shift_range(period: PeriodName | DayName, current: Range, shift: int, data_until: date) -> Range:
    """‹ › で動かした期間。shift は、いまの期間から何回前か（0 はいまの期間。先へは動かせない）。
    今月・先月は1ヶ月ずつ（その月の全体）、ほかは期間の日数ずつ（2026-12-03 利用者の決定）。"""
    try:
        moved = _shift(period, current, shift)
    except (OverflowError, ValueError) as e:  # 日付の範囲の外（入口で回数を絞るので、ふつうは起きない）
        raise PeriodError("その期間には動かせません") from e
    _check_earliest(moved.start, data_until)
    return moved


def _shift(period: PeriodName | DayName, current: Range, shift: int) -> Range:
    if period in _MONTH_PERIODS:
        for _ in range(-shift):
            current = _previous_month(current.start)
        return current
    step = timedelta(days=current.days * shift)
    return Range(current.start + step, current.end + step)


def resolve_compare(compare: CompareName, period: PeriodName | DayName, current: Range) -> Range | None:
    try:
        return _compare(compare, period, current)
    except (OverflowError, ValueError) as e:  # 日付の範囲の外（期間の下限があるので、ふつうは起きない）
        raise PeriodError("比べる期間を決められません") from e


def _compare(compare: CompareName, period: PeriodName | DayName, current: Range) -> Range | None:
    if compare == "none":
        return None
    if compare == "previous_year":
        return Range(_minus_year(current.start), _minus_year(current.end))
    # 前の期間。今月・先月は前の月の全体、それ以外は直前の同じ日数（今日は昨日、昨日は一昨日の1日。今日は途中なので、少なめに出る）
    if period in _MONTH_PERIODS:
        return _previous_month(current.start)
    end = current.start - timedelta(days=1)
    return Range(end - timedelta(days=current.days - 1), end)
