"""Shared wiring: the service container and the dependency that hands it to routes."""

from dataclasses import dataclass

from fastapi import Request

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


def get_container(request: Request) -> Container:
    container: Container = request.app.state.container
    return container
