"""取り込むときの値のそろえ方（database_design.md §7）。"""

import re
from datetime import UTC, date, datetime, timedelta
from urllib.parse import unquote, urlsplit

import pycountry

from glance.ga4_data import NOT_SET

# 文字列の長さの上限（UTF-8 のバイト数）。どれも一意の索引（主キー）に入るので、1行が索引の上限（約2700バイト）に
# 収まるように切る。いちばん多いのは GA4 の UTM×デバイスの表（パス1つと、ほかの値7つ）
LONG_TEXT_BYTES = 1_000  # パス・ページのタイトル・UA（GA4 のページの URL は1000文字まで、タイトルは300文字まで）
SHORT_TEXT_BYTES = 200  # そのほかの名前（参照元・キャンペーン・言語など。GA4 の値はふつう100文字まで）
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")


def clip(text: str, limit: int) -> str:
    """取り込む文字列をそろえる。制御文字を除き（NUL は DB の文字列に入れられない）、limit バイトに切る。
    GA4 の測定 ID はサイトの HTML に出ているので、第三者が変な値を送れる（2026-12-01 のレビュー。NUL の入ったパスが1つあると、
    その日の取り込みが失敗し続け、後の日も止まる）。"""
    return _CONTROL.sub("", text).encode()[:limit].decode(errors="ignore")


def page_path(url: str) -> str:
    """完全な URL をパスにする。ホスト名・クエリ文字列・# 以降を除き、パーセントエンコードを解除する（制御文字は除き、長さを切る）。"""
    return clip(unquote(urlsplit(url).path), LONG_TEXT_BYTES) or "/"


def country_code(alpha3: str) -> str:
    """GSC の3文字の国コード（jpn）を2文字（JP）にする。分からない国（zzz など）は (not set)。"""
    found = pycountry.countries.get(alpha_3=alpha3.upper())
    return found.alpha_2 if found else NOT_SET


def device(value: str) -> str:
    return value.lower()


_BING_DATE = re.compile(r"/Date\((-?\d+)([+-]\d{4})?\)/")


def bing_date(value: str) -> date:
    """Bing の /Date(1700035200000-0800)/ を日付にする。ずれがあれば、その地域の日付にする（なければ UTC）。"""
    found = _BING_DATE.fullmatch(value)
    if not found:
        raise ValueError(f"Bing の日付の形ではありません: {value}")
    moment = datetime.fromtimestamp(int(found.group(1)) / 1000, UTC)
    if found.group(2):
        sign = 1 if found.group(2)[0] == "+" else -1
        moment += sign * timedelta(hours=int(found.group(2)[1:3]), minutes=int(found.group(2)[3:5]))
    return moment.date()
