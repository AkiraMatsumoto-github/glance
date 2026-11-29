"""UA から、Cloudflare Radar のボットの一覧（GET /radar/bots。BotBase）のボットと運営会社を引く
（screen_design.md §9、data_sources.md §8）。

一覧の各ボットは、UA に含まれる型（userAgentPatterns）を持つ。UA に型が含まれていれば、そのボットとみなす。
いくつも合うときは、いちばん長い型を使う（Googlebot-Image と Googlebot/ など）。型の中の [CHROME_VERSION] のような印は、
何にでも合う。型の無いボット（一覧の約半分）は、UA では見分けられないので使わない。
本物は一覧を1日1回 Radar から取って置く（作るとき）。デモは、一覧から使う分だけを写した glance/access/radar_bots_demo.py を使う。
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from glance.access.schemas import AgentRow

_PLACEHOLDER = re.compile(r"\[[A-Z_]+\]")


@dataclass(frozen=True)
class RadarBot:
    slug: str
    name: str
    operator: str
    categories: tuple[str, ...]
    patterns: tuple[str, ...]


def bots_from_radar(items: Iterable[Mapping[str, Any]]) -> list[RadarBot]:
    """GET /radar/bots の result.bots を読む。"""
    return [
        RadarBot(
            slug=item["slug"],
            name=item["name"],
            operator=item["operator"],
            categories=tuple(item.get("categories") or ()),
            patterns=tuple(item.get("userAgentPatterns") or ()),
        )
        for item in items
    ]


def _compile(pattern: str) -> re.Pattern[str]:
    return re.compile(".*?".join(re.escape(part) for part in _PLACEHOLDER.split(pattern)))


class BotMatcher:
    def __init__(self, bots: Iterable[RadarBot]) -> None:
        entries = [(pattern, _compile(pattern), bot) for bot in bots for pattern in bot.patterns if pattern]
        self._entries = sorted(entries, key=lambda e: -len(e[0]))  # 長い型から試す

    def match(self, user_agent: str) -> RadarBot | None:
        if not user_agent:
            return None
        for _, regex, bot in self._entries:
            if regex.search(user_agent):
                return bot
        return None


@lru_cache(maxsize=1)
def demo_matcher() -> BotMatcher:
    from glance.access.radar_bots_demo import RADAR_BOTS

    return BotMatcher(bots_from_radar(RADAR_BOTS))


def with_bots(rows: list[AgentRow], matcher: BotMatcher) -> list[AgentRow]:
    """UA の行に、合ったボットと運営会社を入れる。"""
    for row in rows:
        bot = matcher.match(row.user_agent)
        row.bot, row.operator = (bot.name, bot.operator) if bot else (None, None)
    return rows


OTHER_KEY = "other"  # ボット判定はあるが、Radar の一覧に合わないもの（一覧に無いボット）
OTHER_TITLE = "一覧に無いボット"


def crawler_key(operator: str | None, verified: str | None) -> str | None:
    """クローラーの表の行の印。運営会社、一覧に無いが判定のあるものは OTHER_KEY。人のブラウザと道具（判定も一覧も無い）は None。"""
    if operator is not None:
        return operator
    return OTHER_KEY if verified is not None else None
