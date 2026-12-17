"""Starlette app factory of the local server (plan v2 section 1.13).

The routes here are the security skeleton only: ``/health``, a placeholder start page, an
empty sample card inside a sandboxed iframe, the media route (guarded by ``ensure_safe_path``)
and one JSON probe route that the security tests use for the Origin and size rules. Card
rendering and the real JSON API come in Phase 3.
"""

from __future__ import annotations

import logging
from pathlib import Path

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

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

LOGGER_NAME = "sunreeview.web"

_START_PAGE = (
    '<!doctype html><html lang="en"><head><meta charset="utf-8"><title>sunReeview</title>'
    "</head><body></body></html>"
)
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
) -> Starlette:
    """Build the app for a server that listens on ``127.0.0.1:<port>``.

    ``port`` is the real port (bind first, then build the app). ``host`` exists so a wrong
    value is refused loudly: anything but ``127.0.0.1`` raises ``ValueError``. The app keeps
    its ``SecurityPolicy`` in ``app.state.policy``; the launcher takes the one-time URL from
    ``app.state.policy.launch_url()``.
    """
    validate_bind_host(host)
    if not 1 <= port <= 65535:
        raise ValueError(f"port must be 1-65535 (the real listening port), got {port}")
    token_store = tokens or TokenStore(launch_ttl=launch_ttl)
    policy = SecurityPolicy(port=port, tokens=token_store, max_body_bytes=max_body_bytes)
    _install_log_redaction(policy.logger, token_store)

    media_root = media_dir

    async def health(request: Request) -> Response:
        return JSONResponse({"status": "ok"})

    async def start_page(request: Request) -> Response:
        return HTMLResponse(_START_PAGE)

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
        Route("/", start_page, methods=["GET"]),
        Route("/card", card_page, methods=["GET"]),
        Route("/card/content/sample", sample_card, methods=["GET"]),
        Route("/media/{path:path}", media, methods=["GET"]),
        Route("/api/probe", probe, methods=["POST"]),
    ]
    app = Starlette(
        routes=routes,
        middleware=[Middleware(SecurityMiddleware, policy=policy)],
    )
    app.state.policy = policy
    return app


def _install_log_redaction(logger: logging.Logger, tokens: TokenStore) -> None:
    """Scrub every token from records of the server logger (requirement 10)."""
    logger.addFilter(RedactingFilter(tokens.secret_values))
