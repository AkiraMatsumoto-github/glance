"""Search Console・Bing・Cloudflare・GA4・Buffer の数字を取り込むコマンド（technical_design.md §6.5）。

    uv run python -m glance.sync              # 紐づけた全サイトの GSC・Bing・Cloudflare・GA4・Buffer
    uv run python -m glance.sync --source bing
    uv run python -m glance.sync --site 1 --site 3
    uv run python -m glance.sync --months 16  # Search Console・GA4 の過去分（16ヶ月前の月初から、まだ取っていない日）

ふだんは、ログイン中に画面を開いたときに API が取り込む（glance/sync/auto.py）。このコマンドは、手で取りたいとき・
様子を見たいときに使う（表・期間・行数・成否を1行ずつ出す）。接続先と鍵は .env（GLANCE_DATABASE_URL・GLANCE_TOKEN_KEY など）から読む。
"""

import argparse
import asyncio
import sys
from datetime import datetime

from glance.clients import build_clients
from glance.config import Settings
from glance.db.session import create_engine, create_sessionmaker
from glance.jst import JST
from glance.logs import quiet_secret_logs
from glance.sync.auto import SOURCES
from glance.sync.common import Outcome
from glance.sync.gsc import MAX_MONTHS
from glance.sync.runner import Syncer


def _print(outcome: Outcome) -> None:
    span = f"{outcome.start}〜{outcome.end}" if outcome.start else "-"
    status = "OK" if outcome.error is None else f"失敗: {outcome.error}"
    if outcome.note:
        status += f"（{outcome.note}）"
    print(f"{outcome.site}\t{outcome.table}\t{span}\t{outcome.rows}行\t{status}", flush=True)


async def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(prog="python -m glance.sync", description="Search Console・Bing・Cloudflare・GA4・Buffer の数字を取り込む")
    parser.add_argument("--source", choices=[*SOURCES, "all"], default="all", help="取るソース（既定は全部）")
    parser.add_argument("--site", type=int, action="append", help="サイト ID（何度でも。省略すると紐づけた全サイト）")
    parser.add_argument(
        "--months",
        type=int,
        choices=range(1, MAX_MONTHS + 1),
        metavar=f"1〜{MAX_MONTHS}",
        help="Search Console・GA4 の過去分を取る。その月数前の月初から、まだ取っていない日も取る（ふだんは初回が3ヶ月前から）",
    )
    args = parser.parse_args(argv)

    settings = Settings()  # type: ignore[call-arg]
    settings.check()  # API と同じく、起動してはいけない組み合わせ（本番でのフェイクモードなど）を止める
    quiet_secret_logs()
    engine = create_engine(settings.database_url.get_secret_value())
    clients = build_clients(settings)  # API と同じ（フェイクモードではダミー。glance/clients.py）
    syncer = Syncer(
        create_sessionmaker(engine),
        clients.google_factory,
        clients.bing,
        clients.cloudflare,
        clients.buffer,
        clients.cipher,
        datetime.now(JST),
        sitemap_fetcher=clients.sitemap,
        allowed_emails=settings.allowed_email_list,
        months=args.months,
        report=_print,
    )
    sources = set(SOURCES) if args.source == "all" else {args.source}
    try:
        outcomes = await syncer.run(sources, args.site)
        if "gsc" in sources:
            outcomes += await syncer.run_gsc_discover(args.site)
    finally:
        await engine.dispose()
    if not outcomes:
        print("取り込むサイトがありません。設定でサイトを追加し、Search Console・Bing・Cloudflare・Buffer を紐づけてください。")
    return 1 if any(o.error for o in outcomes) else 0


if __name__ == "__main__":
    sys.exit(asyncio.run(main(sys.argv[1:])))
