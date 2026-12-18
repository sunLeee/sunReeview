"""Security layer of the local server (plan v2 section 1.13, requirements 1-5, 9, 10).

Every HTTP request goes through ``SecurityMiddleware`` in this order:

1. H1 Host check (all paths). A Host outside the allowlist gets 403.
2. ``/health`` stops here: it needs no token.
3. H2 token check. A one-time launch value in the query is swapped for a session cookie;
   otherwise the cookie must match. No token gets 401.
4. H3 Origin check for POST, PUT, PATCH and DELETE. Anything but the app origin gets 403.
5. Body rules: JSON content type (415) and a size cap (413).

A request that sends both ``Content-Length`` and ``Transfer-Encoding`` is refused with 400
right after the Host check (RFC 9112 section 6.1: the two disagree about where the body
ends, and h11 lets ``Transfer-Encoding`` win). Any ``Transfer-Encoding`` counts as a body.

Every refusal is ``{"error": <reason code>, "message": <catalog text>}``; the codes are
``ERROR_REASONS`` and the texts are the ``error.<reason>`` keys of ``sunreeview.catalog``.
One exception: a browser that opens the address itself (GET, ``Accept`` has text/html, not an
``/api/`` path) and fails the token check gets the short public page ``launch-needed.html`` with
the same 401, so a person never sees JSON. The page holds no path and no token.

The middleware also adds the default security headers to every response. A route that sets
its own ``Content-Security-Policy`` (the card page) keeps it.
"""

from __future__ import annotations

import functools
import html
import logging
import re
import secrets
import threading
import time
from collections.abc import Callable, Iterable, Mapping, MutableMapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, quote, urlencode

from starlette.datastructures import Headers, MutableHeaders
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from sunreeview import catalog

LOOPBACK_HOST = "127.0.0.1"
COOKIE_NAME = "sunreeview_session"
"""Prefix of the session cookie. Cookies are shared by every port of 127.0.0.1, so the name has
the port in it: two running apps must not overwrite each other's session."""
LAUNCH_PARAM = "launch"
STATE_CHANGING_METHODS = frozenset({"POST", "PUT", "PATCH", "DELETE"})
SAFE_METHODS = frozenset({"GET", "HEAD"})

# Guess: the launch value lives 120 seconds. The plan leaves the lifetime open (1.13).
DEFAULT_LAUNCH_TTL = 120.0
# Guess: 1 MiB is enough for the JSON API. Upload routes will need their own larger cap.
DEFAULT_MAX_BODY_BYTES = 1 << 20

# Parent pages: same-origin resources only, no framing by others, card iframes allowed.
APP_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "object-src 'none'; base-uri 'none'; form-action 'self'; "
    "frame-src 'self'; frame-ancestors 'none'"
)
# Card pages (untrusted deck content): inline script and style only, no network at all
# (connect-src, frame-src, form-action), and the document itself is sandboxed so its origin
# is opaque even when it is opened outside the iframe.
CARD_CSP = (
    "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' data: blob:; font-src 'self' data:; "
    "connect-src 'none'; frame-src 'none'; object-src 'none'; form-action 'none'; "
    "base-uri 'none'; frame-ancestors 'self'; sandbox allow-scripts"
)
# Public, read-only math assets for the card frames (KaTeX, its fonts, mathrender.js). A card
# frame has an opaque origin, so the browser does not send the session cookie with its
# sub-requests; these paths therefore skip the token check (Host check and GET/HEAD still apply).
# They hold open-source files only: no secret, no user data.
CARD_ASSET_PREFIX = "/card/assets/"
# A card frame that holds math may load scripts, styles and fonts from CARD_ASSET_PREFIX of its
# own origin and from nowhere else (no 'self', no wildcard, no eval).
CARD_ASSET_DIRECTIVES = ("script-src", "style-src", "font-src")
# Images of a card frame: ``/card/frame/<frame id>/media/<name>``. The same reason as above (no
# cookie from an opaque origin). The frame id is a random 128-bit capability that only the signed-in
# page has seen, and the route serves image files of the media folder only (see study_api.py).
CARD_FRAME_MEDIA = re.compile(r"^/card/frame/[A-Za-z0-9_-]{1,64}/media/[^/]{1,255}$")

# Public static files. A browser fetches the page icon without the session cookie, so only this
# one file is served without a token. Every other file under /static/ still needs the cookie.
PUBLIC_STATIC_PATHS = frozenset(
    {"/static/favicon.svg", "/static/launch-needed.html", "/static/launch-needed.css"}
)

# The page a browser gets instead of JSON when it opens the address without the launch value or
# the cookie. Its style sheet is in PUBLIC_STATIC_PATHS because that request has no cookie either.
LAUNCH_NEEDED_PAGE = Path(__file__).parent / "static" / "launch-needed.html"
# Refusals of the token check. Only these may turn into the page above.
LAUNCH_NEEDED_REASONS = frozenset({"token_required", "launch_value_invalid"})
API_PREFIX = "/api/"


def card_csp_with_assets(origin: str) -> str:
    """``CARD_CSP`` plus the asset path of ``origin`` in script-src, style-src and font-src."""
    source = f"{origin}{CARD_ASSET_PREFIX}"
    parts = []
    for directive in CARD_CSP.split("; "):
        name = directive.split(" ", 1)[0]
        parts.append(f"{directive} {source}" if name in CARD_ASSET_DIRECTIVES else directive)
    return "; ".join(parts)


# Files served from the media folder must never run as pages of the app origin.
MEDIA_CSP = "default-src 'none'; sandbox"

# Reason codes of refusals (the ``error`` field). Each has an ``error.<code>`` catalog key.
ERROR_REASONS = (
    "host_not_allowed",
    "launch_value_invalid",
    "token_required",
    "origin_not_allowed",
    "bad_content_length",
    "conflicting_body_headers",
    "body_too_large",
    "json_content_type_required",
    "not_found",
    "path_not_allowed",
)

_REDACTED = "[redacted]"
_JSON_TYPE = re.compile(r"^application/json\s*(;|$)", re.IGNORECASE)


def validate_bind_host(host: str) -> str:
    """Accept only ``127.0.0.1``. ``0.0.0.0``, ``::`` and any other address are refused."""
    if host != LOOPBACK_HOST:
        raise ValueError(f"the server binds to {LOOPBACK_HOST} only, not {host!r}")
    return host


class TokenStore:
    """Per-run secrets: one session token and one single-use launch value."""

    def __init__(
        self,
        *,
        launch_ttl: float = DEFAULT_LAUNCH_TTL,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._clock = clock
        self._launch_ttl = launch_ttl
        self._lock = threading.Lock()
        self._session = secrets.token_urlsafe(32)
        self._launch: str | None = secrets.token_urlsafe(32)
        self._launch_expires = clock() + launch_ttl

    @property
    def launch_value(self) -> str | None:
        """The unused launch value, or None once it was used or has expired."""
        with self._lock:
            if self._launch is not None and self._clock() > self._launch_expires:
                self._launch = None
            return self._launch

    def consume_launch(self, value: str) -> bool:
        """Spend the launch value. True only for the right value, once, before it expires."""
        with self._lock:
            current = self._launch
            if current is None:
                return False
            if self._clock() > self._launch_expires:
                self._launch = None
                return False
            if not secrets.compare_digest(value.encode(), current.encode()):
                return False
            self._launch = None
            return True

    def reissue_launch(self) -> None:
        """Replace the launch value by a new one with a fresh time limit.

        The old value stops working at once, so it can never be used twice. Only the running
        app calls this (to reopen its window); the value is made here, never read from a file.
        """
        with self._lock:
            self._launch = secrets.token_urlsafe(32)
            self._launch_expires = self._clock() + self._launch_ttl

    def session_cookie_value(self) -> str:
        return self._session

    def check_session(self, value: str | None) -> bool:
        if not value:
            return False
        return secrets.compare_digest(value.encode(), self._session.encode())

    def secret_values(self) -> list[str]:
        """Every secret that currently exists. Used to scrub log text."""
        with self._lock:
            values = [self._session]
            if self._launch is not None:
                values.append(self._launch)
        return values


class RedactingFilter(logging.Filter):
    """Replace every known secret in a log record by a marker (requirement 10)."""

    def __init__(self, secrets_source: Callable[[], Iterable[str]]) -> None:
        super().__init__()
        self._source = secrets_source

    def filter(self, record: logging.LogRecord) -> bool:
        text = record.getMessage()
        for secret in self._source():
            if secret and secret in text:
                text = text.replace(secret, _REDACTED)
        record.msg = text
        record.args = None
        return True


@dataclass(frozen=True)
class SecurityPolicy:
    """Everything the middleware needs to decide. ``port`` is the real listening port."""

    port: int
    tokens: TokenStore
    max_body_bytes: int = DEFAULT_MAX_BODY_BYTES
    logger: logging.Logger = field(default_factory=lambda: logging.getLogger("sunreeview.web"))
    # Upload routes: path -> own size cap. The token and Origin checks still apply to them. The
    # route itself checks the content type (it takes a raw file, not JSON).
    upload_limits: Mapping[str, int] = field(default_factory=dict)

    def body_limit(self, path: str) -> int:
        """The body size cap for ``path``: the upload cap or the JSON cap."""
        return self.upload_limits.get(path, self.max_body_bytes)

    @property
    def cookie_name(self) -> str:
        return f"{COOKIE_NAME}_{self.port}"

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return frozenset({f"{LOOPBACK_HOST}:{self.port}", f"localhost:{self.port}"})

    @property
    def allowed_origin(self) -> str:
        return f"http://{LOOPBACK_HOST}:{self.port}"

    def launch_url(self) -> str:
        """URL for the window. It holds the one-time launch value, so never log it."""
        value = self.tokens.launch_value
        if value is None:
            raise RuntimeError("the launch value is already used or expired")
        return f"{self.allowed_origin}/?{LAUNCH_PARAM}={quote(value)}"


class BodyTooLargeError(Exception):
    pass


def error_response(reason: str, status_code: int) -> JSONResponse:
    """The JSON body of a refusal: the stable reason code plus the catalog sentence."""
    if reason not in ERROR_REASONS:
        raise ValueError(f"unknown error reason {reason!r}")
    body = {"error": reason, "message": catalog.get(f"error.{reason}")}
    return JSONResponse(body, status_code=status_code)


@functools.cache
def _launch_needed_html() -> str:
    return LAUNCH_NEEDED_PAGE.read_text(encoding="utf-8")


def _is_page_navigation(scope: Scope, headers: Headers) -> bool:
    """True for a browser opening an address: GET, HTML accepted, and not an API path."""
    return (
        scope["method"] == "GET"
        and not scope["path"].startswith(API_PREFIX)
        and "text/html" in headers.get("accept", "").lower()
    )


def _is_json(content_type: str) -> bool:
    return bool(_JSON_TYPE.match(content_type.strip()))


class SecurityMiddleware:
    """Pure ASGI middleware. See the module docstring for the order of the checks."""

    def __init__(self, app: ASGIApp, policy: SecurityPolicy) -> None:
        self.app = app
        self.policy = policy

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "lifespan":
            await self.app(scope, receive, send)
            return
        if scope["type"] != "http":
            # The server has no WebSocket routes. Refuse before anything runs.
            await receive()
            await send({"type": "websocket.close", "code": 1008})
            return

        policy = self.policy
        method = scope["method"]
        path = scope["path"]
        send = self._with_default_headers(send)
        headers = Headers(scope=scope)

        # H1: Host check.
        if headers.get("host", "").lower() not in policy.allowed_hosts:
            await self._reject(scope, receive, send, 403, "host_not_allowed")
            return

        # Two headers that disagree about the body length: refuse (request smuggling guard).
        if "content-length" in headers and "transfer-encoding" in headers:
            await self._reject(scope, receive, send, 400, "conflicting_body_headers")
            return

        # /health asks for the Host check only.
        if path == "/health" and method in SAFE_METHODS:
            await self.app(scope, receive, send)
            return

        # Page icon: no token, GET and HEAD only.
        if (
            path in PUBLIC_STATIC_PATHS
            and method in SAFE_METHODS
            and b"launch=" not in scope["query_string"]
        ):
            await self.app(scope, receive, send)
            return

        # Card math assets: no token (the card frame cannot send the cookie), GET and HEAD only.
        if (
            path.startswith(CARD_ASSET_PREFIX)
            and method in SAFE_METHODS
            and b"launch=" not in scope["query_string"]
        ):
            await self.app(scope, receive, send)
            return

        # Card frame images: no token, the frame id in the path is the capability.
        if (
            method in SAFE_METHODS
            and CARD_FRAME_MEDIA.match(path)
            and b"launch=" not in scope["query_string"]
        ):
            await self.app(scope, receive, send)
            return

        # H2: token check (launch exchange or session cookie).
        query = parse_qsl(scope["query_string"].decode("latin-1"), keep_blank_values=True)
        launch_values = [v for k, v in query if k == LAUNCH_PARAM]
        if launch_values:
            if method in SAFE_METHODS and policy.tokens.consume_launch(launch_values[0]):
                response = self._exchange_response(
                    path, query, as_page=_is_page_navigation(scope, headers)
                )
                await response(scope, receive, send)
            else:
                await self._reject(scope, receive, send, 401, "launch_value_invalid")
            return
        if not policy.tokens.check_session(Request(scope).cookies.get(policy.cookie_name)):
            await self._reject(scope, receive, send, 401, "token_required")
            return

        # H3: Origin check for requests that change state.
        if method in STATE_CHANGING_METHODS and headers.get("origin") != policy.allowed_origin:
            await self._reject(scope, receive, send, 403, "origin_not_allowed")
            return

        # H4: body rules.
        if method in STATE_CHANGING_METHODS:
            raw_length = headers.get("content-length")
            if raw_length is not None:
                if not (raw_length.isascii() and raw_length.isdigit()):
                    await self._reject(scope, receive, send, 400, "bad_content_length")
                    return
                if int(raw_length) > policy.body_limit(path):
                    await self._reject(scope, receive, send, 413, "body_too_large")
                    return
            # Any Transfer-Encoding means a body, even without a Content-Length.
            has_body = "transfer-encoding" in headers or (
                raw_length is not None and int(raw_length) > 0
            )
            is_upload = path in policy.upload_limits
            if has_body and not is_upload and not _is_json(headers.get("content-type", "")):
                await self._reject(scope, receive, send, 415, "json_content_type_required")
                return

        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(
                scope, self._limited_receive(receive, policy.body_limit(path)), tracking_send
            )
        except BodyTooLargeError:
            if started:
                raise
            await self._reject(scope, receive, send, 413, "body_too_large")

    def _limited_receive(self, receive: Receive, limit: int) -> Receive:
        """Count the body as it streams in, for requests without a Content-Length."""
        seen = 0

        async def limited() -> Message:
            nonlocal seen
            message = await receive()
            if message["type"] == "http.request":
                seen += len(message.get("body", b""))
                if seen > limit:
                    raise BodyTooLargeError
            return message

        return limited

    def _exchange_response(
        self, path: str, query: list[tuple[str, str]], *, as_page: bool = False
    ) -> Response:
        """The reply that carries the session cookie and drops the launch value.

        A program (tests, curl) gets a 303 redirect. A browser gets a small page that moves on
        by itself (meta refresh). The cookie is ``SameSite=Strict``: a redirect chain that
        started on a ``file://`` page (the system-browser fallback) counts as cross-site, so a
        plain 303 would reach ``/`` without the cookie and end on the "launch needed" page.
        The move from this page to ``/`` starts on our own origin, so the cookie goes along.
        """
        rest = [(k, v) for k, v in query if k != LAUNCH_PARAM]
        # A single leading slash keeps the redirect on this origin.
        location = "/" + quote(path.lstrip("/"))
        if rest:
            location += "?" + urlencode(rest)
        response: Response
        if as_page:
            response = HTMLResponse(
                '<!doctype html><html lang="en"><head><meta charset="utf-8">'
                f'<meta http-equiv="refresh" content="0;url={html.escape(location, quote=True)}">'
                "<title>sunReeview</title></head><body></body></html>\n"
            )
        else:
            response = Response(status_code=303, headers={"Location": location})
        response.set_cookie(
            self.policy.cookie_name,
            self.policy.tokens.session_cookie_value(),
            httponly=True,
            samesite="strict",
            path="/",
        )
        return response

    async def _reject(
        self, scope: Scope, receive: Receive, send: Send, status: int, reason: str
    ) -> None:
        # Only the method, the path and the reason are logged: never the query or a header.
        self.policy.logger.warning(
            "rejected %s %s: %s (%d)", scope["method"], ascii(scope["path"]), reason, status
        )
        response: Response
        if reason in LAUNCH_NEEDED_REASONS and _is_page_navigation(scope, Headers(scope=scope)):
            response = HTMLResponse(_launch_needed_html(), status_code=status)
        else:
            response = error_response(reason, status)
        await response(scope, receive, send)

    @staticmethod
    def _with_default_headers(send: Send) -> Send:
        async def wrapped(message: MutableMapping[str, Any]) -> None:
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                headers.setdefault("Content-Security-Policy", APP_CSP)
                headers.setdefault("X-Content-Type-Options", "nosniff")
                headers.setdefault("Referrer-Policy", "no-referrer")
                headers.setdefault("Cache-Control", "no-store")
            await send(message)  # type: ignore[arg-type]

        return wrapped
