"""Application factory: wires storage, the sample catalog, the worker manager, the guard and the routes."""

import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles

from footfall import __version__
from footfall.api import routes_catalog, routes_sessions, routes_sources, routes_uploads
from footfall.api.deps import Container
from footfall.api.errors import register_handlers
from footfall.api.guard import GuardMiddleware
from footfall.catalog import Catalog
from footfall.service.cameras import CameraRegistry
from footfall.service.manager import SessionManager
from footfall.service.media import MediaLibrary
from footfall.service.sessions import SessionService
from footfall.service.streams import StreamLimiter
from footfall.service.uploads import UploadStore
from footfall.settings import Settings
from footfall.store.db import Database
from footfall.store.repo import Repository
from footfall.store.uploads import UploadRepository

log = logging.getLogger("footfall.app")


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
    media = MediaLibrary(Catalog.load(settings.samples_dir), uploads, cameras)
    manager = SessionManager(repo, settings, media)
    forgotten, deleted = repo.purge(
        track_id_ttl_hours=settings.track_id_ttl_hours, retention_days=settings.retention_days
    )
    log.info("startup purge: forgot %d track ids, deleted %d expired sessions", forgotten, deleted)
    return Container(settings, repo, media, manager, SessionService(repo, manager, media, settings), StreamLimiter())


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncGenerator[None]:
        container = build_container(settings)
        app.state.container = container
        try:
            yield
        finally:
            container.manager.shutdown()

    app = FastAPI(
        title="Retail footfall", version=__version__, lifespan=lifespan,
        docs_url=None, redoc_url=None, openapi_url="/api/v1/openapi.json",
    )  # fmt: skip
    hosts = frozenset({f"127.0.0.1:{settings.port}", f"localhost:{settings.port}"})
    app.add_middleware(
        GuardMiddleware, allowed_hosts=hosts, allowed_origins=frozenset(settings.allowed_origins),
        upload_paths=frozenset({"/api/v1/uploads"}), max_upload=settings.video_limits.max_bytes,
    )  # fmt: skip
    register_handlers(app)
    app.include_router(routes_catalog.router)
    app.include_router(routes_sources.router)
    app.include_router(routes_sessions.router)
    app.include_router(routes_uploads.router)
    if settings.static_dir is not None and settings.static_dir.is_dir():
        app.mount("/", StaticFiles(directory=settings.static_dir, html=True), name="web")
    return app
