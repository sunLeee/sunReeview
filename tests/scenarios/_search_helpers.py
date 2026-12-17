"""Helpers of the search scenarios: a backend with a small imported deck and a note namer."""

from __future__ import annotations

from pathlib import Path

from _local_helpers import TZ, Clock, write_csv_folder, write_v11_apkg

from sunreeview.app.local_backend import LocalBackend
from sunreeview.search import SearchEngine
from sunreeview.web.search_api import engine_for


def open_deck(tmp_path: Path) -> tuple[LocalBackend, SearchEngine, Clock]:
    """The v11 package (five words and a cloze, deck Lang::Korean) and the Spanish CSV folder."""
    clock = Clock()
    backend = LocalBackend(tmp_path / "data", now=clock, tz_offset_minutes=TZ)
    (tmp_path / "in").mkdir()
    backend.import_file(write_v11_apkg(tmp_path / "in" / "words.apkg"))
    backend.import_file(write_csv_folder(tmp_path / "csv"))
    return backend, engine_for(backend), clock


def names(backend: LocalBackend, engine: SearchEngine, query: str, **kw) -> list[str]:
    """The first field of every matching note, sorted."""
    out = []
    for hit in engine.search(query, **kw):
        out.append(title_of(backend, hit.note_id))
    return sorted(out)


def title_of(backend: LocalBackend, note_id: str) -> str:
    rnote, nt = backend.store.render_note(backend.store.notes[note_id])
    return rnote.fields[nt.field_names[0]]
