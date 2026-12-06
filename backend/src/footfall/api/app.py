"""Application factory: wires storage, the sample catalog, the worker manager, the guard and the routes."""

import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from footfall import __version__
from footfall.api import routes_catalog, routes_sessions, routes_sources, routes_uploads
from footfall.api.deps import Container
from footfall.api.errors import register_handlers
from footfall.api.guard import GuardMiddleware, Uploads
from footfall.api.limits import RateLimiter
from footfall.api.visitor import VisitorMiddleware
from footfall.catalog import Catalog
from footfall.service.cameras import CameraRegistry
from footfall.service.manager import SessionManager
from footfall.service.media import MediaLibrary
from footfall.service.sessions import SessionService
from footfall.service.stock import load_stock
from footfall.service.streams import StreamLimiter
from footfall.service.uploads import UploadStore
from footfall.settings import Settings
from footfall.store.db import Database
from footfall.store.repo import Repository, utcnow
from footfall.store.uploads import UploadRepository

log = logging.getLogger("footfall.app")
_HOUSEKEEPING_SECONDS = 60.0


def build_container(settings: Settings) -> Container:
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.data_dir / "footfall.db")
    database.migrate()
    repo = Repository(
        database, max_sessions=settings.max_sessions, max_events_per_session=settings.max_events_per_session,
        max_sources=settings.max_sources,
    )  # fmt: skip
    uploads = UploadStore(
        UploadRepository(database), settings.data_dir / "uploads", settings.video_limits,
        max_uploads=settings.max_uploads, ttl=settings.upload_ttl,
    )  # fmt: skip
    uploads.remove_leftovers()
    uploads.purge_expired()
    cameras = CameraRegistry(enabled=settings.cameras_enabled, max_seconds=settings.camera_max_seconds)
    stock = load_stock(settings.stock_manifest, settings.stock_dir, settings.video_limits)
    media = MediaLibrary(Catalog.load(settings.samples_dir), uploads, cameras, stock)
    manager = SessionManager(repo, settings, media)
    forgotten, deleted = repo.purge(
        track_id_ttl_hours=settings.track_id_ttl_hours, retention_days=settings.retention_days
    )
    log.info("startup purge: forgot %d track ids, deleted %d expired sessions", forgotten, deleted)
    demo = settings.demo
    limiter = RateLimiter(demo.requests_per_window, demo.window_seconds) if demo else None
    sessions = SessionService(repo, manager, media, settings)
    return Container(settings, repo, media, manager, sessions, StreamLimiter(), limiter)


def tidy_demo(container: Container) -> None:
    """Public demo: delete expired uploads, and sources (with their runs) older than the time limit."""
    demo = container.settings.demo
    if demo is None:
        return
    uploads = container.media.uploads.purge_expired()
    sources = container.repo.delete_sources_created_before(utcnow() - demo.ttl)
    if uploads or sources:
        log.info("demo housekeeping: deleted %d upload(s) and %d source(s)", len(uploads), sources)


async def _housekeeping(container: Container) -> None:
    while True:
        await asyncio.to_thread(tidy_demo, container)
        await asyncio.sleep(_HOUSEKEEPING_SECONDS)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        container = build_container(settings)
        app.state.container = container
        task = asyncio.create_task(_housekeeping(container)) if settings.demo else None
        try:
            yield
        finally:
            if task is not None:
                task.cancel()
            container.manager.shutdown()

    app = FastAPI(
        title="Retail footfall", version=__version__, lifespan=lifespan,
        docs_url=None, redoc_url=None, openapi_url="/api/v1/openapi.json",
    )  # fmt: skip
    hosts = frozenset({f"127.0.0.1:{settings.port}", f"localhost:{settings.port}", *settings.public_hosts})
    https = any(origin.startswith("https://") for origin in settings.allowed_origins)
    cookie_seconds = int(settings.demo.ttl.total_seconds()) if settings.demo else 0
    app.add_middleware(VisitorMiddleware, per_browser=settings.demo is not None, secure=https,
                       max_age_seconds=cookie_seconds)  # fmt: skip  # added first, so the guard runs before it
    app.add_middleware(
        GuardMiddleware, allowed_hosts=hosts, allowed_origins=frozenset(settings.allowed_origins),
        uploads=Uploads(frozenset({"/api/v1/uploads"}), settings.video_limits.max_bytes, https_only=https),
    )  # fmt: skip
    register_handlers(app)
    app.include_router(routes_catalog.router)
    app.include_router(routes_sources.router)
    app.include_router(routes_sessions.router)
    app.include_router(routes_uploads.router)
    if settings.static_dir is not None and settings.static_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="web")
    return app
