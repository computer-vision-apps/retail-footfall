"""Shared wiring: the service container and the dependency that hands it to routes."""

from dataclasses import dataclass

from fastapi import Request

from footfall.api.limits import RateLimiter, client_key
from footfall.service.manager import SessionManager
from footfall.service.media import MediaLibrary
from footfall.service.sessions import SessionService
from footfall.service.streams import StreamLimiter
from footfall.settings import Settings
from footfall.store.repo import Repository


@dataclass
class Container:
    settings: Settings
    repo: Repository
    media: MediaLibrary
    manager: SessionManager
    sessions: SessionService
    streams: StreamLimiter
    limiter: RateLimiter | None = None  # public demo only


def admit(request: Request, c: Container) -> None:
    """Spend one of this visitor's expensive requests (uploads, run starts). A no-op outside demo mode."""
    if c.limiter is not None and c.settings.demo is not None:
        c.limiter.admit(client_key(request, c.settings.demo.trusted_proxies))


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container
