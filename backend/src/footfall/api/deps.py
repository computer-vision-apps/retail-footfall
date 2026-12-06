"""Shared wiring: the service container and the dependency that hands it to routes."""

from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request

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


def get_owner(request: Request) -> str:
    """The id of whoever is asking, set by the visitor middleware. Without one the request is refused."""
    owner = request.scope.get("state", {}).get("owner")
    if not isinstance(owner, str) or not owner:
        raise RuntimeError("the visitor middleware did not identify this request")
    return owner


Dep = Annotated[Container, Depends(get_container)]
Owner = Annotated[str, Depends(get_owner)]


def owned_session(session_id: str, c: Dep, owner: Owner) -> str:
    """The session id, once it is known to belong to this visitor (anyone else's is not found)."""
    c.repo.get_owned_session(session_id, owner)
    return session_id


def owned_source(source_id: str, c: Dep, owner: Owner) -> str:
    c.repo.get_owned_source(source_id, owner)
    return source_id


def visible_clip(sample_id: str, c: Dep, owner: Owner) -> str:
    """A clip id this visitor may open: a shared sample, or an upload of their own."""
    c.media.get_for(sample_id, owner)
    return sample_id


def owned_upload(upload_id: str, c: Dep, owner: Owner) -> str:
    c.media.uploads.get_for(upload_id, owner)
    return upload_id


SessionId = Annotated[str, Depends(owned_session)]
SourceId = Annotated[str, Depends(owned_source)]
ClipId = Annotated[str, Depends(visible_clip)]
UploadId = Annotated[str, Depends(owned_upload)]
