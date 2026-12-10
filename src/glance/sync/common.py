"""取り込みの共通の部品。取得ログ（sync_runs）を書き、結果を報告する。消して入れ直すときの順番待ち。"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from glance.db.models import Base, Site, SyncRun

CHUNK = 1_000  # 1回の INSERT に入れる行数
# 日ごとの表（Search Console・GA4）の取る範囲（data_sources.md §1・§6）
FIRST_MONTHS = 3  # 初めて取るときは3ヶ月前の月初から（2026-11-29 利用者の決定。Search Console・GA4 の過去分はコマンドの --months で取る）
OVERLAP_DAYS = 3  # 直近は確定していないので、取得済みの最終日の3日前から取り直す


LOCK_KEY_BYTES = 8  # 順番待ちの鍵（PostgreSQL の advisory lock は 64 ビット）


async def wait_turn(db: AsyncSession, *keys: str | int | date) -> None:
    """同じ行を消して入れ直す取り込みが同時に動いたときの順番待ち（画面を開いたときの取り込みと、手で動かすコマンドなど）。
    keys（表・サイト・日など）が同じものどうしは、先に始めたトランザクションが終わるまで待つ（終わると放す）。
    待たないと、消して入れ直す間に同じ行を入れて重なる（2026-11-30、手元の GA4 の取り込みで重なって失敗した）。"""
    digest = hashlib.blake2b(repr(keys).encode(), digest_size=LOCK_KEY_BYTES).digest()
    await db.execute(select(func.pg_advisory_xact_lock(int.from_bytes(digest, "big", signed=True))))


async def insert_rows(db: AsyncSession, model: type[Base], rows: list[dict[str, Any]]) -> None:
    """行を CHUNK 行ずつ入れる。"""
    for i in range(0, len(rows), CHUNK):
        await db.execute(pg_insert(model), rows[i : i + CHUNK])


def months_ago(day: date, months: int) -> date:
    index = day.year * 12 + day.month - 1 - months
    return date(index // 12, index % 12 + 1, 1)


async def last_fetched(db: AsyncSession, site_id: int, table: str, stored: date | None) -> date | None:
    """取得済みの最終日。ふつうは数字のある最終日（stored）。数字が1日も無ければ（サイトを始める前の期間など）、
    前回までに取り終えた日（取得ログ）。まだ一度も取っていなければ None。"""
    if stored is not None:
        return stored
    return await db.scalar(select(func.max(SyncRun.end_date)).where(SyncRun.site_id == site_id, SyncRun.table_name == table))


def resume_from(first: date, latest: date | None) -> date:
    """取る範囲の始まり。取得済みの最終日（latest）の OVERLAP_DAYS 日前から（直近は確定していないので取り直す）。
    first より前は取らない。まだ一度も取っていなければ first から。"""
    return first if latest is None else max(first, latest - timedelta(days=OVERLAP_DAYS))


def span_days(first: date, last: date) -> list[date]:
    """first から last までの日（last が前なら空）。"""
    return [first + timedelta(days=i) for i in range((last - first).days + 1)]


def missing_past_days(oldest: date, start: date, have: set[date]) -> list[date]:
    """過去分（コマンドの --months）で足す日（古い順）。oldest から start の前の日までのうち、取得済み（have）でない日。"""
    return [d for d in span_days(oldest, start - timedelta(days=1)) if d not in have]


async def asked_days(db: AsyncSession, site_id: int, table: str, oldest: date, start: date) -> set[date]:
    """oldest から start の前の日までのうち、前の取り込みで取り終えた日（取得ログの始まりから、取り終えた最後の日まで）。
    数字が無かった日（サイトを始める前など）も入る。過去分を取るとき、そういう日を流すたびに聞き直さないため（2026-12-10
    利用者の依頼）。取り込みは古い日から順に取り、範囲の中で頼まなかった日は、その前から取得済みの日なので、範囲を全部入れてよい。"""
    runs = await db.execute(
        select(SyncRun.start_date, SyncRun.end_date).where(
            SyncRun.site_id == site_id, SyncRun.table_name == table, SyncRun.start_date < start, SyncRun.end_date >= oldest
        )
    )
    last = start - timedelta(days=1)
    return {d for first, end in runs for d in span_days(max(first, oldest), min(end, last))}


@dataclass
class Outcome:
    site: str
    source: str
    table: str
    start: date | None
    end: date | None
    rows: int
    error: str | None = None
    note: str | None = None  # 成功したが、知らせておくこと（件数の上限に達した、など）


def error_text(e: BaseException) -> str:
    return f"{type(e).__name__}: {e}"[:500]


class SyncLog:
    """取得ログを1行書き、その結果を報告する（コマンドは1行ずつ表示する）。"""

    def __init__(self, sessions: async_sessionmaker[AsyncSession], report: Callable[[Outcome], None]) -> None:
        self._sessions = sessions
        self.report = report

    async def write(
        self,
        site: Site,
        source: str,
        table: str,
        *,
        target: str,
        started_at: datetime,
        start: date | None = None,
        end: date | None = None,
        rows: int = 0,
        error: str | None = None,
        note: str | None = None,
    ) -> Outcome:
        async with self._sessions() as db:
            db.add(
                SyncRun(site_id=site.id, source=source, table_name=table, target=target, start_date=start, end_date=end,
                        rows=rows, ok=error is None, error=error, note=note, started_at=started_at)
            )
            await db.commit()
        outcome = Outcome(site.name, source, table, start, end, rows, error, note)
        self.report(outcome)
        return outcome
