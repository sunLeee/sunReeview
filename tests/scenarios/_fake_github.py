"""A fake GitHub on 127.0.0.1 for scenario tests (standard library only).

Public entry point::

    base_url, state, stop = start_fake_github()

``base_url`` is ``http://127.0.0.1:<port>`` and serves both the api.github.com paths and the
github.com login paths. ``state`` is a ``FakeGitHubState`` (see below). ``stop()`` shuts the
server down and removes the temporary key directory.

Endpoints:

* ``POST /login/device/code``           form: client_id
* ``POST /login/oauth/access_token``    form: client_id, grant_type (device_code or refresh_token)
* ``GET  /user``                        Bearer user token
* ``POST /applications/{client_id}/token``  Basic client_id:secret, JSON {"access_token"}
* ``POST /app/installations/{id}/access_tokens``  Bearer app JWT (RS256, checked with openssl)

Failure switches: ``state.fail[endpoint] = "500" | "429" | "403rl"``, where endpoint is one of
``device_code``, ``access_token``, ``user``, ``token_check``, ``installation_token`` or ``*``
for all. ``state.retry_after_s`` is sent with 429. Clear a switch with ``state.fail.pop(...)``.
Token expiry: ``state.expire_token(token)``. All of this is ASSUMPTION(S7, S9, S10, S11) data:
the shapes follow docs/spike/github-contract.md and are not checked against real GitHub.
"""

from __future__ import annotations

import base64
import json
import secrets
import subprocess
import tempfile
import threading
import time
import urllib.parse
from dataclasses import dataclass, field
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

DEVICE_GRANT = "urn:ietf:params:oauth:grant-type:device_code"


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


@dataclass
class _Token:
    user_id: int
    app_client_id: str
    refresh: str | None = None
    expired: bool = False


@dataclass
class _Device:
    user_code: str
    approved_user: int | None = None
    denied: bool = False
    expired: bool = False


@dataclass
class FakeGitHubState:
    """Everything a test may read or change while the server runs."""

    client_id: str = "Iv1.fakeclientid0001"
    client_secret: str = "fake-client-secret-0001"
    client_secret_file: Path | None = None
    app_id: int = 4242
    installation_id: int = 777
    private_key_path: Path | None = None  # RSA private key (PEM) of the fake app
    public_key_path: Path | None = None
    interval_s: int = 5
    retry_after_s: int = 7
    installation_token_ttl_s: int = 3600
    fail: dict[str, str] = field(default_factory=dict)
    users: dict[int, str] = field(default_factory=dict)  # id -> login
    tokens: dict[str, _Token] = field(default_factory=dict)
    refresh_tokens: dict[str, str] = field(default_factory=dict)  # refresh -> access
    used_refresh: set[str] = field(default_factory=set)
    devices: dict[str, _Device] = field(default_factory=dict)  # device_code -> device
    installation_tokens: list[str] = field(default_factory=list)
    jwts_seen: list[dict] = field(default_factory=list)  # decoded JWT claims
    requests: list[tuple[str, str]] = field(default_factory=list)  # (method, endpoint name)
    lock: threading.Lock = field(default_factory=threading.Lock)

    # --- test helpers -------------------------------------------------------------
    def add_user(self, user_id: int, login: str) -> None:
        self.users[user_id] = login

    def issue_user_token(
        self, user_id: int, *, app_client_id: str | None = None, prefix: str = "ghu_"
    ) -> str:
        """Make a user token directly. A different ``app_client_id`` models another app."""
        token = prefix + secrets.token_hex(16)
        with self.lock:
            self.tokens[token] = _Token(user_id, app_client_id or self.client_id)
        return token

    def expire_token(self, token: str) -> None:
        with self.lock:
            self.tokens[token].expired = True

    def approve_device(self, user_code: str, user_id: int) -> None:
        with self.lock:
            for dev in self.devices.values():
                if dev.user_code == user_code:
                    dev.approved_user = user_id

    def deny_device(self, user_code: str) -> None:
        with self.lock:
            for dev in self.devices.values():
                if dev.user_code == user_code:
                    dev.denied = True

    def expire_devices(self) -> None:
        with self.lock:
            for dev in self.devices.values():
                dev.expired = True

    def count(self, endpoint: str) -> int:
        return sum(1 for _m, name in self.requests if name == endpoint)


class _Handler(BaseHTTPRequestHandler):
    server_version = "FakeGitHub"
    state: FakeGitHubState

    def log_message(self, format, *args):  # noqa: A002 - silence the default stderr log
        pass

    # --- plumbing -----------------------------------------------------------------
    def _send(self, status: int, doc: dict, headers: dict[str, str] | None = None) -> None:
        raw = json.dumps(doc).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(raw)

    def _body(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _form(self) -> dict[str, str]:
        parsed = urllib.parse.parse_qs(self._body().decode(), keep_blank_values=True)
        return {k: v[0] for k, v in parsed.items()}

    def _bearer(self) -> str | None:
        auth = self.headers.get("Authorization", "")
        return auth[7:] if auth.startswith("Bearer ") else None

    def _fail(self, endpoint: str) -> bool:
        st = self.state
        mode = st.fail.get(endpoint) or st.fail.get("*")
        if mode == "500":
            self._send(500, {"message": "Server Error"})
        elif mode == "429":
            self._send(
                429,
                {"message": "rate limited"},
                {"Retry-After": str(st.retry_after_s)},
            )
        elif mode == "403rl":
            self._send(
                403,
                {"message": "secondary rate limit"},
                {"Retry-After": str(st.retry_after_s), "x-ratelimit-remaining": "0"},
            )
        else:
            return False
        return True

    def _begin(self, method: str, endpoint: str) -> bool:
        """Record the request; True when a failure switch already answered it."""
        self.state.requests.append((method, endpoint))
        return self._fail(endpoint)

    # --- routes -------------------------------------------------------------------
    def do_GET(self):  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path == "/user":
            self._user()
        else:
            self._send(404, {"message": "Not Found"})

    def do_POST(self):  # noqa: N802
        path = urllib.parse.urlsplit(self.path).path
        if path == "/login/device/code":
            self._device_code()
        elif path == "/login/oauth/access_token":
            self._access_token()
        elif path == f"/applications/{self.state.client_id}/token":
            self._token_check()
        elif path.startswith("/app/installations/") and path.endswith("/access_tokens"):
            self._installation_token(path.split("/")[3])
        else:
            self._send(404, {"message": "Not Found"})

    def _user(self) -> None:
        if self._begin("GET", "user"):
            return
        st = self.state
        info = st.tokens.get(self._bearer() or "")
        if info is None or info.expired or info.user_id not in st.users:
            self._send(401, {"message": "Bad credentials"})
            return
        self._send(200, {"id": info.user_id, "login": st.users[info.user_id]})

    def _device_code(self) -> None:
        form = self._form()
        if self._begin("POST", "device_code"):
            return
        st = self.state
        if form.get("client_id") != st.client_id:
            self._send(200, {"error": "incorrect_client_credentials"})
            return
        device_code = secrets.token_hex(20)
        user_code = f"{secrets.token_hex(2).upper()}-{secrets.token_hex(2).upper()}"
        with st.lock:
            st.devices[device_code] = _Device(user_code)
        self._send(
            200,
            {
                "device_code": device_code,
                "user_code": user_code,
                "verification_uri": "https://github.example/login/device",
                "expires_in": 900,
                "interval": st.interval_s,
            },
        )

    def _access_token(self) -> None:
        form = self._form()
        if self._begin("POST", "access_token"):
            return
        st = self.state
        grant = form.get("grant_type")
        if form.get("client_id") != st.client_id:
            self._send(200, {"error": "incorrect_client_credentials"})
        elif grant == DEVICE_GRANT:
            self._device_grant(form.get("device_code", ""))
        elif grant == "refresh_token":
            self._refresh_grant(form.get("refresh_token", ""))
        else:
            self._send(200, {"error": "unsupported_grant_type"})

    def _new_pair(self, user_id: int) -> dict:
        st = self.state
        access = "ghu_" + secrets.token_hex(16)
        refresh = "ghr_" + secrets.token_hex(24)
        st.tokens[access] = _Token(user_id, st.client_id, refresh)
        st.refresh_tokens[refresh] = access
        return {
            "access_token": access,
            "expires_in": 28800,
            "refresh_token": refresh,
            "refresh_token_expires_in": 15811200,
            "token_type": "bearer",
            "scope": "",
        }

    def _device_grant(self, device_code: str) -> None:
        st = self.state
        with st.lock:
            dev = st.devices.get(device_code)
            if dev is None:
                self._send(200, {"error": "bad_verification_code"})
            elif dev.expired:
                self._send(200, {"error": "expired_token"})
            elif dev.denied:
                self._send(200, {"error": "access_denied"})
            elif dev.approved_user is None:
                self._send(200, {"error": "authorization_pending"})
            else:
                self._send(200, self._new_pair(dev.approved_user))

    def _refresh_grant(self, refresh: str) -> None:
        st = self.state
        with st.lock:
            access = st.refresh_tokens.get(refresh)
            if access is None or refresh in st.used_refresh:
                self._send(200, {"error": "bad_refresh_token"})
                return
            # Rotation: the old refresh token works once.
            st.used_refresh.add(refresh)
            self._send(200, self._new_pair(st.tokens[access].user_id))

    def _token_check(self) -> None:
        raw = self._body()
        if self._begin("POST", "token_check"):
            return
        st = self.state
        expected = base64.b64encode(f"{st.client_id}:{st.client_secret}".encode()).decode()
        if self.headers.get("Authorization") != f"Basic {expected}":
            self._send(401, {"message": "Bad credentials"})
            return
        try:
            token = json.loads(raw).get("access_token", "")
        except (ValueError, AttributeError):
            self._send(422, {"message": "Validation Failed"})
            return
        info = st.tokens.get(token)
        if info is None or info.app_client_id != st.client_id or info.expired:
            self._send(404, {"message": "Not Found"})
            return
        self._send(
            200,
            {
                "id": 1,
                "token": token,
                "app": {"client_id": st.client_id, "name": "fake app"},
                "user": {"id": info.user_id, "login": st.users.get(info.user_id, "?")},
            },
        )

    def _verify_jwt(self, jwt: str) -> dict | None:
        st = self.state
        parts = jwt.split(".")
        if len(parts) != 3 or st.public_key_path is None:
            return None
        try:
            header = json.loads(_b64url_decode(parts[0]))
            claims = json.loads(_b64url_decode(parts[1]))
            signature = _b64url_decode(parts[2])
        except ValueError:
            return None
        if header.get("alg") != "RS256" or not isinstance(claims, dict):
            return None
        with tempfile.TemporaryDirectory() as tmp:
            sig_path = Path(tmp) / "sig"
            sig_path.write_bytes(signature)
            proc = subprocess.run(
                [
                    "openssl",
                    "dgst",
                    "-sha256",
                    "-verify",
                    str(st.public_key_path),
                    "-signature",
                    str(sig_path),
                ],
                input=f"{parts[0]}.{parts[1]}".encode(),
                capture_output=True,
                check=False,
            )
        if proc.returncode != 0:
            return None
        iat, exp = claims.get("iat"), claims.get("exp")
        if not isinstance(iat, int) or not isinstance(exp, int) or not iat < exp <= iat + 600:
            return None
        return claims

    def _installation_token(self, installation_id: str) -> None:
        self._body()
        if self._begin("POST", "installation_token"):
            return
        st = self.state
        claims = self._verify_jwt(self._bearer() or "")
        if claims is None or str(claims.get("iss")) not in (str(st.app_id), st.client_id):
            self._send(401, {"message": "A JSON web token could not be decoded"})
            return
        st.jwts_seen.append(claims)
        if installation_id != str(st.installation_id):
            self._send(404, {"message": "Not Found"})
            return
        # ASSUMPTION(S11): the new token form is ghs_<app id>_<long opaque part>.
        token = f"ghs_{st.app_id}_" + secrets.token_urlsafe(120)
        st.installation_tokens.append(token)
        expires = datetime.fromtimestamp(time.time() + st.installation_token_ttl_s, UTC)
        self._send(
            201,
            {
                "token": token,
                "expires_at": expires.strftime("%Y-%m-%dT%H:%M:%SZ"),
                "permissions": {"contents": "write", "metadata": "read"},
                "repository_selection": "selected",
            },
        )


def start_fake_github(*, with_keys: bool = True):
    """Start the fake and return ``(base_url, state, stop)``."""
    state = FakeGitHubState()
    workdir = Path(tempfile.mkdtemp(prefix="fake-github-"))
    state.client_secret_file = workdir / "client_secret.txt"
    state.client_secret_file.write_text(state.client_secret + "\n", encoding="utf-8")
    if with_keys:
        key = workdir / "app-key.pem"
        pub = workdir / "app-key.pub.pem"
        subprocess.run(
            ["openssl", "genrsa", "-out", str(key), "2048"], check=True, capture_output=True
        )
        subprocess.run(
            ["openssl", "rsa", "-in", str(key), "-pubout", "-out", str(pub)],
            check=True,
            capture_output=True,
        )
        state.private_key_path, state.public_key_path = key, pub

    handler = type("_BoundHandler", (_Handler,), {"state": state})
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    def stop() -> None:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
        for path in workdir.iterdir():
            path.unlink()
        workdir.rmdir()

    return f"http://127.0.0.1:{server.server_address[1]}", state, stop
