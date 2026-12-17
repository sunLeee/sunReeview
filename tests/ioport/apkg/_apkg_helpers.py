"""Builders for small hand-made V11 packages used by the apkg tests."""

from __future__ import annotations

import json
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

SCHEMA = """
create table col (id integer primary key, crt integer, mod integer, scm integer, ver integer,
  dty integer, usn integer, ls integer, conf text, models text, decks text, dconf text,
  tags text);
create table notes (id integer primary key, guid text, mid integer, mod integer, usn integer,
  tags text, flds text, sfld integer, csum integer, flags integer, data text);
create table cards (id integer primary key, nid integer, did integer, ord integer, mod integer,
  usn integer, type integer, queue integer, due integer, ivl integer, factor integer,
  reps integer, lapses integer, left integer, odue integer, odid integer, flags integer,
  data text);
create table revlog (id integer primary key, cid integer, usn integer, ease integer,
  ivl integer, lastIvl integer, factor integer, time integer, type integer);
"""

MODELS = {
    "10": {
        "name": "Basic",
        "type": 0,
        "sortf": 0,
        "css": ".card { color: red; }",
        "flds": [{"name": "Front", "ord": 0}, {"name": "Back", "ord": 1}],
        "tmpls": [{"name": "Card 1", "ord": 0, "qfmt": "{{Front}}", "afmt": "{{Back}}"}],
    },
    "11": {
        "name": "Cloze",
        "type": 1,
        "sortf": 0,
        "css": "",
        "flds": [{"name": "Text", "ord": 0}, {"name": "Extra", "ord": 1}],
        "tmpls": [{"name": "Cloze", "ord": 0, "qfmt": "{{cloze:Text}}", "afmt": "{{Extra}}"}],
    },
}
DECKS = {
    "1": {"name": "Default", "desc": "", "dyn": 0},
    "20": {"name": "Lang::Korean", "desc": "words", "dyn": 0},
}


def build_collection(path: Path, notes: list[tuple[int, str, int, str, str]]) -> None:
    """Write a schema-11 collection. ``notes`` are (id, guid, mid, tags, flds); deck is 20."""
    with closing(sqlite3.connect(path)) as db:
        db.executescript(SCHEMA)
        db.execute(
            "insert into col values (1,0,0,0,11,0,0,0,'{}',?,?,'{}','{}')",
            (json.dumps(MODELS), json.dumps(DECKS)),
        )
        for nid, guid, mid, tags, flds in notes:
            db.execute(
                "insert into notes values (?,?,?,0,0,?,?,0,0,0,'')", (nid, guid, mid, tags, flds)
            )
            db.execute(
                "insert into cards values (?,?,20,0,0,0,2,2,5,5,2500,3,0,0,0,0,0,'')",
                (nid, nid),
            )
        db.commit()


def write_v11_package(
    dest: Path,
    notes: list[tuple[int, str, int, str, str]],
    media: dict[str, bytes] | None = None,
    media_map: dict[str, str] | None = None,
) -> Path:
    """Write a legacy package. ``media`` maps zip member name to bytes, ``media_map`` the list."""
    db_path = dest.with_suffix(".sqlite")
    build_collection(db_path, notes)
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("collection.anki2", db_path.read_bytes())
        for member, data in (media or {}).items():
            z.writestr(member, data)
        z.writestr("media", json.dumps(media_map or {}))
    db_path.unlink()
    return dest
