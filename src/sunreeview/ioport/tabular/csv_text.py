"""CSV, TSV and Anki text export reader.

The rules follow Anki's text import (``docs/spec/anki-import-behavior.md``): header directives,
delimiter detection, 1-based columns, position first and names second, the tag column after the
last field column. Differences are listed in ``docs/spec/import-formats.md``.

Ported from Anki (commit d0d3522): ``rslib/src/import_export/text/csv/metadata.rs``
(directive parsing, delimiter order, column mapping) and ``import.rs`` (HTML escaping of
fields, ``#`` comment lines).
"""

from __future__ import annotations

import csv
import html
import io
import re
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path

from sunreeview.ioport.model import (
    DEFAULT_LIMITS,
    ImportedNote,
    ImportedNotetype,
    ImportedPackage,
    ImportLimits,
    LimitExceededError,
    UnsupportedFormatError,
)
from sunreeview.ioport.tabular import detect
from sunreeview.ioport.tabular.common import (
    Collector,
    GuidMaker,
    clean_tags,
    clip_field,
    decode_text,
    nfc,
    read_file_limited,
    split_deck_name,
    valid_guid,
)
from sunreeview.ioport.tabular.notetypes import (
    BASIC,
    CLOZE,
    MAX_FIELDS,
    builtin_by_name,
    generic_notetype,
)

# The csv module has a global field limit. One MiB of text can be four MiB of characters.
csv.field_size_limit(max(csv.field_size_limit(), 1 << 22))

# Anki's order. Space is only the fallback when no other delimiter is in the sample.
DELIMITERS = (("tab", "\t"), ("pipe", "|"), ("semicolon", ";"), ("colon", ":"), ("comma", ","))
_SPACE = ("space", " ")
# On a tie the colon comes last: it is common inside text (URLs, "Note: ...").
_TIE_ORDER = ("\t", "|", ";", ",", ":")
_SAMPLE_CHARS = 8 * 1024
_PREVIEW_ROWS = 5
_HTML_SCAN_CHARS = 2048  # the tag regex is slow on long text with many '<' and no '>'
_HTML = re.compile(r"<!--.*?-->|<style.*?>.*?</style>|<script.*?>.*?</script>|<.*?>", re.I | re.S)
_AUTO_META_LABELS = {
    "tags": "tags_col",
    "guid": "guid_col",
    "deck": "deck_col",
    "notetype": "notetype_col",
}


@dataclass
class _Meta:
    delimiter: str | None = None
    is_html: bool | None = None
    columns_raw: str | None = None
    notetype: str | None = None
    deck: str | None = None
    notetype_col: int = 0
    deck_col: int = 0
    tags_col: int = 0
    guid_col: int = 0
    global_tags: list[str] = field(default_factory=list)


def _trim_value(value: str) -> str:
    """Cut a directive value at the first non-alphanumeric ASCII char after the first char.

    Anki does this so that a directive line that was exported as a record still works
    (``#separator:tab\\t\\t`` is ``tab``).
    """
    for j in range(1, len(value)):
        ch = value[j]
        if not (ch.isascii() and ch.isalnum()):
            return value[:j]
    return value


def _delimiter_from_value(value: str) -> str | None:
    named = value.strip().lower()
    for name, char in DELIMITERS + (_SPACE,):
        if named == name or value.lower() == char:
            return char
    return None


def _parse_int(value: str) -> int:
    try:
        return max(int(_trim_value(value).strip()), 0)
    except ValueError:
        return 0


def _apply_directive(meta: _Meta, key: str, value: str) -> None:
    trimmed = _trim_value(value)
    match key.strip().lower():
        case "separator":
            delimiter = _delimiter_from_value(trimmed)
            if delimiter is not None:
                meta.delimiter = delimiter
        case "html":
            if trimmed.strip().lower() in ("true", "false"):
                meta.is_html = trimmed.strip().lower() == "true"
        case "tags":
            meta.global_tags = value.split()
        case "columns":
            meta.columns_raw = value
        case "notetype" if value.strip():
            meta.notetype = value.strip()
        case "deck" if value.strip():
            meta.deck = value.strip()
        case "notetype column":
            meta.notetype_col = _parse_int(value)
        case "deck column":
            meta.deck_col = _parse_int(value)
        case "tags column":
            meta.tags_col = _parse_int(value)
        case "guid column":
            meta.guid_col = _parse_int(value)


def _split_meta(text: str) -> tuple[_Meta, int, int]:
    """Read the leading directive lines.

    Return the directives, the number of lines they use and the offset where the body starts.
    """
    meta = _Meta()
    used, offset = 0, 0
    while used < 200 and offset < len(text):
        end = text.find("\n", offset)
        end = len(text) if end < 0 else end
        line = text[offset:end].rstrip("\r")
        if used == 0 and line.startswith("tags:"):
            meta.global_tags = line[5:].split()
        elif line.startswith("#"):
            key, sep, value = line[1:].partition(":")
            if sep:
                _apply_directive(meta, key, value)
        else:
            break
        used += 1
        offset = end + 1
    return meta, used, min(offset, len(text))


def _parse_rows(text: str, delimiter: str, first_line: int) -> Iterator[tuple[int, list[str]]]:
    """Yield ``(line number, fields)`` for every record. ``#`` lines at a record start and
    empty lines are skipped, as in Anki. A field may hold line breaks inside quotes."""
    state = {"at_start": True, "line": first_line - 1, "start": first_line}

    def lines() -> Iterator[str]:
        for raw in io.StringIO(text, newline=None):
            state["line"] += 1
            if state["at_start"]:
                if raw.startswith("#"):
                    continue
                state["at_start"] = False
                state["start"] = state["line"]
            yield raw

    reader = csv.reader(lines(), delimiter=delimiter)
    while True:
        state["at_start"] = True
        try:
            record = next(reader)
        except StopIteration:
            return
        except csv.Error as exc:
            if "field larger" in str(exc):
                raise LimitExceededError("a table field is too large") from exc
            raise UnsupportedFormatError(f"the table is not valid CSV: {exc}") from exc
        if record:
            yield state["start"], record


def detect_delimiter(sample: str, *, complete: bool = True) -> str:
    """Pick the delimiter of a text sample.

    Anki takes the first of tab, pipe, semicolon, colon, comma that occurs in the sample, and
    space if none does. Here the candidates that occur are first tried on the lines of the
    sample: the one that gives the most rows with the same count of columns (two or more) wins,
    and a fixed order (Anki's, with the colon last) breaks ties. Without such a candidate
    Anki's rule applies. If the sample is not ``complete`` its last line may be cut and is
    not used.
    """
    sample = sample.replace("::", "__")  # cloze markers and deck paths are not delimiters
    present = [d for _, d in DELIMITERS if d in sample]
    if not present:
        return _SPACE[1]
    lines = sample.splitlines()
    if not complete and len(lines) > 1:
        lines = lines[:-1]
    lines = [ln for ln in lines if not ln.startswith("#")]
    best, best_score = present[0], 0
    for delimiter in sorted(present, key=_TIE_ORDER.index):
        try:
            sizes = Counter(len(r) for r in csv.reader(lines, delimiter=delimiter) if r)
        except csv.Error:
            continue
        top = sizes.most_common(1)
        if top and top[0][0] >= 2 and top[0][1] > best_score:
            best, best_score = delimiter, top[0][1]
    return best


def _stringify(value: str, is_html: bool) -> str:
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return value if is_html else html.escape(value, quote=True).replace("\n", "<br>")


def _value(record: list[str], column: int) -> str:
    return record[column - 1] if 0 < column <= len(record) else ""


def _label_columns(meta: _Meta, labels: list[str]) -> None:
    """Treat a column labelled ``Tags``, ``Guid``, ``Deck`` or ``Notetype`` as that column,
    if no directive says otherwise. (Anki does not do this.)"""
    lowered = [x.strip().lower() for x in labels]
    for key, attr in _AUTO_META_LABELS.items():
        taken = (
            getattr(meta, attr)
            or (key == "deck" and meta.deck)
            or (key == "notetype" and meta.notetype)
        )
        if not taken and key in lowered:
            setattr(meta, attr, lowered.index(key) + 1)


class _Table:
    """One text table: directives, column plan and the rows turned into notes."""

    def __init__(
        self,
        data: bytes,
        identity: str,
        default_deck: tuple[str, ...],
        collector: Collector,
        ext_hint: str = "",
    ) -> None:
        self.identity = identity
        self.collector = collector
        self.limits = collector.limits
        text = decode_text(data, source_ref=identity).lstrip("\ufeff")
        self.meta, used, start = _split_meta(text)
        body = text[start:]
        sample = body[:_SAMPLE_CHARS]
        self.delimiter = self.meta.delimiter or (
            "\t"
            if ext_hint == ".tsv"
            else detect_delimiter(sample, complete=len(body) <= _SAMPLE_CHARS)
        )
        self.rows: list[tuple[int, list[str]]] = []
        for item in _parse_rows(body, self.delimiter, used + 1):
            self.rows.append(item)
            self.limits.check("notes", len(self.rows), source_ref=identity)
        labels: list[str] = []
        if self.meta.columns_raw is not None:
            labels = next(csv.reader([self.meta.columns_raw], delimiter=self.delimiter), [])
            _label_columns(self.meta, labels)
        self.labels = labels
        preview = [rec for _, rec in self.rows[:_PREVIEW_ROWS]]
        self.is_html = self.meta.is_html
        if self.is_html is None:
            self.is_html = any(_HTML.search(f[:_HTML_SCAN_CHARS]) for rec in preview for f in rec)
        self.column_len = max([len(labels), *(len(rec) for rec in preview)])
        self.default_deck = split_deck_name(self.meta.deck, self.limits) if self.meta.deck else None
        self.default_deck = self.default_deck or default_deck
        self.meta_cols = {
            c for c in (self.meta.deck_col, self.meta.notetype_col, self.meta.guid_col) if c
        }
        self.notetype: ImportedNotetype | None = None  # None: one per row
        self.field_columns: list[int] = []
        self.tags_col = self.meta.tags_col
        if self.meta.notetype_col == 0:
            self._plan_columns()
        elif self.tags_col:
            self.meta_cols.add(self.tags_col)
        self.guids = GuidMaker(identity)

    def _plan_columns(self) -> None:
        """Choose the notetype and connect columns to fields (Anki's ``maybe_init_notetype_map``).

        Anki lets the user pick the notetype. Here the ``#notetype`` directive, or the labels
        of ``#columns``, or Basic decide.
        """
        meta, labels = self.meta, self.labels
        if self.tags_col:
            self.meta_cols.add(self.tags_col)
        nonmeta = [i for i in range(1, self.column_len + 1) if i not in self.meta_cols]
        named = any(x.strip() for x in labels)
        notetype = builtin_by_name(meta.notetype) if meta.notetype else None
        if notetype is None and named and meta.notetype is None:
            if {"Front", "Back"} <= set(labels):
                notetype = BASIC
            elif "Text" in labels and "Front" not in labels:
                notetype = CLOZE
        if notetype is None and (meta.notetype is not None or named):
            names = [labels[i - 1] if i <= len(labels) else "" for i in nonmeta]
            notetype = generic_notetype(meta.notetype or "Imported", names or ["Field 1"])
            self.field_columns = nonmeta[: len(notetype.fields)] or [1]
        else:
            notetype = notetype or BASIC
            count = len(notetype.fields)
            if named:
                by_label = {
                    label: i for i, label in enumerate(labels, start=1) if i not in self.meta_cols
                }
                self.field_columns = [by_label.get(f.name, 0) for f in notetype.fields]
            else:
                self.field_columns = (nonmeta[:count] + [0] * count)[:count]
            if self.field_columns[0] == 0:  # ensure_first_field_is_mapped
                self.field_columns[0] = nonmeta[0] if nonmeta else 1
            if not self.tags_col:  # maybe_set_tags_column
                free = range(max(self.field_columns) + 1, self.column_len + 1)
                self.tags_col = next((i for i in free if i not in self.meta_cols), 0)
                if self.tags_col:
                    self.meta_cols.add(self.tags_col)
        self.notetype = notetype
        self.collector.add_notetype(notetype)

    def _row_notetype(self, record: list[str]) -> tuple[ImportedNotetype, list[int]]:
        cols = [i for i in range(1, len(record) + 1) if i not in self.meta_cols][:MAX_FIELDS]
        name = _value(record, self.meta.notetype_col).strip()
        notetype = builtin_by_name(name) if name else BASIC
        if notetype is None:
            notetype = generic_notetype(name, [f"Field {i}" for i in range(1, len(cols) + 1)])
        self.collector.add_notetype(notetype)
        count = len(notetype.fields)
        return notetype, (cols + [0] * count)[:count]

    def add_rows(self) -> None:
        for line, record in self.rows:
            self._add_row(f"{self.identity}:line {line}", record)

    def _add_row(self, ref: str, record: list[str]) -> None:
        collector, meta = self.collector, self.meta
        if self.notetype is None:
            notetype, columns = self._row_notetype(record)
        else:
            notetype, columns = self.notetype, self.field_columns
        raw = [_value(record, c) if c else "" for c in columns]
        if not raw or not raw[0].strip():
            collector.warn("W_NOTE_SKIPPED", "the first field is empty", ref)
            return
        fields = tuple(
            clip_field(_stringify(v, bool(self.is_html)), self.limits, collector, ref) for v in raw
        )
        tags = list(meta.global_tags)
        if self.tags_col:
            tags += _value(record, self.tags_col).split()
        deck = self.default_deck
        if meta.deck_col:
            deck = split_deck_name(_value(record, meta.deck_col), self.limits) or deck
        guid = _value(record, meta.guid_col).strip() if meta.guid_col else ""
        if guid and not valid_guid(guid):
            collector.warn("W_GUID_REPLACED", "the guid is longer than 255 bytes", ref)
            guid = ""
        if not guid:
            guid = self.guids.make(notetype.key, raw, deck)
        collector.add_note(
            ImportedNote(
                guid=guid,
                notetype_key=notetype.key,
                fields=fields,
                tags=clean_tags(tags),
                deck_path=deck,
                source_ref=ref,
            )
        )


def read_table(
    data: bytes,
    *,
    identity: str,
    default_deck: tuple[str, ...],
    collector: Collector,
    ext_hint: str = "",
) -> str:
    """Parse the bytes of a text table into ``collector``. Return ``"csv"`` or ``"tsv"``.

    ``identity`` is the name of the source (the relative path), used for guids and messages.
    """
    table = _Table(data, identity, default_deck, collector, ext_hint)
    table.add_rows()
    return "tsv" if table.delimiter == "\t" else "csv"


class TextTableReader:
    """PackageReader for ``.csv``, ``.tsv`` and Anki text exports (``.txt`` with a header)."""

    name = "csv"
    extensions = (".csv", ".tsv", ".txt")

    def sniff(self, path: Path) -> bool:
        return detect.detect(path) == detect.KIND_TABLE

    def read(self, path: Path, limits: ImportLimits = DEFAULT_LIMITS) -> ImportedPackage:
        identity = nfc(path.name)
        data = read_file_limited(path, limits.max_bytes, source_ref=identity)
        collector = Collector(limits)
        fmt = read_table(
            data,
            identity=identity,
            default_deck=(nfc(path.stem).strip() or "Imported",),
            collector=collector,
            ext_hint=path.suffix.lower(),
        )
        return collector.build(fmt)
