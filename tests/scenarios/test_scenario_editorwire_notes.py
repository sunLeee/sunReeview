"""Scenario lane 'editorwire': a teacher writes math and a picture in a note.

The real LocalBackend sits behind the real app. W1 follows one note from upload and save to the
card frames of the preview and the study screen. W2 checks that a bad upload, or a stored file
that is not an image, never reaches a card frame. W3 checks that the notes page loads the editor
and KaTeX without inline script or style.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from _notes_helpers import JSON, ORIGIN, add_note, notetype_id, open_backend, signed_in_client
from starlette.testclient import TestClient

from sunreeview.app.deckstore import ImportedMedia
from sunreeview.web.media_api import MAX_MEDIA_BYTES

RAW = {"Origin": ORIGIN, "Content-Type": "application/octet-stream"}
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 40
FRAME_IMG = re.compile(r'<img[^>]*src="(/card/frame/[^"]+/media/[^"]+)"')


def _anonymous(client: TestClient) -> TestClient:
    """A client of the same app without the session cookie, like the opaque-origin card iframe."""
    return TestClient(client.app, base_url=ORIGIN)


def test_w1_math_and_image_survive_save_and_reach_the_card_frames(tmp_path: Path) -> None:
    backend = open_backend(tmp_path)
    with signed_in_client(backend) as client:
        up = client.post("/api/media", params={"name": "diagram.png"}, content=PNG, headers=RAW)
        name = up.json()["name"]
        assert name == hashlib.sha1(PNG).hexdigest() + ".png"

        front = f'Solve \\(x^2 &lt; 4\\) and [$$]\\frac{{1}}{{2}}[/$$]<img src="{name}">'
        note = add_note(
            client, notetype_id(client, "Basic"), {"Front": front, "Back": "\\(\\ce{H2O}\\)"}
        )
        # The stored text is exactly what the editor sent: formulas keep their delimiters.
        again = client.get(f"/api/notes/{note['note_id']}").json()
        assert again["fields"]["Front"] == front
        assert again["notetype_kind"] == "standard"
        edited = front + " <b>more</b>"
        put = client.put(
            f"/api/notes/{note['note_id']}", json={"fields": {"Front": edited}}, headers=JSON
        )
        assert put.json()["fields"]["Front"] == edited

        # Preview and study screen use the same frame builder.
        preview = client.get(f"/api/notes/{note['note_id']}/preview?card=0").json()
        study = client.get("/api/study/next").json()["card"]
        for url in (preview["question_url"], study["question_url"]):
            frame = client.get(url)
            assert frame.status_code == 200
            body = frame.text
            assert (
                "/card/assets/katex/katex.min.css" in body and "/card/assets/mathrender.js" in body
            )
            assert "\\(x^2 &lt; 4\\)" in body and "\\[\\frac{1}{2}\\]" in body
            assert (
                "script-src 'unsafe-inline' http://127.0.0.1"
                in frame.headers["content-security-policy"]
            )
            # The picture goes through the frame's own path, not /media/.
            image_url = FRAME_IMG.search(body).group(1)
            assert 'src="/media/' not in body
            # The iframe has no cookie: the capability is the frame id in the path.
            seen = _anonymous(client).get(image_url)
            assert seen.status_code == 200 and seen.content == PNG
            assert seen.headers["content-type"] == "image/png"
            assert "sandbox" in seen.headers["content-security-policy"]
        # Nothing else became public: /media/, the frame and the notes need the cookie.
        anon = _anonymous(client)
        assert anon.get(f"/media/{name}").status_code == 401
        assert anon.get(preview["question_url"]).status_code == 401
        assert anon.get("/api/notes").status_code == 401
    backend.close()


def test_w2_bad_uploads_and_non_image_files_never_reach_a_card_frame(tmp_path: Path) -> None:
    backend = open_backend(tmp_path)
    svg = b'<svg xmlns="http://www.w3.org/2000/svg"><script>1</script></svg>'
    with signed_in_client(backend) as client:
        refused = [
            ({"name": "../evil.png"}, PNG, 400),
            ({"name": "a/b.png"}, PNG, 400),
            ({"name": "evil.svg"}, svg, 415),
            ({"name": "evil.png"}, b"<html><script>1</script></html>", 415),
        ]
        for params, body, status in refused:
            assert (
                client.post("/api/media", params=params, content=body, headers=RAW).status_code
                == status
            )
        big = client.post("/api/media", content=PNG + b"\0" * MAX_MEDIA_BYTES, headers=RAW)
        assert big.status_code == 413
        assert list(backend.store.media_root.glob("*")) == []

        # A file that got into the media folder by another way (an import) is still not an image
        # for a card frame: wrong extension, or a name with a folder part.
        for evil, data in (("evil.svg", svg), ("page.html", b"<script>1</script>")):
            backend.store.put_media(
                ImportedMedia(evil, None, data, len(data), hashlib.sha1(data).hexdigest())
            )
        card = add_note(
            client,
            notetype_id(client, "Basic"),
            {"Front": '<img src="evil.svg"><img src="page.html">\\(x\\)', "Back": "b"},
        )
        url = client.get(f"/api/notes/{card['note_id']}/preview").json()["question_url"]
        assert client.get(url).status_code == 200
        anon = _anonymous(client)
        for bad in ("evil.svg", "page.html", "..%2F..%2Fnotes", "%2e%2e", "missing.png"):
            assert anon.get(f"{url}/media/{bad}").status_code in (401, 403, 404), bad
        # An unknown frame id is not a capability.
        assert anon.get("/card/frame/AAAAAAAAAAAAAAAAAAAAAA/media/x.png").status_code == 404
        # Writing needs the cookie and the origin as before.
        assert anon.post(f"{url}/media/x.png", content=b"x").status_code in (401, 405)
    backend.close()


def test_w3_notes_page_loads_editor_and_katex_without_inline_code(tmp_path: Path) -> None:
    backend = open_backend(tmp_path)
    with signed_in_client(backend) as client:
        page = client.get("/static/notes.html").text
        script = client.get("/static/notes.js").text
        order = [
            "/static/vendor/katex/katex.min.js",
            "/static/mathrender.js",
            "/static/editor/editor.js",
            "/static/notes.js",
        ]
        assert [page.index(src) for src in order] == sorted(page.index(src) for src in order)
        assert "/static/vendor/katex/katex.min.css" in page and "/static/editor/editor.css" in page
        assert not re.search(r"<script(?![^>]*\bsrc=)", page) and " style=" not in page
        assert "<textarea" not in page
        # The edit panel and the add dialog both build SrEditor fields and upload to /api/media.
        assert script.count("window.SrEditor.create(") == 1 and "/api/media?name=" in script
        for path in order[:3]:
            assert client.get(path).status_code == 200
    backend.close()
