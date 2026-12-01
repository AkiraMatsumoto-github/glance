"""ページのタイトル（GA4 のページの表から。database_design.md §3）。GA4 の画面のランディングページ・閲覧ページと、
SEO の画面のページ（Search Console・Bing）で使う。"""

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.ext.asyncio import AsyncSession

from glance.db.models import Ga4DailyPage


def _slashed(path: str) -> str:
    return path if path.endswith("/") else f"{path}/"


async def page_titles(db: AsyncSession, site_ids: list[int], paths: set[str]) -> dict[tuple[int, str], str]:
    """（サイト, パス）ごとの今のタイトル（ページの表で、最後に出た日のタイトル）。ページの表に無いパスは入らない。
    GA4 はランディングページを末尾の「/」なしで、閲覧ページを「/」つきで返すことがあるので（2026-12-01、手元の LogiShift で
    確かめた）、「/」つきのパスでも探す。"""
    if not site_ids or not paths:
        return {}
    wanted = paths | {_slashed(p) for p in paths}
    rows = await db.execute(
        select(Ga4DailyPage.site_id, Ga4DailyPage.page, Ga4DailyPage.page_title)
        .ext(distinct_on(Ga4DailyPage.site_id, Ga4DailyPage.page))
        .where(Ga4DailyPage.site_id.in_(site_ids), Ga4DailyPage.page.in_(wanted), Ga4DailyPage.page_title != "")
        .order_by(Ga4DailyPage.site_id, Ga4DailyPage.page, Ga4DailyPage.date.desc(), Ga4DailyPage.page_views.desc())
    )
    found = {(site_id, page): title for site_id, page, title in rows}
    result = {}
    for site_id in site_ids:
        for path in paths:
            title = found.get((site_id, path)) or found.get((site_id, _slashed(path)))
            if title:
                result[(site_id, path)] = title
    return result
