"""外の API のクライアントと暗号化を作る（API の起動と取り込みのコマンドで共通。technical_design.md §11）。

フェイクモード（GLANCE_FAKE_GOOGLE=1）では、Google・Bing・Cloudflare・Buffer・サイトマップのどれもダミーにする
（手元とテストで、外につながずに動かすため。名前は Google だけのころの名残）。
"""

from dataclasses import dataclass

from glance.auth.crypto import TokenCipher
from glance.bing.client import BingClient, FakeBingClient, RealBingClient
from glance.buffer.client import BufferClient, FakeBufferClient, RealBufferClient
from glance.cloudflare.client import CloudflareClient, FakeCloudflareClient, RealCloudflareClient
from glance.config import Settings
from glance.google.factory import GoogleFactory, default_google_factory
from glance.sync.sitemap import FakeSitemapFetcher, HttpSitemapFetcher, SitemapFetcher


@dataclass(frozen=True)
class Clients:
    cipher: TokenCipher | None  # 鍵が無いとき（フェイクモードだけ）は None
    google_factory: GoogleFactory
    bing: BingClient
    cloudflare: CloudflareClient
    buffer: BufferClient
    sitemap: SitemapFetcher


def build_clients(settings: Settings) -> Clients:
    token_key = settings.token_key.get_secret_value()
    cipher = TokenCipher(token_key) if token_key else None
    fake = settings.fake_google
    return Clients(
        cipher=cipher,
        google_factory=default_google_factory(settings, cipher),
        bing=FakeBingClient() if fake else RealBingClient(),
        cloudflare=FakeCloudflareClient() if fake else RealCloudflareClient(),
        buffer=FakeBufferClient() if fake else RealBufferClient(),
        sitemap=FakeSitemapFetcher() if fake else HttpSitemapFetcher(),
    )
