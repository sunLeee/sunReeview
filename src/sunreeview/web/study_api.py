"""JSON routes of the study screen, the card frames and the static UI files.

The routes are thin wrappers around ``StudyBackend`` (``docs/spec/impl-interfaces.md``
section 5). Rules that hold for every route here:

* A backend call runs in a worker thread, one at a time (one lock), as the backend contract
  says. The event loop never waits on the collection.
* A ``BackendError`` becomes ``{"error", "message", "detail"}`` with its own status. Any other
  exception becomes a fixed 500 sentence; its text and traceback only go to the log.
* Card HTML never reaches the main page. Each card gets two *frame documents* (question and
  answer) that the page shows in ``<iframe sandbox="allow-scripts">``. A frame is served with
  ``CARD_CSP`` (no network, opaque origin) and holds the card CSS and a tiny script that
  reports the content height to the parent.
* Responses carry no file path of this machine.
"""

from __future__ import annotations

import json
import mimetypes
import re
import secrets
import shutil
import tempfile
import threading
from collections import OrderedDict
from collections.abc import Awaitable, Callable
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import quote

from starlette.concurrency import run_in_threadpool
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from sunreeview.ids import is_card_key
from sunreeview.sched.types import Rating
from sunreeview.web._guard import backend_error_response, guarded, json_error
from sunreeview.web.backend import (
    MS_MAX,
    BackendError,
    BadRequestError,
    NotFoundError,
    StudyBackend,
    StudyState,
)
from sunreeview.web.paths import UnsafePathError, ensure_safe_path
from sunreeview.web.security import (
    CARD_ASSET_PREFIX,
    CARD_CSP,
    MEDIA_CSP,
    card_csp_with_assets,
    error_response,
)

STATIC_DIR = Path(__file__).parent / "static"
UPLOAD_PATH = "/api/import/upload"
DEFAULT_MAX_UPLOAD_BYTES = 200 * 1024 * 1024
IMPORT_PATH_MAX = 4096
CARD_TOKEN_MAX = 128
FRAME_CACHE_SIZE = 64
UPLOAD_NAME_MAX = 100

_STATIC_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".svg": "image/svg+xml",
    ".woff2": "font/woff2",
}
# What /card/assets/ serves (see security.CARD_ASSET_PREFIX): KaTeX files and the math script.
_CARD_ASSET_ROOTS = ("katex/", "mathrender.js")
_CARD_ASSET_TYPES = {k: v for k, v in _STATIC_TYPES.items() if k in (".js", ".css", ".woff2")}
# A card side that may hold math gets the KaTeX files; other cards load nothing extra.
_MATH_MARKERS = re.compile(r"\\[(\[]|\$\$|\\begin\{")
_ASSET_BASE = CARD_ASSET_PREFIX
_MATH_HEAD = (
    f'<link rel="stylesheet" href="{_ASSET_BASE}katex/katex.min.css">'
    f'<script src="{_ASSET_BASE}katex/katex.min.js"></script>'
    f'<script src="{_ASSET_BASE}katex/contrib/auto-render.min.js"></script>'
    f'<script src="{_ASSET_BASE}katex/contrib/mhchem.min.js"></script>'
    f'<script src="{_ASSET_BASE}mathrender.js"></script>'
)
_MATH_SCRIPT = (
    "<script>if (window.SrMath) { window.SrMath.render(document.getElementById('sr-card')); }"
    "</script>"
)
# Files a card frame may fetch from the media folder. Images (no SVG: it can carry script) and
# audio, both of which a browser only plays or draws and never runs.
_FRAME_MEDIA_TYPES = {
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".gif": "image/gif",
    ".webp": "image/webp",
    ".mp3": "audio/mpeg",
    ".ogg": "audio/ogg",
    ".oga": "audio/ogg",
    ".opus": "audio/ogg",
    ".wav": "audio/wav",
    ".m4a": "audio/mp4",
    ".flac": "audio/flac",
}
_FRAME_MEDIA_SRC = re.compile(r"""(<(?:img|audio)\b[^>]*?\bsrc=["'])/media/""", re.IGNORECASE)
_UNSAFE_NAME_CHARS = re.compile(r"[^\w.\- ]")

# Base style of a card frame. The card CSS comes after it and wins. The page behind the frame
# stays visible: color-scheme matches the app, so the canvas is transparent.
_FRAME_BASE_CSS = (
    "html,body{margin:0;padding:0}"
    "html{color-scheme:light}html.night_mode{color-scheme:dark}"
    "body{font-family:system-ui,-apple-system,'Segoe UI',Roboto,'Apple SD Gothic Neo',"
    "'Malgun Gothic','Noto Sans KR',sans-serif;"
    "font-size:clamp(20px,16px + 1.2vw,26px);line-height:1.6;text-align:center;color:#1f2937}"
    # Two classes beat a notetype's plain ".card{color:black;background-color:white}".
    "body.nightMode,body.nightMode.card{color:#e5e7eb;background-color:#181b24}"
    "#sr-card{display:flow-root;max-width:34em;margin:0 auto;padding:24px 20px;"
    "overflow-wrap:anywhere;word-break:keep-all;text-wrap:pretty}"
    "hr#answer{border:0;border-top:1px solid rgba(128,128,128,.4);margin:18px 0}"
    "img{max-width:100%;height:auto}"
    # The typed-answer diff (the class names are Anki's). Dark text on a light mark in both themes.
    ".typeGood,.typeBad,.typeMissed{color:#1f2937;white-space:pre-wrap}"
    ".typeGood{background:#a7f3d0}.typeBad{background:#fecaca}.typeMissed{background:#d1d5db}"
    "#typeans{font-family:inherit;font-size:inherit}"
    ".cloze{font-weight:bold;color:#2563eb}"
    ".nightMode .cloze{color:#60a5fa}"
)
# Reports the content height to the page and follows messages from the page. It checks that a
# message comes from the parent window. No secret is in it.
#
# Type-in-the-answer: the question side has ``input#typeans`` and ``code#typeans`` holds the
# expected text on the answer side. The page loads the answer into the same iframe, and a frame
# keeps its ``window.name`` across that, so the question side leaves the typed text there and the
# answer side reads it and draws a character diff. The page needs no code for this. On Enter
# (not during an IME composition) the question side posts {type: "sunreeview-card-typed"} to the
# page, which may use it to show the answer. It also posts {type: "sunreeview-card-input",
# active: bool} when the input gains or loses focus, so the page can leave the focus in the
# frame. Before it takes the focus it posts {type: "sunreeview-card-typein"}, so the page knows
# a typed answer is coming and does not pull the focus back while the first "active" message is
# still on its way. The page may also send {type: "sunreeview-focus-input"} to put the focus
# back into the input (after its frame loaded, or after the page stole the focus). Typed text
# only ever enters the document with textContent, never as markup, and is cut to MAX_TYPED.
_FRAME_SCRIPT = """(function () {
  var box = document.getElementById("sr-card");
  var MAX_TYPED = 1000;
  var MAX_CELLS = 250000;
  var TYPED_PREFIX = "sunreeview-typed:";
  function report() {
    var h = Math.ceil(box.getBoundingClientRect().height);
    parent.postMessage({type: "sunreeview-card-height", height: h}, "*");
  }
  function chars(text) { return Array.from(String(text).normalize("NFC")); }
  // Longest common subsequence of two arrays of characters: which positions of each are kept.
  function common(a, b) {
    var n = a.length, m = b.length, w = m + 1, i, j;
    var t = new Uint16Array((n + 1) * w);
    for (i = n - 1; i >= 0; i--) {
      for (j = m - 1; j >= 0; j--) {
        t[i * w + j] = a[i] === b[j] ? t[(i + 1) * w + j + 1] + 1
          : Math.max(t[(i + 1) * w + j], t[i * w + j + 1]);
      }
    }
    var inA = new Array(n).fill(false), inB = new Array(m).fill(false);
    i = 0; j = 0;
    while (i < n && j < m) {
      if (a[i] === b[j]) { inA[i] = true; inB[j] = true; i++; j++; }
      else if (t[(i + 1) * w + j] >= t[i * w + j + 1]) { i++; }
      else { j++; }
    }
    return [inA, inB];
  }
  function mark(row, list, kept, otherClass) {
    list.forEach(function (c, k) {
      var span = document.createElement("span");
      span.className = kept && kept[k] ? "typeGood" : otherClass;
      span.textContent = c;
      row.appendChild(span);
    });
  }
  function showDiff(target, typedText) {
    var expected = chars(target.textContent), typed = chars(typedText.slice(0, MAX_TYPED));
    target.textContent = "";
    var first = document.createElement("div"), second = document.createElement("div");
    if (typed.join("") === expected.join("") || typed.length === 0) {
      var same = typed.length > 0;
      mark(first, expected, expected.map(function () { return same; }), "typeMissed");
      target.appendChild(first);
      return;
    }
    var kept = expected.length * typed.length <= MAX_CELLS ? common(typed, expected) : null;
    var arrow = document.createElement("div");
    arrow.textContent = "\u2193";
    mark(first, typed, kept && kept[0], "typeBad");
    mark(second, expected, kept && kept[1], "typeMissed");
    target.appendChild(first);
    target.appendChild(arrow);
    target.appendChild(second);
  }
  var shown = document.querySelector("code#typeans");
  var input = shown ? null : document.querySelector("input#typeans");
  if (input) {
    window.name = "";
    input.maxLength = MAX_TYPED;
    input.addEventListener("input", function () { window.name = TYPED_PREFIX + input.value; });
    input.addEventListener("keydown", function (event) {
      // Enter during an IME composition (Korean, Japanese) only commits the syllable.
      if (event.key !== "Enter" || event.isComposing || event.keyCode === 229) { return; }
      event.preventDefault();
      parent.postMessage({type: "sunreeview-card-typed"}, "*");
    });
    function active(on) { parent.postMessage({type: "sunreeview-card-input", active: on}, "*"); }
    input.addEventListener("focus", function () { active(true); });
    input.addEventListener("blur", function () { active(false); });
    window.addEventListener("pagehide", function () { active(false); });
    parent.postMessage({type: "sunreeview-card-typein"}, "*");
    input.focus({preventScroll: true});
    active(true);
  } else if (shown) {
    var saved = window.name;
    window.name = "";
    showDiff(shown, saved.indexOf(TYPED_PREFIX) === 0 ? saved.slice(TYPED_PREFIX.length) : "");
  }
  window.addEventListener("message", function (event) {
    var data = event.data || {};
    if (event.source !== parent) { return; }
    if (data.type === "sunreeview-focus-input") {
      if (input) { input.focus({preventScroll: true}); }
      return;
    }
    if (data.type !== "sunreeview-theme") { return; }
    var dark = data.dark === true;
    document.documentElement.classList.toggle("night_mode", dark);
    document.body.classList.toggle("nightMode", dark);
    document.body.classList.toggle("night_mode", dark);
  });
  window.addEventListener("load", report);
  if (typeof ResizeObserver === "function") { new ResizeObserver(report).observe(box); }
  report();
})();"""


def build_frame_document(inner_html: str, css: str, *, dark: bool = False) -> str:
    """One card side as a full HTML document. ``css`` is the card style, ``inner_html`` the
    rendered side. Both are untrusted: the document is served with ``CARD_CSP``."""
    night = " nightMode night_mode" if dark else ""
    root = ' class="night_mode"' if dark else ""
    css_text = css.replace("</style", "<\\/style")
    math = has_math(inner_html)
    return (
        f'<!doctype html><html lang="en"{root}><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f"{_MATH_HEAD if math else ''}"
        f"<style>{_FRAME_BASE_CSS}</style><style>{css_text}</style></head>"
        f'<body class="card{night}"><div id="sr-card">{inner_html}</div>'
        f"{_MATH_SCRIPT if math else ''}<script>{_FRAME_SCRIPT}</script></body></html>"
    )


def has_math(inner_html: str) -> bool:
    """True if the rendered side holds a math delimiter, so the frame needs the KaTeX files."""
    return _MATH_MARKERS.search(inner_html) is not None


def clean_upload_name(raw: str) -> str:
    """A safe file name for an uploaded file: no folders, no leading dots, limited length."""
    name = raw.replace("\\", "/").rsplit("/", 1)[-1]
    name = _UNSAFE_NAME_CHARS.sub("_", name).strip(". ")
    if len(name) > UPLOAD_NAME_MAX:
        stem, dot, ext = name.rpartition(".")
        keep = UPLOAD_NAME_MAX - len(ext) - 1 if dot and len(ext) < 16 else UPLOAD_NAME_MAX
        name = (stem[:keep] + "." + ext) if dot and len(ext) < 16 else name[:UPLOAD_NAME_MAX]
    return name or "upload"


def _is_json_type(request: Request) -> bool:
    return request.headers.get("content-type", "").split(";")[0].strip().lower() == (
        "application/json"
    )


def _backend_error(exc: Exception) -> Response | None:
    return backend_error_response(exc) if isinstance(exc, BackendError) else None


class StudyApi:
    """The routes of the study screen for one backend (or none: every API call is 503)."""

    def __init__(
        self,
        backend: StudyBackend | None,
        *,
        logger,
        max_upload_bytes: int = DEFAULT_MAX_UPLOAD_BYTES,
    ) -> None:
        self.backend = backend
        self.max_upload_bytes = max_upload_bytes
        self._logger = logger
        self._lock = threading.Lock()
        self._frames: OrderedDict[str, tuple[str, str]] = OrderedDict()
        self._frames_lock = threading.Lock()

    # ----- plumbing -------------------------------------------------------------------

    def routes(self) -> list[Route]:
        routes = [
            Route("/", self._index, methods=["GET"]),
            Route("/static/{path:path}", self._static, methods=["GET"]),
            Route("/card/frame/{frame_id}", self._frame, methods=["GET"]),
            Route("/card/frame/{frame_id}/media/{name}", self._frame_media, methods=["GET"]),
            Route(CARD_ASSET_PREFIX + "{path:path}", self._card_asset, methods=["GET"]),
            Route("/api/decks", self._guard(self._decks), methods=["GET"]),
            Route("/api/study/next", self._guard(self._next), methods=["GET"]),
            Route("/api/study/answer", self._guard(self._answer), methods=["POST"]),
            Route("/api/import", self._guard(self._import_path), methods=["POST"]),
            Route(UPLOAD_PATH, self._guard(self._import_upload), methods=["POST"]),
        ]
        if self.backend is not None:
            routes += [
                Route("/api/media/{name:path}", self._guard(self._media), methods=["GET"]),
                Route("/media/{name:path}", self._guard(self._media), methods=["GET"]),
            ]
        return routes

    def _guard(
        self, handler: Callable[[Request, StudyBackend], Awaitable[Response]]
    ) -> Callable[[Request], Awaitable[Response]]:
        async def wrapped(request: Request) -> Response:
            backend = self.backend
            if backend is None:
                return json_error(
                    "backend_unavailable", "No collection is open in this app yet.", 503
                )
            return await guarded(
                lambda: handler(request, backend),
                logger=self._logger,
                route="study",
                path=request.url.path,
                known=_backend_error,
            )

        return wrapped

    async def _call(self, func: Callable[..., Any], *args: Any, **kwargs: Any) -> Any:
        """Run a backend method in a worker thread, one call at a time."""

        def locked() -> Any:
            with self._lock:
                return func(*args, **kwargs)

        return await run_in_threadpool(locked)

    # ----- pages and static files -----------------------------------------------------

    async def _index(self, request: Request) -> Response:
        return FileResponse(STATIC_DIR / "index.html", media_type=_STATIC_TYPES[".html"])

    async def _static(self, request: Request) -> Response:
        try:
            target = ensure_safe_path(STATIC_DIR, request.path_params["path"])
        except UnsafePathError:
            return error_response("path_not_allowed", 403)
        media_type = _STATIC_TYPES.get(target.suffix.lower())
        if media_type is None or not target.is_file():
            return error_response("not_found", 404)
        return FileResponse(target, media_type=media_type)

    async def _frame(self, request: Request) -> Response:
        with self._frames_lock:
            parts = self._frames.get(request.path_params["frame_id"])
        if parts is None:
            return error_response("not_found", 404)
        dark = request.query_params.get("dark") == "1"
        frame_id = request.path_params["frame_id"]
        # A card frame has an opaque origin and sends no cookie, so its images and audio go
        # through the frame's own path (see _frame_media) instead of /media/.
        inner = _FRAME_MEDIA_SRC.sub(
            lambda m: f"{m.group(1)}/card/frame/{quote(frame_id)}/media/", parts[0]
        )
        document = build_frame_document(inner, parts[1], dark=dark)
        csp = CARD_CSP
        if has_math(parts[0]):
            # The Host header passed the allowlist check in the security middleware.
            csp = card_csp_with_assets(f"{request.url.scheme}://{request.headers['host']}")
        return HTMLResponse(document, headers={"Content-Security-Policy": csp})

    async def _frame_media(self, request: Request) -> Response:
        """An image or audio file of the media folder for a card frame. The frame id is the
        capability: it must be a live frame. Only the types of ``_FRAME_MEDIA_TYPES`` are served
        (never SVG or HTML). The file response answers range requests, which audio seeking uses."""
        with self._frames_lock:
            known = request.path_params["frame_id"] in self._frames
        name = request.path_params["name"]
        media_type = _FRAME_MEDIA_TYPES.get(PurePosixPath(name).suffix.lower())
        backend = self.backend
        if not known or backend is None or media_type is None or "\\" in name or "\x00" in name:
            return error_response("not_found", 404)
        try:
            found = await self._call(backend.media_path, name)
            target = ensure_safe_path(found.parent, found.name)
        except (NotFoundError, UnsafePathError, OSError):
            return error_response("not_found", 404)
        if not target.is_file():
            return error_response("not_found", 404)
        return FileResponse(
            target,
            media_type=media_type,
            headers={"Content-Security-Policy": MEDIA_CSP, "Cache-Control": "private, no-store"},
        )

    async def _card_asset(self, request: Request) -> Response:
        """KaTeX files and mathrender.js for card frames (no token, see security.py)."""
        path = request.path_params["path"]
        if not any(path == root or path.startswith(root) for root in _CARD_ASSET_ROOTS):
            return error_response("not_found", 404)
        try:
            target = ensure_safe_path(
                STATIC_DIR, path if path == "mathrender.js" else f"vendor/{path}"
            )
        except UnsafePathError:
            return error_response("path_not_allowed", 403)
        media_type = _CARD_ASSET_TYPES.get(target.suffix.lower())
        if media_type is None or not target.is_file():
            return error_response("not_found", 404)
        # Fonts are fetched in CORS mode by a document with an opaque origin ("null").
        return FileResponse(
            target,
            media_type=media_type,
            headers={
                "Access-Control-Allow-Origin": "*",
                "Cache-Control": "public, max-age=3600",
            },
        )

    def _store_frame(self, inner_html: str, css: str) -> str:
        frame_id = secrets.token_urlsafe(16)
        with self._frames_lock:
            self._frames[frame_id] = (inner_html, css)
            while len(self._frames) > FRAME_CACHE_SIZE:
                self._frames.popitem(last=False)
        return f"/card/frame/{quote(frame_id)}"

    def _state_body(self, state: StudyState) -> dict[str, Any]:
        """``StudyState.to_dict()`` plus the two frame URLs of the card."""
        body = state.to_dict()
        card = state.card
        if card is not None and body["card"] is not None:
            body["card"]["question_url"] = self._store_frame(card.question_html, card.css)
            body["card"]["answer_url"] = self._store_frame(card.answer_html, card.css)
        return body

    # ----- JSON routes ----------------------------------------------------------------

    async def _decks(self, request: Request, backend: StudyBackend) -> Response:
        _reject_query(request, set())
        decks = await self._call(backend.list_decks)
        return JSONResponse({"decks": [deck.to_dict() for deck in decks]})

    async def _next(self, request: Request, backend: StudyBackend) -> Response:
        _reject_query(request, {"deck"})
        decks = request.query_params.getlist("deck")
        if len(decks) > 1:
            raise BadRequestError("The deck parameter was sent twice.")
        deck_id = decks[0] if decks else None
        if deck_id is not None and not 0 < len(deck_id) <= 128:
            raise BadRequestError("The deck parameter is not valid.")
        state = await self._call(backend.next_card, deck_id)
        return JSONResponse(self._state_body(state))

    async def _answer(self, request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _require_keys(data, {"card_id", "rating", "ms", "card_token"})
        card_id, rating, ms, token = (
            data["card_id"],
            data["rating"],
            data["ms"],
            data["card_token"],
        )
        if not isinstance(card_id, str) or not is_card_key(card_id):
            raise BadRequestError("card_id is not a card key.")
        if type(rating) is not int or not 1 <= rating <= 4:
            raise BadRequestError("rating must be an integer from 1 to 4.")
        if type(ms) is not int or not 0 <= ms <= MS_MAX:
            raise BadRequestError(f"ms must be an integer from 0 to {MS_MAX}.")
        if not isinstance(token, str) or len(token) > CARD_TOKEN_MAX:
            raise BadRequestError("card_token must be a string of at most 128 characters.")
        outcome = await self._call(backend.answer, card_id, Rating(rating), ms=ms, card_token=token)
        body = outcome.to_dict()
        body["next"] = self._state_body(outcome.next)
        return JSONResponse(body)

    async def _import_path(self, request: Request, backend: StudyBackend) -> Response:
        data = await _read_json_object(request)
        _require_keys(data, {"path"})
        raw = data["path"]
        if not isinstance(raw, str) or not 0 < len(raw) <= IMPORT_PATH_MAX or "\x00" in raw:
            raise BadRequestError("path must be a string of 1 to 4096 characters.")
        if raw.lower().startswith("file:"):
            raise BadRequestError("path must be a plain absolute path, not a file URL.")
        path = Path(raw)
        if not path.is_absolute():
            raise BadRequestError("path must be absolute.")
        if not path.exists():
            raise NotFoundError("There is no file or folder at that path.")
        outcome = await self._call(backend.import_file, path)
        return JSONResponse(outcome.to_dict())

    async def _import_upload(self, request: Request, backend: StudyBackend) -> Response:
        """A raw file body (``application/octet-stream``) with its name in ``?name=``.

        The size cap is the one of ``SecurityPolicy.upload_limits``: the middleware refuses
        a larger ``Content-Length`` and cuts a chunked body that grows past it. The file goes
        to a private temporary folder that is removed in every case.
        """
        _reject_query(request, {"name"})
        media_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if media_type != "application/octet-stream":
            return json_error(
                "unsupported_media_type", "Send the file as application/octet-stream.", 415
            )
        name = clean_upload_name(request.query_params.get("name", ""))
        folder = Path(tempfile.mkdtemp(prefix="sunreeview-upload-"))
        try:
            target = folder / name
            size = 0
            with target.open("wb") as handle:
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > self.max_upload_bytes:  # belt and braces: the middleware cuts first
                        return error_response("body_too_large", 413)
                    handle.write(chunk)
            if size == 0:
                raise BadRequestError("The uploaded file is empty.")
            outcome = await self._call(backend.import_file, target)
            return JSONResponse(outcome.to_dict())
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    async def _media(self, request: Request, backend: StudyBackend) -> Response:
        name = request.path_params["name"]
        if not name or "/" in name or "\\" in name or "\x00" in name:
            return error_response("path_not_allowed", 403)
        try:
            found = await self._call(backend.media_path, name)
        except NotFoundError:
            return error_response("not_found", 404)
        try:
            target = ensure_safe_path(found.parent, found.name)
        except (UnsafePathError, OSError):
            self._logger.warning("rejected media path (unsafe)")
            return error_response("path_not_allowed", 403)
        if not target.is_file():
            return error_response("not_found", 404)
        media_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        return FileResponse(
            target, media_type=media_type, headers={"Content-Security-Policy": MEDIA_CSP}
        )


def _reject_query(request: Request, allowed: set[str]) -> None:
    unknown = set(request.query_params.keys()) - allowed
    if unknown:
        raise BadRequestError("The request has a parameter that this route does not know.")


def _require_keys(data: dict[str, Any], keys: set[str]) -> None:
    if set(data) != keys:
        raise BadRequestError(
            "The JSON body must have exactly these keys: " + ", ".join(sorted(keys))
        )


async def _read_json_object(request: Request) -> dict[str, Any]:
    if not _is_json_type(request):
        raise BadRequestError("Send the body as application/json.")
    raw = await request.body()
    try:
        data = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, ValueError, RecursionError) as exc:
        raise BadRequestError("The body is not valid JSON.") from exc
    if not isinstance(data, dict):
        raise BadRequestError("The JSON body must be an object.")
    return data
