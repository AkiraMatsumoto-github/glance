"""Cloudflare のアクセスの取り込み（data_sources.md §8、screen_design.md §9）。IP は取らない。

1日ごと（日本時間の0時〜24時。ずっと持つ）と1時間ごと（直近48時間だけ持つ）は、同じ決まりで取る（Grain）:
取ってある最後の区切りの1つ前から今の区切りまで（初めは32日・48時間）を聞き、聞いた区切りの行を入れ替える。
1つ前も取り直すのは、数が遅れて届くことがあるため（今の区切りは途中の数）。途中で失敗したら、そこで止める（次回、続きから）。
- 1日ごと: 日本時間の1日を1回ずつ聞く（Cloudflare の日付は UTC なので、日本時間の0時〜24時を時刻で聞く）。
  ページ・UA×ページは、日ごとに多い順に上位 KEEP_TOP 件だけを持つ（ずっと持つので数を抑える）
- 1時間ごと: 24時間ずつまとめて聞き、1回に返る上限（10,000件）まで持つ（2026-11-29 利用者の決定）。ふだんは前の時と
  今の時の2時間を1回で聞くので、ほぼ全部が入る。上限まで返ったら、取得ログの note に残す（欠けがあるとわかるように）
- Radar のボットの一覧: 前に試してから1日たっていれば取り直す（全員で共通。glance/access/bots.py）
UA はほぼ全部を持つ。呼び出しの上限（5分で300回）に当たったら、待ってやり直す。
書く前に、紐づけ先がこの取り込みを始めたときのままかを確かめる（途中で付け替えたら、前のドメインの数を書かずに止める）。
"""

import asyncio
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Any, Literal

from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from glance.auth.crypto import TokenCipher
from glance.cloudflare.client import GRAPHQL_LIMIT, CloudflareClient, CloudflareRateLimited, Row, Traffic, Zone
from glance.cloudflare.routes import CLOUDFLARE_TOKENS
from glance.db.models import (
    CfAction,
    CfAgent,
    CfAgentStat,
    CfCrossStat,
    CfPageStat,
    CfPath,
    CfSiteStat,
    CloudflareToken,
    Connection,
    RadarBot,
    Site,
    SyncRun,
)
from glance.jst import JST
from glance.keys import site_secret
from glance.sync.common import CHUNK, Outcome, SyncLog, error_text, wait_turn

FIRST_DAYS = 32  # 初めて取るときの日数（Cloudflare に残っている長さ）
HOURLY_HOURS = 48  # 1時間ごとに持つ長さ（直近24時間と、比べる前の24時間）
HOURS_PER_QUERY = 24  # 1時間ごとの数を、1回に聞く長さ
KEEP_TOP = 1_000  # 1日ごとのページ・UA×ページを持つ件数（多い順。2026-11-29 に LeadHub で測り、上位1,000件で8割台を占めた）
LIMIT_NOTE = "1回に返る件数の上限に達したので、少ないページ・UA が欠けています"
RADAR_MAX_AGE = timedelta(days=1)
CONCURRENCY = 4  # Cloudflare を同時に呼ぶ数（サイトをまたいで）
RETRIES = 5
BACKOFF_SECONDS = 15.0  # 上限に当たったら、15秒・30秒・60秒…と待つ
# UA・パスを切る長さ（UTF-8 のバイト数）。一意の索引に入る長さ（約2,700バイト）より短くする。
# UA は訪れる人が自由に決められるので、並外れて長いもの・4バイトの文字だけのものも来る（2026-11-29 レビューの対応。
# 初めは文字数で切っていて、4バイトの文字の長い UA が1件あると、その日の取り込みが毎回止まった）
MAX_TEXT_BYTES = 1_000

DAY_TABLE = "cf_day"
HOUR_TABLE = "cf_hour"
RADAR_TABLE = "radar_bots"
CLOUDFLARE_TABLES = [DAY_TABLE, HOUR_TABLE]
STAT_MODELS = [CfSiteStat, CfAgentStat, CfPageStat, CfCrossStat]


@dataclass(frozen=True)
class Grain:
    """区切りの粒度ごとの取り方。"""

    name: Literal["day", "hour"]
    table: str  # 取得ログの表の名前
    unit: timedelta
    first: int  # 初めて取る区切りの数
    keep: int | None  # 持つ区切りの数（None はずっと）
    per_query: int  # 1回に聞く区切りの数
    top: int  # ページ・UA×ページを1回に返してもらう件数

    def slot(self, at: datetime) -> datetime:
        """その時刻の入る区切りの始まり（日本時間）。"""
        hour = at.astimezone(JST).replace(minute=0, second=0, microsecond=0)
        return hour if self.name == "hour" else hour.replace(hour=0)


DAILY = Grain("day", DAY_TABLE, timedelta(days=1), FIRST_DAYS, None, 1, KEEP_TOP)
HOURLY = Grain("hour", HOUR_TABLE, timedelta(hours=1), HOURLY_HOURS, HOURLY_HOURS, HOURS_PER_QUERY, GRAPHQL_LIMIT)


def action_code(action: str | None) -> CfAction:
    """Cloudflare がしたこと（securityAction）を、なし・ブロック・チャレンジの3つにまとめる。"""
    a = (action or "").lower()
    if a == "block":
        return CfAction.BLOCK
    if "challenge" in a and not any(word in a for word in ("solved", "bypass", "skip", "pass")):
        return CfAction.CHALLENGE
    return CfAction.NONE


def day_start(day: date) -> datetime:
    return datetime.combine(day, time(), JST)


def clip(text: str | None) -> str:
    """UA・パスを、DB の一意の索引に入る長さに切る。DB の文字列に入れられない NUL は除く。"""
    return (text or "").replace("\x00", "").encode()[:MAX_TEXT_BYTES].decode(errors="ignore")


def _agent(row: Row) -> tuple[str, str]:
    return clip(row.user_agent), row.verified or ""


def _path(row: Row) -> str:
    return clip(row.path)


class LinkChanged(Exception):
    """取り込みの途中で、紐づけ先が変わった（外した）。"""

    def __str__(self) -> str:
        return "取り込みの途中で紐づけ先が変わったので、止めました（次の取り込みで、新しい紐づけ先から取ります）"


def _empty_site_row() -> dict[str, int]:
    return {"requests": 0, "verified_bots": 0, "status_4xx": 0, "status_5xx": 0, "blocked": 0, "challenged": 0}


class CloudflareSync:
    """1つのサイトの Cloudflare を取る。紐づけたトークンで呼ぶ。"""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        log: SyncLog,
        client: CloudflareClient,
        cipher: TokenCipher | None,
        now: datetime,
    ) -> None:
        self._sessions = sessions
        self._log = log
        self._client = client
        self._cipher = cipher
        self._now = now.astimezone(JST)
        self._slots = asyncio.Semaphore(CONCURRENCY)
        self._radar = asyncio.Lock()  # 同じ取り込みの中で、ボットの一覧を取るのは1回だけ

    async def run(self, site: Site, connection: Connection) -> list[Outcome]:
        started_at = datetime.now(UTC)
        target = connection.target
        assert target
        try:
            token = await self._token(site, connection)
            zone = next((z for z in await self._call(self._client.zones, token) if z.name == target), None)
            if zone is None:
                raise RuntimeError("このトークンで見られないドメインです。サイト設定で Cloudflare を紐づけ直してください")
        except Exception as e:  # noqa: BLE001 ログに残して、ほかのサイトは続ける
            return [
                await self._log.write(site, "cloudflare", table, target=target, started_at=started_at, error=error_text(e))
                for table in CLOUDFLARE_TABLES
            ]
        outcomes = []
        radar = await self._refresh_radar(site, target, token)
        if radar is not None:
            outcomes.append(radar)
        outcomes.append(await self._fill(site, target, token, zone, DAILY))
        outcomes.append(await self._fill(site, target, token, zone, HOURLY))
        return outcomes

    async def _token(self, site: Site, connection: Connection) -> str:
        async with self._sessions() as db:
            token = await db.get(CloudflareToken, connection.cloudflare_token_id) if connection.cloudflare_token_id else None
        return site_secret(self._cipher, CLOUDFLARE_TOKENS.label, token, site)

    async def _call[**P, T](self, method: Callable[P, Awaitable[T]], *args: P.args, **kwargs: P.kwargs) -> T:
        for attempt in range(RETRIES + 1):
            async with self._slots:
                try:
                    return await method(*args, **kwargs)
                except CloudflareRateLimited:
                    if attempt == RETRIES:
                        raise
            await asyncio.sleep(BACKOFF_SECONDS * 2**attempt)
        raise AssertionError("unreachable")

    # --- Radar のボットの一覧 -------------------------------------------------------------------

    async def _refresh_radar(self, site: Site, target: str, token: str) -> Outcome | None:
        """前に試してから（取れても取れなくても）1日たっていれば取り直す。トークンに Radar の権限が無くても、
        失敗を試すのは1日1回にする。試した時刻は取得ログの radar_bots（どのサイトのものでも）。"""
        async with self._radar:
            started_at = self._now  # 次に試すかを、この取り込みの「今」と比べるため
            try:
                async with self._sessions() as db:
                    tried = await db.scalar(
                        select(func.max(SyncRun.started_at)).where(SyncRun.source == "cloudflare", SyncRun.table_name == RADAR_TABLE)
                    )
                if tried is not None and self._now - tried < RADAR_MAX_AGE:
                    return None
                bots = await self._call(self._client.radar_bots, token)
                rows = {
                    b["slug"]: {
                        "slug": b["slug"], "name": b.get("name") or b["slug"], "operator": b.get("operator") or "",
                        "categories": b.get("categories") or [], "patterns": b.get("userAgentPatterns") or [],
                        "fetched_at": self._now,
                    }
                    for b in bots
                    if b.get("slug")
                }
                async with self._sessions() as db:
                    await db.execute(delete(RadarBot))
                    values = list(rows.values())
                    for i in range(0, len(values), CHUNK):
                        # ほかの顧客の取り込みが同時に入れ替えたときは、先に入れたほうを残す（中身は同じ）
                        await db.execute(pg_insert(RadarBot).values(values[i : i + CHUNK]).on_conflict_do_nothing())
                    await db.commit()
            except Exception as e:  # noqa: BLE001 一覧が古いままでも、数は取れる
                return await self._log.write(site, "cloudflare", RADAR_TABLE, target=target, started_at=started_at,
                                             error=error_text(e))
            return await self._log.write(site, "cloudflare", RADAR_TABLE, target=target, started_at=started_at,
                                         start=self._now.date(), end=self._now.date(), rows=len(rows))

    # --- 1日ごと・1時間ごと ----------------------------------------------------------------------

    async def _latest(self, site_id: int, grain: Grain) -> datetime | None:
        """取ってある最後の区切りの始まり。"""
        async with self._sessions() as db:
            latest = await db.scalar(
                select(func.max(CfSiteStat.at)).where(CfSiteStat.site_id == site_id, CfSiteStat.granularity == grain.name)
            )
        return latest.astimezone(JST) if latest else None

    async def _fill(self, site: Site, target: str, token: str, zone: Zone, grain: Grain) -> Outcome:
        """足りない区切りを取る。取ってある最後の区切りの1つ前から今の区切りまで（初めは grain.first 個）を、
        grain.per_query 個ずつまとめて聞き、聞いた区切りの行を入れ替える。途中で失敗したら、そこで止める（次回は続きから）。
        持つ長さ（grain.keep）より古い区切りは消す。"""
        started_at = datetime.now(UTC)
        end = grain.slot(self._now) + grain.unit
        oldest = end - grain.first * grain.unit
        latest = await self._latest(site.id, grain)
        first = max(oldest, latest - grain.unit) if latest else oldest
        at, rows, limited, error = first, 0, False, None
        try:
            while at < end:
                part_end = min(at + grain.per_query * grain.unit, end)
                traffic = await self._call(
                    self._client.traffic, token, zone, at, part_end, hourly=grain.name == "hour", top=grain.top
                )
                limited = limited or traffic.reached_limit()
                slots = [at + i * grain.unit for i in range(round((part_end - at) / grain.unit))]
                rows += await self._store(site.id, target, grain.name, traffic, slots, default_at=at)
                at = part_end
            if grain.keep is not None:
                await self._drop_before(site.id, grain.name, end - grain.keep * grain.unit)
        except Exception as e:  # noqa: BLE001 ここで止め、次回は取ってある最後の区切りから続ける
            error = error_text(e)
        last = at - grain.unit if at > first else None
        return await self._log.write(
            site, "cloudflare", grain.table, target=target, started_at=started_at, start=first.date(),
            end=last.date() if last else None, rows=rows, error=error, note=LIMIT_NOTE if limited else None,
        )

    async def _drop_before(self, site_id: int, granularity: str, before: datetime) -> None:
        async with self._sessions() as db:
            for model in STAT_MODELS:
                await db.execute(
                    delete(model).where(model.site_id == site_id, model.granularity == granularity, model.at < before)
                )
            await db.commit()

    # --- 書き込み ------------------------------------------------------------------------------

    async def _ids(self, traffic: Traffic) -> tuple[dict[tuple[str, str], int], dict[str, int]]:
        """UA（とボット判定）・パスの番号。無ければ足す。ほかのサイトの取り込みと同時に足しても互いに待ち続けないよう、
        並べてから足し、すぐ確定する。"""
        agents = sorted({_agent(r) for r in [*traffic.agents, *traffic.cross]})
        paths = sorted({_path(r) for r in [*traffic.pages, *traffic.cross]})
        agent_ids: dict[tuple[str, str], int] = {}
        path_ids: dict[str, int] = {}
        async with self._sessions() as db:
            for i in range(0, len(agents), CHUNK):
                chunk = agents[i : i + CHUNK]
                values = [{"user_agent": ua, "verified": v} for ua, v in chunk]
                await db.execute(pg_insert(CfAgent).values(values).on_conflict_do_nothing())
                found = await db.execute(
                    select(CfAgent.id, CfAgent.user_agent, CfAgent.verified).where(CfAgent.user_agent.in_({ua for ua, _ in chunk}))
                )
                agent_ids.update({(r.user_agent, r.verified): r.id for r in found})
            for i in range(0, len(paths), CHUNK):
                chunk = paths[i : i + CHUNK]
                await db.execute(pg_insert(CfPath).values([{"path": p} for p in chunk]).on_conflict_do_nothing())
                found = await db.execute(select(CfPath.id, CfPath.path).where(CfPath.path.in_(chunk)))
                path_ids.update({r.path: r.id for r in found})
            await db.commit()
        return agent_ids, path_ids

    async def _store(
        self, site_id: int, target: str, granularity: str, traffic: Traffic, slots: list[datetime], *, default_at: datetime
    ) -> int:
        """数を書く。slots（聞いた日・時）の行は入れ替える。default_at は、区切りの無い行（1日ずつ聞いた日）の区切り。"""

        def at_of(row: Row) -> datetime:
            return row.at or default_at

        site_rows = {at: _empty_site_row() for at in slots}
        for r in traffic.totals:
            t = site_rows.setdefault(at_of(r), _empty_site_row())
            t["requests"] += r.count
            status = r.status or 0
            t["status_4xx"] += r.count if 400 <= status < 500 else 0
            t["status_5xx"] += r.count if 500 <= status < 600 else 0
            code = action_code(r.action)
            t["blocked"] += r.count if code == CfAction.BLOCK else 0
            t["challenged"] += r.count if code == CfAction.CHALLENGE else 0
        for r in traffic.verified:
            site_rows.setdefault(at_of(r), _empty_site_row())["verified_bots"] += r.count

        agent_ids, path_ids = await self._ids(traffic)
        # 同じ番号の組み合わせ（対応の書き方が違う、長い UA を切って同じになった、など）は足し合わせる
        agent_rows: dict[tuple[Any, ...], int] = {}
        for r in traffic.agents:
            key = (at_of(r), agent_ids[_agent(r)], r.status or 0, action_code(r.action))
            agent_rows[key] = agent_rows.get(key, 0) + r.count
        page_rows: dict[tuple[Any, ...], int] = {}
        for r in traffic.pages:
            key = (at_of(r), path_ids[_path(r)], r.status or 0, action_code(r.action))
            page_rows[key] = page_rows.get(key, 0) + r.count
        cross_rows: dict[tuple[Any, ...], int] = {}
        for r in traffic.cross:
            key = (at_of(r), agent_ids[_agent(r)], path_ids[_path(r)], r.status or 0)
            cross_rows[key] = cross_rows.get(key, 0) + r.count

        async with self._sessions() as db:
            await wait_turn(db, "cloudflare", site_id, granularity)
            # 紐づけ先がこの取り込みを始めたときのままかを、紐づけの行を押さえて確かめる。付け替え（glance/sites/links.py の
            # set_link）も同じ行を押さえてから前の数を消すので、前のドメインの数が新しいドメインの数として残らない
            # （2026-11-29 レビューの対応）
            current = await db.scalar(
                select(Connection.target)
                .where(Connection.site_id == site_id, Connection.source == "cloudflare")
                .with_for_update(read=True)
            )
            if current != target:
                raise LinkChanged()
            for model in STAT_MODELS:
                await db.execute(
                    delete(model).where(model.site_id == site_id, model.granularity == granularity, model.at.in_(slots))
                )
            base = {"site_id": site_id, "granularity": granularity}
            tables: list[tuple[type, list[dict[str, Any]]]] = [
                (CfSiteStat, [{**base, "at": at, **v} for at, v in site_rows.items()]),
                (CfAgentStat, [{**base, "at": at, "agent_id": a, "status": s, "action": c, "requests": n}
                               for (at, a, s, c), n in agent_rows.items()]),
                (CfPageStat, [{**base, "at": at, "path_id": p, "status": s, "action": c, "requests": n}
                              for (at, p, s, c), n in page_rows.items()]),
                (CfCrossStat, [{**base, "at": at, "agent_id": a, "path_id": p, "status": st, "requests": n}
                               for (at, a, p, st), n in cross_rows.items()]),
            ]
            count = 0
            for model, values in tables:
                for i in range(0, len(values), CHUNK):
                    await db.execute(pg_insert(model), values[i : i + CHUNK])
                count += len(values)
            await db.commit()
        return count
