"""デモ（ログイン不要の画面）に、実在のサイト名を出さない（screen_design.md §6。2026-11-30 利用者の指示）。

手元の確認とテストのダミー（glance/google/fake.py）のプロパティには実在のサイト名が付いているので、
それがデモの応答に混ざらないことを、デモの API を全部見て確かめる。
"""

import re

import pytest
from httpx import AsyncClient

REAL_NAMES = re.compile(r"logishift|techshift|conshift|finshift|leadhub", re.IGNORECASE)

DEMO_URLS = [
    "/api/demo/realtime",
    "/api/demo/seo?engine=google",
    "/api/demo/seo?engine=bing",
    "/api/demo/access",
    "/api/demo/access/sites/1",
    "/api/demo/access/crawlers",
    "/api/demo/ga4",
    "/api/demo/ga4/rows?kind=landing&sites=1&sites=2&sites=3&sites=4&sites=5",
    "/api/demo/ga4/rows?kind=page&sites=1&sites=2&sites=3&sites=4&sites=5",
    "/api/demo/ga4/rows?kind=country&sites=1&sites=2&sites=3&sites=4&sites=5",
    "/api/demo/ga4/rows?kind=event&sites=1&sites=2&sites=3&sites=4&sites=5",
    "/api/demo/ga4/flows/item?kind=channel&key=Organic%20Search&sites=1&sites=2&sites=3&sites=4&sites=5",
    "/api/demo/ga4/flows/item?kind=source_medium&key=google%20%2F%20organic&sites=1&sites=2&sites=3&sites=4&sites=5",
    "/api/demo/sns",
    "/api/demo/sns/posts/item?id=1-20261201-0-x",
    "/api/demo/sites",
    "/api/demo/ga4/properties",
    "/api/demo/sites/1/gsc",
    "/api/demo/bing/keys",
    "/api/demo/bing/keys/1/sites",
    "/api/demo/cloudflare/tokens",
    "/api/demo/cloudflare/tokens/1/zones",
    "/api/demo/buffer/keys",
    "/api/demo/buffer/keys/1/organizations",
]


@pytest.mark.parametrize("url", DEMO_URLS)
async def test_demo_shows_no_real_site_names(client: AsyncClient, url: str) -> None:
    response = await client.get(url)
    assert response.status_code == 200
    assert REAL_NAMES.findall(response.text) == []
