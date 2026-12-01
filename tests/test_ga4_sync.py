"""GA4 の取り込み（glance/sync/ga4.py。data_sources.md §1・§2、database_design.md §3）。"""

import asyncio
from datetime import date

import pytest
from fastapi import FastAPI
from httpx import AsyncClient

from glance.ga4_data import OTHER
from glance.google.client import Ga4Match, Ga4Report, Ga4ReportRow
from glance.google.fake import FakeGoogleClient
from glance.sync import ga4
from glance.sync.common import months_ago
from glance.sync.ga4 import DAILY_TABLES, HOURLY_TABLE, PAGES, TOTALS, fold_pages, merge_rows, top_pages
from glance.sync.values import LONG_TEXT_BYTES, SHORT_TEXT_BYTES
from tests.conftest import add_site, at_noon, db_query, make_syncer

TODAY = date(2026, 11, 20)


def test_merge_rows_to_paths() -> None:
    rows = [
        Ga4ReportRow(["Japanese", "/a/?utm_source=x"], [1, 1, 2, 30, 0]),
        Ga4ReportRow(["Japanese", "/a/"], [2, 1, 3, 40, 1]),
        Ga4ReportRow(["Japanese", "/%E5%80%89%E5%BA%AB/"], [1, 0, 1, 5, 0]),
    ]
    merged = merge_rows(TOTALS.dims, rows)
    # クエリ文字列つきは同じページにまとめ、パーセントエンコードは解除する
    assert merged == {("Japanese", "/a/"): [3, 2, 5, 70, 1], ("Japanese", "/倉庫/"): [1, 0, 1, 5, 0]}


def test_merge_rows_strips_control_and_clips() -> None:
    # 第三者が送れる値（NUL の入ったパス・長い値）でも、DB に入る形にそろえる（2026-12-01 のレビュー）。そろえて同じになった行は足す
    rows = [
        Ga4ReportRow(["/a%00/", "A\x00", "Japanese"], [1, 10]),
        Ga4ReportRow(["/a/", "A", "Japanese"], [2, 20]),
        Ga4ReportRow(["/" + "あ" * 400, "い" * 400, "x" * 300], [1, 1]),
    ]
    merged = merge_rows(PAGES.dims, rows)
    assert merged[("/a/", "A", "Japanese")] == [3, 30]
    [(path, title, language)] = [key for key in merged if key[0] != "/a/"]
    assert len(path.encode()) <= LONG_TEXT_BYTES and len(title.encode()) <= LONG_TEXT_BYTES
    assert language == "x" * SHORT_TEXT_BYTES


def test_fold_keeps_top_and_not_set(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ga4, "LANDING_TOP", 2)
    merged = {
        ("Japanese", "/a"): [10, 0, 0, 0, 0],
        ("English", "/a"): [1, 0, 0, 0, 0],
        ("Japanese", "/b"): [5, 0, 0, 0, 0],
        ("Japanese", "/c"): [3, 0, 0, 0, 0],
        ("Japanese", "/d"): [2, 0, 0, 0, 0],
        ("Japanese", "(not set)"): [1, 0, 0, 0, 0],
    }
    keep = top_pages(merged, page_at=1)
    assert keep == {"/a", "/b", "(not set)"}
    folded = fold_pages(merged, page_at=1, keep=keep, blank={})
    # 上位2つ（全言語を足した順）と (not set) を残し、残りは言語ごとに (その他) に足す
    assert folded == {
        ("Japanese", "/a"): [10, 0, 0, 0, 0],
        ("English", "/a"): [1, 0, 0, 0, 0],
        ("Japanese", "/b"): [5, 0, 0, 0, 0],
        ("Japanese", OTHER): [5, 0, 0, 0, 0],
        ("Japanese", "(not set)"): [1, 0, 0, 0, 0],
    }


def test_fold_pages_blanks_title(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(ga4, "LANDING_TOP", 1)
    merged = {("/a", "A", "Japanese"): [5, 50], ("/b", "B", "Japanese"): [2, 10], ("/c", "C", "Japanese"): [1, 3]}
    # 閲覧ページの (その他) は、タイトルを空にする
    assert fold_pages(merged, page_at=0, keep=top_pages(merged, page_at=0), blank={1: ""}) == {
        ("/a", "A", "Japanese"): [5, 50],
        (OTHER, "", "Japanese"): [3, 13],
    }


async def test_sync_fills_tables(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await add_site(logged_in, "900000001")
    outcomes = await make_syncer(app, at_noon(TODAY)).run({"ga4"})
    first = months_ago(TODAY, 0)
    # 日ごとの表は今日まで、1時間ごとは直近14日の昨日まで（今日の分は自動では取らない）
    assert [(o.table, o.start, o.end, o.error) for o in outcomes] == [
        *((t.name, first, TODAY, None) for t in DAILY_TABLES),
        (HOURLY_TABLE, date(2026, 11, 6), date(2026, 11, 19), None),
    ]
    assert db_query(database_url, "SELECT min(date), max(date) FROM ga4_totals") == [(date(2026, 11, 1), TODAY)]
    landing = {page for (page,) in db_query(database_url, "SELECT DISTINCT landing_page FROM ga4_totals")}
    # クエリ文字列つきは同じページにまとめ、(not set) は残す
    assert landing == {"/", "/glossary/wms/", "/news/2024-problem/", "/tools/倉庫/", "(not set)"}
    assert {lang for (lang,) in db_query(database_url, "SELECT DISTINCT language FROM ga4_totals")} == {"Japanese", "English"}
    assert db_query(database_url, "SELECT count(DISTINCT page_title) FROM ga4_pages") == [(2,)]
    # ランディングページを持つ表は、全体の表と同じページ（クエリ文字列つきは同じページにまとめる）
    for table in ("ga4_audience", "ga4_utm_device", "ga4_events"):
        pages = {page for (page,) in db_query(database_url, f"SELECT DISTINCT landing_page FROM {table}")}
        assert pages == landing, table
    assert db_query(database_url, "SELECT DISTINCT period, breakdown, breakdown_value FROM ga4_users") == [("day", "total", "")]
    # 1時間ごとは24時間×日、ランディングページなしとそれ以外
    assert db_query(database_url, "SELECT count(DISTINCT hour), count(DISTINCT no_landing) FROM ga4_hourly") == [(14 * 24, 2)]
    # 取得ログの紐づけ先は、プロパティ ID
    assert db_query(database_url, "SELECT DISTINCT target FROM sync_runs WHERE source = 'ga4'") == [("900000001",)]


async def test_sync_refetches_last_days(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await add_site(logged_in, "900000001")
    await make_syncer(app, at_noon(TODAY)).run({"ga4"})
    before = db_query(database_url, "SELECT count(*) FROM ga4_totals")
    # 次の日は、取得済みの最終日の3日前から取り直す（入れ直すので、同じ日の行は増えない）。1時間ごとは、1時間ごとの表の
    # 最終日（昨日の19日）の3日前から、新しい昨日（20日）まで
    later = date(2026, 11, 21)
    [totals, *_rest, hourly] = await make_syncer(app, at_noon(later)).run({"ga4"})
    assert (totals.start, totals.end) == (date(2026, 11, 17), later)
    assert (hourly.start, hourly.end) == (date(2026, 11, 16), TODAY)
    [(per_day,)] = db_query(database_url, "SELECT count(*) FROM ga4_totals WHERE date = %s", (TODAY,))
    assert db_query(database_url, "SELECT count(*) FROM ga4_totals") == [(before[0][0] + per_day,)]


class OtherRow(FakeGoogleClient):
    """GA4 が一部の行を (other) にまとめた。"""

    async def ga4_report(
        self, property_id: str, day: date, dimensions: list[str], metrics: list[str], match: Ga4Match | None, offset: int, limit: int
    ) -> Ga4Report:
        report = await super().ga4_report(property_id, day, dimensions, metrics, match, offset, limit)
        return Ga4Report(rows=report.rows, row_count=report.row_count, other_row=True)


@pytest.mark.parametrize("google", [OtherRow(latency=(0, 0))])
async def test_sync_notes_other_row(app: FastAPI, logged_in: AsyncClient) -> None:
    await add_site(logged_in, "900000001")
    outcomes = await make_syncer(app, at_noon(TODAY)).run({"ga4"})
    assert all(o.error is None and o.note == f"{ga4.OTHER_ROW_NOTE}（20日）" for o in outcomes)


class Paged(FakeGoogleClient):
    """全体の表は、1回に2行ずつしか返さない（offset で続きを取る）。"""

    async def ga4_report(
        self, property_id: str, day: date, dimensions: list[str], metrics: list[str], match: Ga4Match | None, offset: int, limit: int
    ) -> Ga4Report:
        page = 2 if dimensions == TOTALS.dims else limit
        return await super().ga4_report(property_id, day, dimensions, metrics, match, offset, page)


@pytest.mark.parametrize("google", [Paged(latency=(0, 0))])
async def test_sync_reads_all_pages_of_rows(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await add_site(logged_in, "900000001")
    await make_syncer(app, at_noon(TODAY)).run({"ga4"})
    # 2言語×6ランディングページ（クエリ文字列つきを1つにまとめて5）の全部が入る
    assert db_query(database_url, "SELECT count(*) FROM ga4_totals WHERE date = %s", (TODAY,)) == [(10,)]


async def test_sync_fails_without_linked_user(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    await add_site(logged_in, "900000001")
    db_query(database_url, "UPDATE connections SET user_id = NULL WHERE source = 'ga4'")
    outcomes = await make_syncer(app, at_noon(TODAY)).run({"ga4"})
    assert [o.table for o in outcomes] == [*(t.name for t in DAILY_TABLES), HOURLY_TABLE]
    assert all(o.error and "紐づけた利用者がいません" in o.error and o.end is None for o in outcomes)
    assert db_query(database_url, "SELECT count(*) FROM ga4_totals") == [(0,)]


async def test_concurrent_syncs_do_not_collide(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    # 画面を開いたときの取り込みと、手で動かすコマンドが、同じサイトを同時に取っても、同じ日の行は重ならない
    await add_site(logged_in, "900000001")
    first, second = await asyncio.gather(
        make_syncer(app, at_noon(TODAY)).run({"ga4"}), make_syncer(app, at_noon(TODAY)).run({"ga4"})
    )
    assert all(o.error is None for o in [*first, *second]), [o.error for o in [*first, *second]]
    [(per_day,)] = db_query(database_url, "SELECT count(*) FROM ga4_totals WHERE date = %s", (TODAY,))
    assert per_day == 10



class HourlyFails(FakeGoogleClient):
    """1時間ごとの表を、ある日（FAIL_ON）だけ取れない。"""

    def __init__(self, fail_on: date | None) -> None:
        super().__init__(latency=(0, 0))
        self.fail_on = fail_on

    async def ga4_report(
        self, property_id: str, day: date, dimensions: list[str], metrics: list[str], match: Ga4Match | None, offset: int, limit: int
    ) -> Ga4Report:
        if "dateHour" in dimensions and day == self.fail_on:
            raise RuntimeError("一時的なエラー")
        return await super().ga4_report(property_id, day, dimensions, metrics, match, offset, limit)


@pytest.mark.parametrize("google", [HourlyFails(date(2026, 11, 10))])
async def test_hourly_gap_is_filled_next_time(
    app: FastAPI, logged_in: AsyncClient, database_url: str, google: HourlyFails
) -> None:
    # 1時間ごとの取得が途中で止まっても、次の回で抜けた日から埋まる（2026-12-01 のレビュー。初めは日ごとの表の範囲に
    # 合わせていて、抜けた日が14日たって消えるまで0のままだった）
    await add_site(logged_in, "900000001")
    [*_daily, hourly] = await make_syncer(app, at_noon(TODAY)).run({"ga4"})
    assert hourly.error and hourly.end == date(2026, 11, 9)
    google.fail_on = None
    [*_daily, hourly] = await make_syncer(app, at_noon(TODAY)).run({"ga4"})
    assert (hourly.start, hourly.end, hourly.error) == (date(2026, 11, 6), date(2026, 11, 19), None)
    assert db_query(database_url, "SELECT count(DISTINCT hour) FROM ga4_hourly") == [(14 * 24,)]


async def test_new_table_is_filled_from_first_range(app: FastAPI, logged_in: AsyncClient, database_url: str) -> None:
    # 全体の表が入っているサイトに、あとから表を足しても（ここではオーディエンスを空にする）、初めの範囲から埋める
    await add_site(logged_in, "900000001")
    await make_syncer(app, at_noon(TODAY)).run({"ga4"})
    db_query(database_url, "DELETE FROM ga4_audience")
    db_query(database_url, "DELETE FROM sync_runs WHERE table_name = 'ga4_audience'")
    [totals, *_rest] = await make_syncer(app, at_noon(TODAY)).run({"ga4"})
    assert totals.start == months_ago(TODAY, 0)
    assert db_query(database_url, "SELECT min(date) FROM ga4_audience") == [(months_ago(TODAY, 0),)]