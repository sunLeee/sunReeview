"""Helpers of the 'local' scenarios: small input files and a fixed clock for LocalBackend."""

from __future__ import annotations

import json
import sqlite3
import zipfile
from contextlib import closing
from pathlib import Path

from sunreeview.ioport.apkg import zstd_available
from sunreeview.web.backend import StudyState

T0 = 1_797_471_000.0  # 2026-12-17 00:50 UTC, a fixed clock: no test reads the real time
TZ = 540  # the learner lives at UTC+9
ROOT = Path(__file__).resolve().parents[2]
V18_FIXTURE = ROOT / "tests" / "fixtures" / "v18" / "v18-small.apkg"
HAS_ZSTD = zstd_available()


class Clock:
    def __init__(self, start: float = T0) -> None:
        self.t = start

    def __call__(self) -> float:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += seconds


_SCHEMA = """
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
_MODELS = {
    "10": {
        "name": "Basic",
        "type": 0,
        "sortf": 0,
        "css": ".card { color: red; }",
        "flds": [{"name": "Front", "ord": 0}, {"name": "Back", "ord": 1}],
        "tmpls": [
            {
                "name": "Card 1",
                "ord": 0,
                "qfmt": "{{Front}}",
                "afmt": "{{FrontSide}}<hr id=answer>{{Back}}",
            }
        ],
    },
    "11": {
        "name": "Cloze",
        "type": 1,
        "sortf": 0,
        "css": "",
        "flds": [{"name": "Text", "ord": 0}, {"name": "Extra", "ord": 1}],
        "tmpls": [
            {"name": "Cloze", "ord": 0, "qfmt": "{{cloze:Text}}", "afmt": "{{cloze:Text}}{{Extra}}"}
        ],
    },
}
_DECKS = {
    "1": {"name": "Default", "desc": "", "dyn": 0},
    "20": {"name": "Lang::Korean", "desc": "", "dyn": 0},
}

WORDS = [
    ("Hello", "annyeong"),
    ("Water", "mul"),
    ("Rice", "bap"),
    ("Book", "chaek"),
    ("Friend", "chingu"),
]


def write_v11_apkg(dest: Path, extra_members: dict[str, bytes] | None = None) -> Path:
    """A small legacy package: five basic notes and one cloze note with two deletions."""
    db_path = dest.with_suffix(".sqlite")
    notes = [(i + 1, f"guid-{i}", 10, "words", f"{a}\x1f{b}") for i, (a, b) in enumerate(WORDS)]
    notes.append((100, "guid-cloze", 11, "", "{{c1::Seoul}} is in {{c2::Korea}}.\x1f"))
    with closing(sqlite3.connect(db_path)) as db:
        db.executescript(_SCHEMA)
        db.execute(
            "insert into col values (1,0,0,0,11,0,0,0,'{}',?,?,'{}','{}')",
            (json.dumps(_MODELS), json.dumps(_DECKS)),
        )
        for nid, guid, mid, tags, flds in notes:
            db.execute(
                "insert into notes values (?,?,?,0,0,?,?,0,0,0,'')", (nid, guid, mid, tags, flds)
            )
            db.execute(
                "insert into cards values (?,?,20,0,0,0,0,0,?,0,0,0,0,0,0,0,0,'')", (nid, nid, nid)
            )
        db.commit()
    with zipfile.ZipFile(dest, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("collection.anki2", db_path.read_bytes())
        for name, data in (extra_members or {}).items():
            z.writestr(name, data)
        z.writestr("media", "{}")
    db_path.unlink()
    return dest


def write_csv_folder(root: Path) -> Path:
    """A folder with one CSV file in a sub folder (the folder path becomes the deck path)."""
    folder = root / "Spanish"
    (folder / "Verbs").mkdir(parents=True)
    (folder / "Verbs" / "common.csv").write_text(
        "hablar,to speak\ncomer,to eat\nvivir,to live\n", encoding="utf-8"
    )
    (folder / "words.csv").write_text("hola,hello\ngracias,thanks\n", encoding="utf-8")
    return folder


def answer_all(backend, ratings: list[int], deck: str | None = None) -> StudyState:
    """Answer the next cards with the given ratings. Return the state after the last one."""
    state = backend.next_card(deck)
    for rating in ratings:
        assert state.card is not None
        state = backend.answer(
            state.card.card_id, rating, ms=1500, card_token=state.card.card_token
        ).next
    return state
