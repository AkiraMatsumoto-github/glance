"""UA から、Cloudflare Radar のボットの一覧（GET /radar/bots。BotBase）のボットと運営会社を引く
（screen_design.md §9、data_sources.md §8）。

一覧の各ボットは、UA に含まれる型（userAgentPatterns）を持つ。UA に型が含まれていれば、そのボットとみなす。
いくつも合うときは、いちばん長い型を使う（Googlebot-Image と Googlebot/ など）。型の中の [CHROME_VERSION] のような印は、
何にでも合う。型の無いボット（一覧の約半分）は、UA では見分けられないので使わない。
本物は一覧を1日1回 Radar から取って radar_bots に置く（glance/sync/cloudflare.py）。デモは、一覧から使う分だけを写した
glance/access/radar_bots_demo.py を使う。
UA の短い名前（Chrome 145 / Windows、Googlebot/2.1 など）も、ここで作る（short_name）。
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from glance.access.radar_bots_demo import RADAR_BOTS

_PLACEHOLDER = re.compile(r"\[[A-Z_]+\]")


@dataclass(frozen=True)
class RadarBot:
    name: str
    operator: str
    patterns: tuple[str, ...]  # UA に含まれる型（userAgentPatterns）


def bots_from_radar(items: Iterable[Mapping[str, Any]]) -> list[RadarBot]:
    """GET /radar/bots の result.bots を読む。"""
    return [
        RadarBot(name=item["name"], operator=item["operator"], patterns=tuple(item.get("userAgentPatterns") or ()))
        for item in items
    ]


def _compile(pattern: str) -> re.Pattern[str] | None:
    """印のある型は正規表現にする。印の無い型（ほとんど）は、そのまま含むかを見る（速い）。"""
    if not _PLACEHOLDER.search(pattern):
        return None
    return re.compile(".*?".join(re.escape(part) for part in _PLACEHOLDER.split(pattern)))


MEMO_MAX = 50_000  # 引いた結果を覚えておく UA の数（超えたら忘れる）


class BotMatcher:
    def __init__(self, bots: Iterable[RadarBot]) -> None:
        entries = [(pattern, _compile(pattern), bot) for bot in bots for pattern in bot.patterns if pattern]
        self._entries = sorted(entries, key=lambda e: -len(e[0]))  # 長い型から試す
        self._memo: dict[str, RadarBot | None] = {}

    def match(self, user_agent: str) -> RadarBot | None:
        if not user_agent:
            return None
        if user_agent in self._memo:
            return self._memo[user_agent]
        found = next(
            (bot for pattern, regex, bot in self._entries if (regex.search(user_agent) if regex else pattern in user_agent)),
            None,
        )
        if len(self._memo) >= MEMO_MAX:
            self._memo.clear()
        self._memo[user_agent] = found
        return found


@lru_cache(maxsize=1)
def demo_matcher() -> BotMatcher:
    return BotMatcher(bots_from_radar(RADAR_BOTS))


OTHER_KEY = "other"  # ボット判定はあるが、Radar の一覧に合わないもの（一覧に無いボット）
OTHER_TITLE = "一覧に無いボット"


def crawler_key(operator: str | None, verified: str | None) -> str | None:
    """クローラーの表の行の印。運営会社、一覧に無いが判定のあるものは OTHER_KEY。人のブラウザと道具（判定も一覧も無い）は None。
    運営会社が空のボット（Radar の一覧にあり得る）は、一覧に無いボットと同じに扱う（行の印を空にしない）。"""
    if operator:
        return operator
    return OTHER_KEY if verified else None


# --- UA の短い名前 ---------------------------------------------------------------------------------
# 表の1行目に出す。全体は2行目に出すので、見分けの手がかりになれば足りる

NO_UA = "（UA なし）"
SHORT_MAX = 60

_COMPATIBLE = re.compile(r"compatible;\s*([^;)]+)")
_BOT_TOKEN = re.compile(r"[\w.-]*(?:bot|crawler|spider)[\w.-]*(?:/[\w.~-]+)?", re.IGNORECASE)
_BROWSERS = [  # 先に書いたものから試す（Edge・Opera の UA には Chrome も入っている）
    ("Edge", re.compile(r"Edg(?:e|A|iOS)?/(\d+)")),
    ("Opera", re.compile(r"OPR/(\d+)")),
    ("Samsung Internet", re.compile(r"SamsungBrowser/(\d+)")),
    ("Firefox", re.compile(r"(?:Firefox|FxiOS)/(\d+)")),
    ("HeadlessChrome", re.compile(r"HeadlessChrome/(\d+)")),
    ("Chrome", re.compile(r"(?:Chrome|CriOS)/(\d+)")),
    ("Safari", re.compile(r"Version/(\d+)[\d.]* (?:Mobile/\w+ )?Safari/")),
]
_SYSTEMS = [
    ("iOS", re.compile(r"iPhone|iPad|iPod")),
    ("Android", re.compile(r"Android")),
    ("Windows", re.compile(r"Windows")),
    ("macOS", re.compile(r"Mac OS X|Macintosh")),
    ("ChromeOS", re.compile(r"CrOS")),
    ("Linux", re.compile(r"Linux")),
]


def short_name(user_agent: str) -> str:
    """UA の短い名前。ボットは名乗っている名前、ブラウザは「ブラウザ 版 / OS」、道具は先頭の名前。"""
    ua = user_agent.strip()
    if not ua:
        return NO_UA
    if m := _COMPATIBLE.search(ua):
        return m.group(1).strip()[:SHORT_MAX]
    if not ua.startswith("Mozilla/"):
        return ua.split("(")[0].strip()[:SHORT_MAX] or ua[:SHORT_MAX]
    if m := _BOT_TOKEN.search(ua):
        return m.group(0)[:SHORT_MAX]
    for name, regex in _BROWSERS:
        if m := regex.search(ua):
            system = next((s for s, r in _SYSTEMS if r.search(ua)), None)
            return f"{name} {m.group(1)}" + (f" / {system}" if system else "")
    return ua[:SHORT_MAX]
