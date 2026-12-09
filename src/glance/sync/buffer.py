"""Buffer の取り込み（sns_design.md §6・§7、data_sources.md §9、database_design.md §11）。

1日1回、紐づけた組織の、送信から FETCH_DAYS 日以内の投稿を読み直し、投稿ごとに最新の値で書き換える。
間が空いたとき（画面を開かなかった・失敗が続いた）は、前に取り込んだ日から読む（間に送った投稿を抜かさない）。
Buffer は X が投稿後20日、Threads が30日まで数字を更新するが、回数の枠を投稿（LogiShift の記事告知）と分け合うので、
14日で読み直しを止める（2026-12-09 利用者の決定）。それより古い投稿は、最後に読んだ値のまま残る。
初めて取るときは、ほかのソースと同じく3ヶ月前の月初から。取り込むのは X と Threads の投稿だけ。
"""

import re
from datetime import UTC, date, datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from glance.auth.crypto import TokenCipher
from glance.buffer.client import BufferClient, SentPost
from glance.buffer.routes import BUFFER_KEYS
from glance.db.models import BufferKey, BufferPost, Connection, Site
from glance.jst import day_start
from glance.keys import site_secret
from glance.sync.common import CHUNK, FIRST_MONTHS, Outcome, SyncLog, error_text, last_fetched, months_ago
from glance.sync.values import SHORT_TEXT_BYTES, clip, page_path

TABLE = "buffer_posts"
FETCH_DAYS = 14  # 毎日読み直す範囲（送信から14日。sns_design.md §7）
NETWORKS = {"twitter": "x", "threads": "threads"}  # Buffer の channelService → 画面の SNS（ほかの SNS は取り込まない）
# URL は、URL に使える ASCII の文字の所まで（直後の全角のかっこ・句点を含めない）。終わりの ASCII のかっこ・句読点も外す
_URL = re.compile(r"https?://[!-~]+")
_URL_END = ").,]>'\""
_KEYS = ["site_id", "post_id"]
TRUNCATED_NOTE = "読む件数の上限に達したので、それより古い投稿は読んでいません"


def post_link(text: str) -> tuple[str | None, str | None]:
    """本文の記事の URL の、パスと utm_source（記事への流入を GA4 で数えるのに使う）。URL が無ければ (None, None)。
    記事の URL は、utm_source の付いた初めの URL（出典など別のサイトの URL が先にあっても、自分の記事を選ぶ）。
    どれにも付いていなければ初めの URL（UTM を付ける前の投稿）。"""
    urls = [found.rstrip(_URL_END) for found in _URL.findall(text)]
    if not urls:
        return None, None
    sources = [parse_qs(urlsplit(url).query).get("utm_source") for url in urls]
    url, source = next(((u, s) for u, s in zip(urls, sources, strict=True) if s), (urls[0], None))
    return page_path(url), clip(source[0], SHORT_TEXT_BYTES) if source else None


def buffer_values(site_id: int, posts: list[SentPost]) -> list[dict[str, Any]]:
    """取り込む行（X と Threads の投稿だけ）。表示は、X はインプレッション、Threads は閲覧数。"""
    values = []
    for post in posts:
        network = NETWORKS.get(post.service)
        if network is None:
            continue
        path, utm_source = post_link(post.text)
        m = post.metrics
        values.append(
            {
                "site_id": site_id,
                "post_id": post.id,
                "channel_id": post.channel_id,
                "network": network,
                "sent_at": post.sent_at,
                "text": post.text,
                "path": path,
                "utm_source": utm_source,
                "external_link": post.external_link,
                "views": m.get("impressions", m.get("views", 0)),
                "reactions": m.get("reactions", 0),
                "comments": m.get("comments", 0),
                "reposts": m.get("reposts", 0),
                "clicks": m.get("clicks", 0) if network == "x" else None,
                "quotes": m.get("quotes", 0) if network == "threads" else None,
            }
        )
    return values


class BufferSync:
    """1つのサイトの Buffer を取る。紐づけたキーで、紐づけた組織の投稿を読む。"""

    def __init__(
        self,
        sessions: async_sessionmaker[AsyncSession],
        log: SyncLog,
        client: BufferClient,
        cipher: TokenCipher | None,
        today: date,
    ) -> None:
        self._sessions = sessions
        self._log = log
        self._client = client
        self._cipher = cipher
        self._today = today

    async def run(self, site: Site, connection: Connection) -> list[Outcome]:
        started_at = datetime.now(UTC)
        target = connection.target
        assert target
        try:
            api_key = await self._api_key(site, connection)
            since = await self._since(site)
            sent = await self._client.sent_posts(api_key, target, day_start(since))
            values = buffer_values(site.id, sent.posts)
            await self._write(site, target, values)
        except Exception as e:  # noqa: BLE001 ログに残して、ほかのサイトは続ける
            return [await self._log.write(site, "buffer", TABLE, target=target, started_at=started_at, error=error_text(e))]
        return [
            await self._log.write(
                site, "buffer", TABLE, target=target, started_at=started_at, start=since, end=self._today, rows=len(values),
                note=TRUNCATED_NOTE if sent.truncated else None,
            )
        ]

    async def _api_key(self, site: Site, connection: Connection) -> str:
        async with self._sessions() as db:
            key = await db.get(BufferKey, connection.buffer_key_id) if connection.buffer_key_id else None
        return site_secret(self._cipher, BUFFER_KEYS.label, key, site)

    async def _since(self, site: Site) -> date:
        """読む始まりの日。初めては3ヶ月前の月初。取ったことがあれば、FETCH_DAYS 日前（今日を含む）と、前に取り込んだ日の
        早いほう（間が空いても、その間に送った投稿を抜かさない）。"""
        async with self._sessions() as db:
            fetched = await last_fetched(db, site.id, TABLE, None)
        if fetched is None:
            return months_ago(self._today, FIRST_MONTHS)
        return min(self._today - timedelta(days=FETCH_DAYS - 1), fetched)

    async def _write(self, site: Site, target: str, values: list[dict[str, Any]]) -> None:
        async with self._sessions() as db:
            # 紐づけの行を押さえ、読んでいる間に紐づけ先が変わっていたら書かない（前の組織の投稿を、新しい組織の数字として残さない。
            # 紐づけ先を変えると、glance/sites/links.py の set_link が前の数字を消す）
            current = await db.scalar(
                select(Connection.target).where(Connection.site_id == site.id, Connection.source == "buffer").with_for_update()
            )
            if current != target:
                raise RuntimeError("取り込みの間に Buffer の組織の紐づけが変わったので、書きませんでした")
            for i in range(0, len(values), CHUNK):
                statement = pg_insert(BufferPost).values(values[i : i + CHUNK])
                columns = {c: statement.excluded[c] for c in values[0] if c not in _KEYS}
                await db.execute(statement.on_conflict_do_update(index_elements=_KEYS, set_=columns))
            await db.commit()
