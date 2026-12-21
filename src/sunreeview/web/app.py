"""Starlette app factory of the local server (plan v2 section 1.13).

The security skeleton: ``/health``, an empty sample card inside a sandboxed iframe, the media
route (guarded by ``ensure_safe_path``) and one JSON probe route that the security tests use
for the Origin and size rules. The study screen (start page, static files, card frames and the
JSON API of ``docs/spec/impl-interfaces.md`` section 5) is mounted from ``web.study_api``.
"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from sunreeview.stats.teacher import OpsReader
from sunreeview.web.backend import StudyBackend
from sunreeview.web.deck_api import DeckApi
from sunreeview.web.media_api import MAX_MEDIA_BYTES, MEDIA_UPLOAD_PATH, MediaApi
from sunreeview.web.notes_api import NotesApi
from sunreeview.web.ops_api import DispatchLike, MirrorLike, OpsApi
from sunreeview.web.paths import UnsafePathError, ensure_safe_path
from sunreeview.web.security import (
    CARD_CSP,
    DEFAULT_LAUNCH_TTL,
    DEFAULT_MAX_BODY_BYTES,
    LOOPBACK_HOST,
    MEDIA_CSP,
    RedactingFilter,
    SecurityMiddleware,
    SecurityPolicy,
    TokenStore,
    error_response,
    validate_bind_host,
)
from sunreeview.web.settings_api import SettingsApi
from sunreeview.web.stats_api import StatsApi
from sunreeview.web.study_actions import action_routes
from sunreeview.web.study_api import DEFAULT_MAX_UPLOAD_BYTES, UPLOAD_PATH, StudyApi
from sunreeview.web.sync_api import SyncApi, SyncBackend

LOGGER_NAME = "sunreeview.web"

# The parent page of a card. No allow-same-origin: the card gets an opaque origin, so its
# scripts cannot reach this page, its cookies or its storage.
_CARD_PAGE = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>card</title></head>'
    '<body><iframe id="card" sandbox="allow-scripts" referrerpolicy="no-referrer" '
    'src="/card/content/sample"></iframe></body></html>'
)
_SAMPLE_CARD = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>card</title></head>'
    "<body></body></html>"
)


def create_app(
    *,
    port: int,
    host: str = LOOPBACK_HOST,
    media_dir: Path | None = None,
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
    launch_ttl: float = DEFAULT_LAUNCH_TTL,
    tokens: TokenStore | None = None,
    backend: StudyBackend | None = None,
    max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    extra_routes: Sequence[Route] = (),
    ops: OpsReader | None = None,
    ops_mirror: MirrorLike | None = None,
    ops_dispatch: DispatchLike | None = None,
    ops_join_code: Callable[[], str | None] | None = None,
    sync_backend: SyncBackend | None = None,
) -> Starlette:
    """Build the app for a server that listens on ``127.0.0.1:<port>``.

    ``port`` is the real port (bind first, then build the app). ``host`` exists so a wrong
    value is refused loudly: anything but ``127.0.0.1`` raises ``ValueError``. The app keeps
    its ``SecurityPolicy`` in ``app.state.policy``; the launcher takes the one-time URL from
    ``app.state.policy.launch_url()``.

    ``backend`` serves the study screen. Without one the API routes answer 503 and ``/media/``
    serves ``media_dir``. ``max_upload_bytes`` is the cap of the import upload route only; every
    other body stays under ``max_body_bytes``. ``ops`` mounts the read-only operator dashboard
    (``web.ops_api``); it also answers ``/`` when there is no study backend.
    ``ops_join_code`` reads the teacher's stored join code for the operator screen; the logger
    scrubs that value like a token.
    ``sync_backend`` serves the sync and consent screen; without one the ``/api/sync/*`` routes
    answer 501.
    """
    validate_bind_host(host)
    if not 1 <= port <= 65535:
        raise ValueError(f"port must be 1-65535 (the real listening port), got {port}")
    token_store = tokens or TokenStore(launch_ttl=launch_ttl)
    policy = SecurityPolicy(
        port=port,
        tokens=token_store,
        max_body_bytes=max_body_bytes,
        upload_limits={UPLOAD_PATH: max_upload_bytes, MEDIA_UPLOAD_PATH: MAX_MEDIA_BYTES},
    )
    study = StudyApi(backend, logger=policy.logger, max_upload_bytes=max_upload_bytes)
    _install_log_redaction(policy.logger, token_store, ops_join_code)

    media_root = media_dir

    async def health(request: Request) -> Response:
        return JSONResponse({"status": "ok"})

    async def card_page(request: Request) -> Response:
        return HTMLResponse(_CARD_PAGE)

    async def sample_card(request: Request) -> Response:
        return HTMLResponse(_SAMPLE_CARD, headers={"Content-Security-Policy": CARD_CSP})

    async def media(request: Request) -> Response:
        if media_root is None or not media_root.is_dir():
            return error_response("not_found", 404)
        try:
            target = ensure_safe_path(media_root, request.path_params["path"])
        except UnsafePathError:
            policy.logger.warning("rejected media path (unsafe)")
            return error_response("path_not_allowed", 403)
        if not target.is_file():
            return error_response("not_found", 404)
        return FileResponse(target, headers={"Content-Security-Policy": MEDIA_CSP})

    async def probe(request: Request) -> Response:
        # Security probe: reads the whole body so the size cap and the Origin rule can be
        # tested end to end. The real JSON API replaces it in Phase 3.
        body = await request.body()
        return JSONResponse({"received": len(body)})

    routes = [
        Route("/health", health, methods=["GET"]),
        Route("/card", card_page, methods=["GET"]),
        Route("/card/content/sample", sample_card, methods=["GET"]),
        Route("/api/probe", probe, methods=["POST"]),
        *(
            OpsApi(
                ops,
                logger=policy.logger,
                root_page=backend is None,
                mirror=ops_mirror,
                dispatcher=ops_dispatch,
                join_code=ops_join_code,
            ).routes()
            if ops
            else []
        ),
        *study.routes(),
        *MediaApi(backend, call=study._call, logger=policy.logger).routes(),
        *SettingsApi(backend, call=study._call, logger=policy.logger).routes(),
        *DeckApi(backend, call=study._call, logger=policy.logger).routes(),
        *NotesApi(
            backend, call=study._call, logger=policy.logger, frame_url=study._store_frame
        ).routes(),
        *extra_routes,
        *StatsApi(backend, logger=policy.logger).routes(),
        *SyncApi(sync_backend, logger=policy.logger).routes(),
        *action_routes(study),
    ]
    if backend is None:
        routes.append(Route("/media/{path:path}", media, methods=["GET"]))
    app = Starlette(
        routes=routes,
        middleware=[Middleware(SecurityMiddleware, policy=policy)],
    )
    app.state.policy = policy
    return app


def _install_log_redaction(
    logger: logging.Logger, tokens: TokenStore, join_code: Callable[[], str | None] | None
) -> None:
    """Scrub every token and the stored join code from records of the server logger (req. 10)."""

    def known_secrets() -> list[str]:
        code = join_code() if join_code is not None else None
        return [*tokens.secret_values(), *([code] if code else [])]

    logger.addFilter(RedactingFilter(known_secrets))
