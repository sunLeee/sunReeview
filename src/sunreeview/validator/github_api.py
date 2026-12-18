"""A small GitHub REST client for the Actions validator (standard library only).

The validator runs from a zipapp on a runner that has no other packages. All calls take the
``api_base`` they are given, so a test can point them at a local fake server. The token goes
only into the ``Authorization`` header. It never appears in an exception, a log line or a path.

ASSUMPTION(S8): the shapes of the answers follow the public GitHub REST documentation. They
were not checked against a live GitHub in this lane.
"""

from __future__ import annotations

import base64
import json
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

PER_PAGE = 100
MAX_PAGES = 50
USER_AGENT = "sunreeview-validator"


class GitHubError(RuntimeError):
    """A request failed. ``status`` is 0 for a network error. The text holds no token."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(f"GitHub {status}: {message}")
        self.status = status
        self.message = message


class GitHubAPI:
    def __init__(self, api_base: str, token: str, *, timeout: float = 30.0) -> None:
        self.api_base = api_base.rstrip("/")
        self._token = token
        self.timeout = timeout

    def request(
        self, method: str, path: str, body: Any = None, *, ok: tuple[int, ...] = ()
    ) -> tuple[int, Any]:
        """Send one request. Returns ``(status, decoded JSON or None)``.

        Statuses listed in ``ok`` are returned instead of raised (for 404, 405, 409, 422).
        """
        data = None if body is None else json.dumps(body).encode("utf-8")
        req = urllib.request.Request(self.api_base + path, data=data, method=method)
        req.add_header("Accept", "application/vnd.github+json")
        req.add_header("X-GitHub-Api-Version", "2022-11-28")
        req.add_header("User-Agent", USER_AGENT)
        req.add_header("Authorization", f"Bearer {self._token}")
        if data is not None:
            req.add_header("Content-Type", "application/json")
        status, raw = self._send(req)
        payload: Any = None
        if raw:
            try:
                payload = json.loads(raw.decode("utf-8"))
            except (ValueError, UnicodeDecodeError):
                payload = None
        if status >= 400 and status not in ok:
            message = payload.get("message") if isinstance(payload, dict) else None
            raise GitHubError(status, str(message or "request failed")[:200])
        return status, payload

    def _send(self, req: urllib.request.Request) -> tuple[int, bytes]:
        try:
            with urllib.request.urlopen(req, timeout=self.timeout) as resp:  # noqa: S310
                return int(resp.status), resp.read()
        except urllib.error.HTTPError as exc:
            return int(exc.code), exc.read()
        except (urllib.error.URLError, OSError, TimeoutError) as exc:
            reason = getattr(exc, "reason", exc)
            raise GitHubError(0, f"network error: {type(reason).__name__}") from None

    def get(self, path: str, *, ok: tuple[int, ...] = ()) -> tuple[int, Any]:
        return self.request("GET", path, ok=ok)

    def pages(self, path: str) -> list[Any]:
        """All items of a list endpoint (``per_page=100``, page by page)."""
        sep = "&" if "?" in path else "?"
        items: list[Any] = []
        for page in range(1, MAX_PAGES + 1):
            _, chunk = self.get(f"{path}{sep}per_page={PER_PAGE}&page={page}")
            if not isinstance(chunk, list):
                raise GitHubError(0, "a list was expected")
            items.extend(chunk)
            if len(chunk) < PER_PAGE:
                break
        return items

    # -- contents ---------------------------------------------------------

    def read_file(self, repo: str, path: str, ref: str) -> tuple[str, bytes | None]:
        """Read one file. Returns ``(type, bytes)``; ``("missing", None)`` for a 404.

        ``type`` is the contents API type (``file``, ``symlink``, ``submodule``, ``dir``).
        ASSUMPTION(S8): files stay below the 1 MB limit of the base64 contents answer. Part
        files are capped at about 0.5 MB by 11.3.
        """
        q = urllib.parse.urlencode({"ref": ref})
        status, data = self.get(f"/repos/{repo}/contents/{_quote(path)}?{q}", ok=(404,))
        if status == 404:
            return "missing", None
        if not isinstance(data, dict):
            return "dir", None
        kind = str(data.get("type", ""))
        if kind != "file":
            return kind, None
        if data.get("encoding") != "base64" or not isinstance(data.get("content"), str):
            raise GitHubError(0, f"file {path} cannot be read through the contents API")
        try:
            return kind, base64.b64decode(data["content"])
        except ValueError:
            raise GitHubError(0, f"file {path} has bad base64") from None

    def put_file(
        self, repo: str, path: str, data: bytes, *, blob_sha: str, message: str, branch: str
    ) -> None:
        """Replace one file of ``branch`` with a commit. ``blob_sha`` is the blob it replaces.

        A 409 or 422 (the file changed meanwhile) raises ``GitHubError``: the sweep reports an
        error for that pull request and the next sweep reads the newer file.
        """
        body = {
            "message": message,
            "content": base64.b64encode(data).decode("ascii"),
            "sha": blob_sha,
            "branch": branch,
        }
        self.request("PUT", f"/repos/{repo}/contents/{_quote(path)}", body)

    def list_dir(self, repo: str, path: str, ref: str) -> list[dict[str, Any]] | None:
        """Entries of a folder (``name``, ``type``, ``size``), or ``None`` when it is missing."""
        q = urllib.parse.urlencode({"ref": ref})
        status, data = self.get(f"/repos/{repo}/contents/{_quote(path)}?{q}", ok=(404,))
        if status == 404 or not isinstance(data, list):
            return None
        return [e for e in data if isinstance(e, dict)]


def _quote(path: str) -> str:
    return urllib.parse.quote(path, safe="/")
