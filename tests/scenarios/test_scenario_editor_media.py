"""Scenarios of the editor's image upload: ``POST /api/media`` with the real local backend."""

from __future__ import annotations

import hashlib
from pathlib import Path

from _local_helpers import TZ, Clock
from starlette.testclient import TestClient

from sunreeview.app.local_backend import LocalBackend
from sunreeview.web.app import create_app
from sunreeview.web.media_api import MAX_MEDIA_BYTES

PORT = 49154
ORIGIN = f"http://127.0.0.1:{PORT}"
RAW = {"Origin": ORIGIN, "Content-Type": "application/octet-stream"}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32


def _signed_in(app, client: TestClient) -> None:
    launch = app.state.policy.tokens.launch_value
    assert client.get(f"/?launch={launch}", follow_redirects=False).status_code == 303


def test_a_teacher_pastes_an_image_and_a_card_can_show_it(tmp_path: Path) -> None:
    backend = LocalBackend(tmp_path / "data", now=Clock(), tz_offset_minutes=TZ)
    app = create_app(port=PORT, backend=backend)
    with TestClient(app, base_url=ORIGIN) as client:
        _signed_in(app, client)
        first = client.post("/api/media", params={"name": "My Photo.PNG"}, content=PNG, headers=RAW)
        assert first.status_code == 200, first.text
        name = first.json()["name"]
        assert name == hashlib.sha1(PNG).hexdigest() + ".png"
        # The same content under another file name gives the same stored name.
        again = client.post("/api/media", params={"name": "other.png"}, content=PNG, headers=RAW)
        assert again.json() == {"name": name}
        # No file name at all is fine: the name comes from the content.
        assert client.post("/api/media", content=PNG, headers=RAW).json() == {"name": name}
        served = client.get(f"/media/{name}")
        assert served.status_code == 200 and served.content == PNG
        assert "sandbox" in served.headers["content-security-policy"]
        # JPEG is accepted, and "jpeg" is the same kind as "jpg".
        jpeg = b"\xff\xd8\xff\xe0" + b"\x00" * 16
        up = client.post("/api/media", params={"name": "a.jpeg"}, content=jpeg, headers=RAW)
        assert up.json()["name"].endswith(".jpg")
    backend.close()


def test_hostile_uploads_are_refused_and_nothing_is_written(tmp_path: Path) -> None:
    backend = LocalBackend(tmp_path / "data", now=Clock(), tz_offset_minutes=TZ)
    app = create_app(port=PORT, backend=backend)
    html = b"<html><script>alert(1)</script></html>"
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>'
    cases = [
        ({"name": "../../evil.png"}, PNG, 400),  # folder part in the name
        ({"name": "..\\evil.png"}, PNG, 400),
        ({"name": "a\x00.png"}, PNG, 400),
        ({"name": "x.svg"}, svg, 415),  # extension not allowed
        ({"name": "x.html"}, html, 415),
        ({"name": "x.png"}, html, 415),  # extension lies, magic bytes say no
        ({"name": "x.png"}, b"GIF89a" + b"\x00" * 10, 415),  # extension and content differ
        ({}, svg, 415),
        ({}, b"", 400),
        ({"name": "x.png", "extra": "1"}, PNG, 400),
    ]
    with TestClient(app, base_url=ORIGIN) as client:
        _signed_in(app, client)
        for params, body, status in cases:
            got = client.post("/api/media", params=params, content=body, headers=RAW)
            assert got.status_code == status, (params, got.status_code, got.text)
        too_big = PNG + b"\x00" * MAX_MEDIA_BYTES
        big = client.post("/api/media", content=too_big, headers=RAW)
        assert big.status_code == 413
        # JSON is not an upload, and another origin cannot upload.
        wrong_type = {"Origin": ORIGIN, "Content-Type": "application/json"}
        assert client.post("/api/media", content=PNG, headers=wrong_type).status_code == 415
        foreign = {"Origin": "http://evil.example", "Content-Type": "application/octet-stream"}
        assert client.post("/api/media", content=PNG, headers=foreign).status_code == 403
    assert list(backend.store.media_root.glob("*")) == []
    backend.close()
    # A backend without add_media answers 501.
    bare = create_app(port=PORT)
    with TestClient(bare, base_url=ORIGIN) as client:
        _signed_in(bare, client)
        assert client.post("/api/media", content=PNG, headers=RAW).status_code == 501
