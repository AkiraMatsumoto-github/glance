"""FastAPI の起動。/api と、画面（Next.js で書き出した静的ファイル）をまとめて出す（technical_design.md §1）。

起動: uv run uvicorn glance.main:create_app --factory --host 127.0.0.1 --port 8101
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException
from starlette.staticfiles import StaticFiles
from starlette.types import Scope

from glance.access.routes import router as access_router
from glance.auth.routes import router as auth_router
from glance.bing.client import BingClient
from glance.bing.routes import router as bing_router
from glance.buffer.client import BufferClient
from glance.buffer.routes import router as buffer_router
from glance.clients import build_clients
from glance.cloudflare.client import CloudflareClient
from glance.cloudflare.routes import router as cloudflare_router
from glance.config import Settings
from glance.db.session import create_engine, create_sessionmaker
from glance.errors import AppError, app_error_handler
from glance.ga4.routes import router as ga4_router
from glance.google.factory import GoogleFactory
from glance.logs import quiet_secret_logs
from glance.realtime.routes import router as realtime_router
from glance.realtime.service import SITE_TIMEOUT_SECONDS
from glance.seo.routes import router as seo_router
from glance.sites.links import router as links_router
from glance.sites.routes import router as sites_router
from glance.sns.routes import router as sns_router
from glance.sync.auto import create_auto_sync
from glance.sync.auto import router as sync_router

WRITE_METHODS = {"POST", "PUT", "PATCH", "DELETE"}
# 書き込みの本文の上限。本文はログインの確認より先に読まれるので、ログインしていない人の大きな本文を断る
MAX_BODY_BYTES = 64 * 1024
# 全部の応答（画面・API）に付ける。ほかのサイトのフレームに埋め込ませない（クリックを盗む攻撃を防ぐ）。
# 送ったファイルの種類を、ブラウザに推測させない（2026-11-28 セキュリティレビューの対応）
SECURITY_HEADERS = {
    "X-Frame-Options": "DENY",
    "Content-Security-Policy": "frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
}


class PageFiles(StaticFiles):
    """静的書き出しの画面を出す。/login のような URL は login.html を返す。"""

    async def get_response(self, path: str, scope: Scope) -> Response:
        try:
            response = await super().get_response(path, scope)
        except HTTPException as e:
            if e.status_code != 404:
                raise
            response = None
        if (response is None or response.status_code == 404) and path not in ("", ".") and not path.endswith(".html"):
            try:
                html = await super().get_response(f"{path.rstrip('/')}.html", scope)
                # 304 は「ブラウザが持っている写しから変わっていない」。見つかったのと同じなので、そのまま返す
                # （200 だけを見ていたので、読み込み直しや Next.js の HEAD の要求に 404 を返していた。2026-11-29）
                if html.status_code in (200, 304):
                    return html
            except HTTPException:
                pass
        if response is None:
            raise HTTPException(status_code=404)
        return response


def create_app(
    settings: Settings | None = None,
    google_factory: GoogleFactory | None = None,
    realtime_timeout: float = SITE_TIMEOUT_SECONDS,
    bing_client: BingClient | None = None,
    cloudflare_client: CloudflareClient | None = None,
    buffer_client: BufferClient | None = None,
) -> FastAPI:
    settings = settings or Settings()  # type: ignore[call-arg]
    settings.check()
    quiet_secret_logs()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        yield
        # 止めるときに、画面を開いたときの取り込みが動いていれば止める
        await app.state.auto_sync.close()

    app = FastAPI(title="Glance", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    engine = create_engine(settings.database_url.get_secret_value())
    app.state.settings = settings
    app.state.engine = engine
    app.state.sessionmaker = create_sessionmaker(engine)
    # 暗号化（フェイクモードで鍵がないときは None）と、外の API のクライアント（フェイクモードではダミー。glance/clients.py）。
    # テストは、Google・Bing・Cloudflare・Buffer のクライアントを差し替える
    clients = build_clients(settings)
    app.state.cipher = clients.cipher
    app.state.google_factory = google_factory or clients.google_factory
    app.state.bing_client = bing_client or clients.bing
    app.state.cloudflare_client = cloudflare_client or clients.cloudflare
    app.state.buffer_client = buffer_client or clients.buffer
    app.state.sitemap_fetcher = clients.sitemap
    app.state.realtime_timeout = realtime_timeout
    # 画面を開いたときの取り込み（glance/sync/auto.py）
    app.state.auto_sync = create_auto_sync(app)

    app.add_exception_handler(AppError, app_error_handler)

    @app.middleware("http")
    async def api_guard(request: Request, call_next):  # type: ignore[no-untyped-def]
        is_api = request.url.path.startswith("/api/")
        # 書き込みの要求は JSON だけを受ける。SameSite=Lax のクッキーと合わせて、別のサイトからの書き込みを防ぐ
        if is_api and request.method in WRITE_METHODS:
            content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type != "application/json":
                return JSONResponse(
                    {"code": "unsupported_media_type", "message": "JSON で送ってください"}, status_code=415
                )
            # 長さの分からない（分割して送る）本文も、読まずに断る
            length = request.headers.get("content-length")
            chunked = "chunked" in request.headers.get("transfer-encoding", "").lower()
            if (length is not None and (not length.isdigit() or int(length) > MAX_BODY_BYTES)) or (length is None and chunked):
                return JSONResponse({"code": "payload_too_large", "message": "送る内容が大きすぎます"}, status_code=413)
        response = await call_next(request)
        if is_api:
            response.headers["Cache-Control"] = "no-store"
        return response

    # 後に足したものが外側になる。api_guard が断った応答（415・413）にも付ける
    @app.middleware("http")
    async def security_headers(request: Request, call_next):  # type: ignore[no-untyped-def]
        response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    app.include_router(auth_router)
    app.include_router(sites_router)
    app.include_router(links_router)
    app.include_router(bing_router)
    app.include_router(cloudflare_router)
    app.include_router(buffer_router)
    app.include_router(realtime_router)
    app.include_router(seo_router)
    app.include_router(ga4_router)
    app.include_router(access_router)
    app.include_router(sns_router)
    app.include_router(sync_router)

    @app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
    async def api_not_found(path: str) -> JSONResponse:
        return JSONResponse({"code": "not_found", "message": "見つかりません"}, status_code=404)

    static_dir = Path(settings.static_dir)
    if static_dir.is_dir():
        app.mount("/", PageFiles(directory=static_dir, html=True), name="web")

    return app
