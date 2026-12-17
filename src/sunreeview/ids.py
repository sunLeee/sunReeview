"""Identifier rules of the sunReeview data contract (sections 4.2-4.4).

This module only depends on the standard library. It covers:

* the regular expressions of every identifier kind (4.2),
* ``note_id`` generation from an Anki guid, with the ``salt`` collision rule (4.3),
* deterministic ``field_id`` / ``template_id`` / ``notetype_id`` style ids (4.2),
* ``card_key`` building and parsing, and the ``bs`` suffix form (4.2),
* ``aliases.json`` parsing and alias resolution (4.4).

Nothing here touches the file system or the network.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import re
import secrets
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# Regular expressions (contract 4.2). Always used with ``fullmatch``.
# ---------------------------------------------------------------------------

GITHUB_ID_RE = re.compile(r"[1-9][0-9]{0,15}")
NOTE_ID_RE = re.compile(r"[a-z2-7]{16}")
HEX8_RE = re.compile(r"[0-9a-f]{8}")  # template_id and field_id
TEMPLATE_ID_RE = HEX8_RE
FIELD_ID_RE = HEX8_RE
BASE32_12_RE = re.compile(r"[a-z2-7]{12}")  # notetype_id, deck_id, preset_id
NOTETYPE_ID_RE = BASE32_12_RE
DECK_ID_RE = BASE32_12_RE
PRESET_ID_RE = BASE32_12_RE
DECK_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
DEVICE_ID_RE = re.compile(r"d-[a-z2-7]{12}")
IMPORT_DEVICE_ID_RE = re.compile(r"i-[a-z2-7]{12}")
ANY_DEVICE_ID_RE = re.compile(r"[di]-[a-z2-7]{12}")
# Cloze numbers are 1-500 (CI-13): Anki caps the cloze ord at 499 (rslib cardgen.rs:169).
CARD_KEY_RE = re.compile(r"[a-z2-7]{16}-(t[0-9a-f]{8}|c([1-9][0-9]?|[1-4][0-9]{2}|500))")
BS_ITEM_RE = re.compile(r"t[0-9a-f]{8}|c([1-9][0-9]?|[1-4][0-9]{2}|500)")
EVENT_ID_RE = re.compile(r"([di]-[a-z2-7]{12}):([1-9][0-9]*)")

CLOZE_MIN = 1
CLOZE_MAX = 500

WINDOWS_RESERVED_NAMES = frozenset(
    ["con", "prn", "aux", "nul"]
    + [f"com{i}" for i in range(10)]  # com0 and lpt0 are not reserved by every Windows
    + [f"lpt{i}" for i in range(10)]  # version; refusing them costs nothing
)

# Anki guids are random u64 values written with this 91 character alphabet
# (62 alphanumerics plus 29 punctuation characters). Case matters.
BASE91_ALPHABET = (
    "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789!#$%&()*+,-./:;<=>?@[]^_`{|}~"
)

GUID_MAX_BYTES = 255
MAX_SALT = 10_000

NOTE_NAMESPACE = b"sunreeview/note/v1\0"
IMPORT_DEVICE_NAMESPACE = b"sunreeview/import/v1\0"
ALIAS_FORMAT_VERSION = 1
ALIAS_MAX_DEPTH = 8

HashFn = Callable[[bytes], bytes]


class IdError(ValueError):
    """Raised for malformed identifiers or unresolvable id requests."""


def _sha256(data: bytes) -> bytes:
    return hashlib.sha256(data).digest()


def _b32_lower(raw: bytes) -> str:
    return base64.b32encode(raw).decode("ascii").lower().rstrip("=")


def _b32_60bit(raw: bytes) -> str:
    """Return the first 60 bits of ``raw`` as 12 lowercase base32 characters."""
    if len(raw) < 8:
        raise IdError("need at least 8 bytes of entropy")
    return _b32_lower(raw[:8])[:12]


# ---------------------------------------------------------------------------
# guid handling and note_id (contract 4.3)
# ---------------------------------------------------------------------------


def guid_problem(guid: object) -> str | None:
    """Return why ``guid`` cannot be used as an Anki guid, or ``None`` if it is usable.

    Empty strings, strings over 255 UTF-8 bytes, and strings that are not valid
    Unicode text (lone surrogates) are unusable (4.3, collision table).
    """
    if not isinstance(guid, str):
        return "guid is not a string"
    if guid == "":
        return "guid is empty"
    try:
        encoded = guid.encode("utf-8")
    except UnicodeEncodeError:
        return "guid is not valid UTF-8"
    if len(encoded) > GUID_MAX_BYTES:
        return f"guid is longer than {GUID_MAX_BYTES} bytes"
    return None


def new_guid(rand_u64: int | None = None) -> str:
    """Create a guid the way Anki does: a random u64 written in base91.

    ``rand_u64`` can be injected for deterministic tests.
    """
    n = secrets.randbits(64) if rand_u64 is None else rand_u64
    if not 0 <= n < 1 << 64:
        raise IdError("rand_u64 must fit in 64 bits")
    base = len(BASE91_ALPHABET)
    out: list[str] = []
    while True:
        n, rem = divmod(n, base)
        out.append(BASE91_ALPHABET[rem])
        if n == 0:
            break
    return "".join(out)


def sanitize_guid(guid: object, rand_u64: int | None = None) -> tuple[str, bool]:
    """Return ``(usable_guid, replaced)``.

    An unusable guid is replaced by a fresh one and ``replaced`` is true so the
    importer can warn. Such a note is not recognised as the same note on re-import.
    """
    if guid_problem(guid) is None:
        assert isinstance(guid, str)
        return guid, False
    return new_guid(rand_u64), True


def note_id(guid: str, salt: int = 0, hash_fn: HashFn = _sha256) -> str:
    """Compute the 16 character note_id of ``guid`` (contract 4.3).

    The guid is hashed as raw UTF-8 without normalisation. The deck is not an
    input, so moving a note between decks never changes its id. ``hash_fn`` is
    injectable so tests can force collisions.
    """
    if not isinstance(guid, str):
        raise IdError("guid must be a string")
    if isinstance(salt, bool) or not isinstance(salt, int) or salt < 0:
        raise IdError("salt must be a non-negative int")
    try:
        raw = NOTE_NAMESPACE + guid.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise IdError("guid is not valid UTF-8") from exc
    if salt:
        raw += b"\0" + str(salt).encode("ascii")
    digest = hash_fn(raw)[:10]  # 10 bytes = 80 bits
    out = _b32_lower(digest)
    if not NOTE_ID_RE.fullmatch(out):
        raise IdError("hash_fn produced fewer than 10 bytes")
    return out


@dataclass(frozen=True, slots=True)
class NoteRecord:
    """The part of an existing note file that collision handling looks at."""

    anki_guid: str
    notetype: str


def allocate_note_id(
    guid: str,
    notetype: str,
    existing: Mapping[str, NoteRecord],
    hash_fn: HashFn = _sha256,
) -> tuple[str, int]:
    """Pick the note_id for ``(guid, notetype)`` given the note files that exist.

    ``existing`` maps note_id to the note file's ``anki_guid`` and notetype.
    Returns ``(note_id, salt)``. The salt starts at 0 and goes up by one until the
    id is free or already belongs to this exact note (same guid and same notetype),
    so importing the same input twice yields the same id (contract 4.3).
    """
    problem = guid_problem(guid)
    if problem is not None:
        raise IdError(problem)
    for salt in range(MAX_SALT + 1):
        nid = note_id(guid, salt, hash_fn)
        record = existing.get(nid)
        if record is None:
            return nid, salt
        if record.anki_guid == guid and record.notetype == notetype:
            return nid, salt
    raise IdError("no free note_id found within the salt limit")


def note_shard(nid: str) -> str:
    """Return the two character shard folder of a note_id."""
    _require(NOTE_ID_RE, nid, "note_id")
    return nid[:2]


def note_relpath(deck_slug: str, nid: str) -> str:
    """Return ``decks/<deck-slug>/notes/<shard>/<note_id>.json`` (contract 4.1)."""
    _require(DECK_SLUG_RE, deck_slug, "deck_slug")
    if deck_slug in WINDOWS_RESERVED_NAMES:
        raise IdError(f"deck_slug {deck_slug!r} is a reserved name")
    return f"decks/{deck_slug}/notes/{note_shard(nid)}/{nid}.json"


# ---------------------------------------------------------------------------
# Other identifiers (contract 4.2)
# ---------------------------------------------------------------------------


def _require(pattern: re.Pattern[str], value: object, what: str) -> str:
    if not isinstance(value, str) or pattern.fullmatch(value) is None:
        raise IdError(f"invalid {what}: {value!r}")
    return value


def is_github_id(value: object) -> bool:
    return isinstance(value, str) and GITHUB_ID_RE.fullmatch(value) is not None


def is_note_id(value: object) -> bool:
    return isinstance(value, str) and NOTE_ID_RE.fullmatch(value) is not None


def is_deck_id(value: object) -> bool:
    return isinstance(value, str) and DECK_ID_RE.fullmatch(value) is not None


def is_device_id(value: object, *, allow_import: bool = True) -> bool:
    if not isinstance(value, str):
        return False
    pattern = ANY_DEVICE_ID_RE if allow_import else DEVICE_ID_RE
    return pattern.fullmatch(value) is not None


def is_import_device_id(value: object) -> bool:
    return isinstance(value, str) and IMPORT_DEVICE_ID_RE.fullmatch(value) is not None


def new_base32_id(entropy: bytes | None = None) -> str:
    """Create a random 12 character base32 id (notetype_id, deck_id, preset_id)."""
    return _b32_60bit(os.urandom(8) if entropy is None else entropy)


def derived_base32_id(kind: str, original_key: str) -> str:
    """Create a 12 character base32 id from an import key: ``sha256(namespace + key)``.

    ``kind`` is ``notetype``, ``deck`` or ``preset``. The namespace is
    ``sunreeview/<kind>/v1\\0`` (the contract leaves the namespace text open).
    """
    if kind not in {"notetype", "deck", "preset"}:
        raise IdError(f"unknown id kind: {kind!r}")
    raw = f"sunreeview/{kind}/v1\0".encode() + original_key.encode("utf-8")
    return _b32_60bit(_sha256(raw))


def new_device_id(entropy: bytes | None = None) -> str:
    """Create a ``d-`` device id from 60 bits of entropy."""
    return "d-" + new_base32_id(entropy)


def import_device_id(apkg_sha256_hex: str) -> str:
    """Return the ``i-`` device id of an apkg file.

    The id is the first 60 bits of ``sha256("sunreeview/import/v1\\0" + apkg sha256)``.
    The apkg hash is taken as its lowercase hex string.
    """
    if not re.fullmatch(r"[0-9a-f]{64}", apkg_sha256_hex):
        raise IdError("apkg hash must be 64 lowercase hex characters")
    raw = IMPORT_DEVICE_NAMESPACE + apkg_sha256_hex.encode("ascii")
    return "i-" + _b32_60bit(_sha256(raw))


def _hex8(kind: str, notetype_key: str, parts: Sequence[str], salt: int) -> str:
    raw = f"sunreeview/{kind}/v1\0".encode() + notetype_key.encode("utf-8")
    for part in parts:
        raw += b"\0" + part.encode("utf-8")
    if salt:
        raw += b"\0salt\0" + str(salt).encode("ascii")
    return _sha256(raw)[:4].hex()


def field_id(
    notetype_key: str,
    ord_: int,
    name: str,
    *,
    config_id: int | None = None,
    salt: int = 0,
) -> str:
    """Create a deterministic 8 hex character field_id for a field of a notetype.

    Anki has no field ids (the key is ``(ntid, ord)``). When the source has a config
    id it is the hash input; otherwise the name and ord are.
    """
    return _derive_hex8("field", notetype_key, ord_, name, config_id, salt)


def template_id(
    notetype_key: str,
    ord_: int,
    name: str,
    *,
    config_id: int | None = None,
    salt: int = 0,
) -> str:
    """Create a deterministic 8 hex character template_id (see ``field_id``)."""
    return _derive_hex8("template", notetype_key, ord_, name, config_id, salt)


def _derive_hex8(
    kind: str, notetype_key: str, ord_: int, name: str, config_id: int | None, salt: int
) -> str:
    if config_id is not None:
        return _hex8(kind, notetype_key, ["config", str(config_id)], salt)
    return _hex8(kind, notetype_key, ["ord", str(ord_), "name", name], salt)


def assign_hex8_ids(
    kind: str,
    notetype_key: str,
    items: Sequence[tuple[str, int | None]],
) -> list[str]:
    """Assign ids to the ordered ``(name, config_id)`` items of one notetype.

    ``kind`` is ``field`` or ``template``. Ids must be unique inside a notetype, so a
    colliding id is re-derived with an increasing salt. The result is deterministic.
    """
    if kind not in {"field", "template"}:
        raise IdError(f"unknown id kind: {kind!r}")
    derive = field_id if kind == "field" else template_id
    used: set[str] = set()
    out: list[str] = []
    for ord_, (name, config_id) in enumerate(items):
        salt = 0
        while True:
            candidate = derive(notetype_key, ord_, name, config_id=config_id, salt=salt)
            if candidate not in used:
                break
            salt += 1
            if salt > MAX_SALT:
                raise IdError("could not find a unique id")
        used.add(candidate)
        out.append(candidate)
    return out


# ---------------------------------------------------------------------------
# card_key (contract 4.2)
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class CardKey:
    """A parsed card_key. Exactly one of ``template_id`` and ``cloze`` is set."""

    note_id: str
    template_id: str | None = None
    cloze: int | None = None

    def __post_init__(self) -> None:
        _require(NOTE_ID_RE, self.note_id, "note_id")
        if (self.template_id is None) == (self.cloze is None):
            raise IdError("exactly one of template_id and cloze must be set")
        if self.template_id is not None:
            _require(TEMPLATE_ID_RE, self.template_id, "template_id")
        if self.cloze is not None and not (
            isinstance(self.cloze, int)
            and not isinstance(self.cloze, bool)
            and CLOZE_MIN <= self.cloze <= CLOZE_MAX
        ):
            raise IdError(f"cloze number must be {CLOZE_MIN}-{CLOZE_MAX}")

    @property
    def suffix(self) -> str:
        """The ``t<template_id>`` or ``c<N>`` part, also the ``bs`` item form."""
        return f"t{self.template_id}" if self.template_id is not None else f"c{self.cloze}"

    def __str__(self) -> str:
        return f"{self.note_id}-{self.suffix}"


def card_key(nid: str, *, template_id: str | None = None, cloze: int | None = None) -> str:
    """Build a card_key for a regular template card or for a cloze number."""
    return str(CardKey(nid, template_id, cloze))


def parse_card_key(key: str) -> CardKey:
    """Parse a card_key. The first ``-`` splits the note_id from the suffix."""
    if not isinstance(key, str) or CARD_KEY_RE.fullmatch(key) is None:
        raise IdError(f"invalid card_key: {key!r}")
    nid, suffix = key.split("-", 1)
    if suffix[0] == "t":
        return CardKey(nid, template_id=suffix[1:])
    return CardKey(nid, cloze=int(suffix[1:]))


def is_card_key(value: object) -> bool:
    return isinstance(value, str) and CARD_KEY_RE.fullmatch(value) is not None


def note_of_card_key(key: str) -> str:
    """Return the note_id part of a card_key."""
    return parse_card_key(key).note_id


def card_key_from_bs(nid: str, item: str) -> str:
    """Build the card_key of a ``bs`` (buried sibling) item of note ``nid``."""
    _require(NOTE_ID_RE, nid, "note_id")
    _require(BS_ITEM_RE, item, "bs item")
    return f"{nid}-{item}"


def cloze_from_ord(ord_: int) -> int:
    """Anki's cloze ord is N-1; return the cloze number N."""
    return ord_ + 1


def ord_from_cloze(number: int) -> int:
    return number - 1


def merge_cloze_number(number: int) -> tuple[int, bool]:
    """Fold a cloze number from an import source into the allowed range (CI-13).

    Anki gives every number above ``CLOZE_MAX`` the card with ord 499 (``c500``), so an
    importer maps 501 and above to ``CLOZE_MAX``. Returns ``(number, merged)``. ``merged``
    is true only when the number was above ``CLOZE_MAX``, so the caller can warn. Number
    500 itself is normal and gives ``merged == False``. A number below 1 is an error.
    """
    if not isinstance(number, int) or isinstance(number, bool) or number < CLOZE_MIN:
        raise IdError(f"cloze number must be at least {CLOZE_MIN}: {number!r}")
    if number > CLOZE_MAX:
        return CLOZE_MAX, True
    return number, False


# ---------------------------------------------------------------------------
# event ids (contract 6.2)
# ---------------------------------------------------------------------------


def event_id(device_id: str, seq: int) -> str:
    """Return ``<device_id>:<seq>``. The id is computed, never stored in a line."""
    _require(ANY_DEVICE_ID_RE, device_id, "device_id")
    if isinstance(seq, bool) or not isinstance(seq, int) or seq < 1:
        raise IdError("seq must be an int >= 1")
    return f"{device_id}:{seq}"


def split_event_id(value: str) -> tuple[str, int]:
    """Split ``<device_id>:<seq>`` into its parts."""
    match = EVENT_ID_RE.fullmatch(value) if isinstance(value, str) else None
    if match is None:
        raise IdError(f"invalid event id: {value!r}")
    return match.group(1), int(match.group(2))


def is_event_id(value: object) -> bool:
    return isinstance(value, str) and EVENT_ID_RE.fullmatch(value) is not None


# ---------------------------------------------------------------------------
# aliases.json (contract 4.4)
# ---------------------------------------------------------------------------


class AliasError(IdError):
    """Raised for a malformed aliases.json, an alias cycle, or an over-deep chain."""


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise AliasError(f"duplicate key in aliases.json: {key!r}")
        out[key] = value
    return out


def _reject_constant(name: str) -> Any:
    raise AliasError(f"invalid JSON constant: {name}")


@dataclass(frozen=True, slots=True)
class Aliases:
    """Moves recorded by teacher tools: card_key to card_key and note_id to note_id.

    Event files are never rewritten. A reader resolves ``card`` and note targets
    through this table (contract 4.4).
    """

    cards: Mapping[str, str] = field(default_factory=dict)
    notes: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        try:
            for key, value in self.cards.items():
                _require(CARD_KEY_RE, key, "alias card_key")
                _require(CARD_KEY_RE, value, "alias card_key")
            for key, value in self.notes.items():
                _require(NOTE_ID_RE, key, "alias note_id")
                _require(NOTE_ID_RE, value, "alias note_id")
        except AliasError:
            raise
        except IdError as exc:
            raise AliasError(str(exc)) from None
        # Fail early on cycles and over-deep chains for every entry.
        for key in self.cards:
            self.resolve_card(key)
        for key in self.notes:
            self.resolve_note(key)

    def resolve_note(self, nid: str) -> str:
        """Follow note aliases until a note_id with no entry is reached."""
        _require(NOTE_ID_RE, nid, "note_id")
        seen = {nid}
        current = nid
        hops = 0
        while True:
            nxt = self.notes.get(current)
            if nxt is None:
                return current
            hops += 1
            if hops > ALIAS_MAX_DEPTH:
                raise AliasError(f"alias chain deeper than {ALIAS_MAX_DEPTH} from {nid}")
            if nxt in seen:
                raise AliasError(f"alias cycle through note_id {nxt}")
            seen.add(nxt)
            current = nxt

    def resolve_card(self, key: str) -> str:
        """Resolve a card_key through the alias tables.

        At each step an exact ``cards`` entry wins; otherwise the note part is
        looked up in ``notes``. Steps repeat until nothing applies. More than 8 steps
        or a revisited key is an error.
        """
        parse_card_key(key)
        seen = {key}
        current = key
        hops = 0
        while True:
            nxt = self.cards.get(current)
            if nxt is None:
                parsed = parse_card_key(current)
                moved = self.notes.get(parsed.note_id)
                if moved is None:
                    return current
                nxt = f"{moved}-{parsed.suffix}"
            hops += 1
            if hops > ALIAS_MAX_DEPTH:
                raise AliasError(f"alias chain deeper than {ALIAS_MAX_DEPTH} from {key}")
            if nxt in seen:
                raise AliasError(f"alias cycle through card_key {nxt}")
            seen.add(nxt)
            current = nxt

    def to_dict(self) -> dict[str, Any]:
        return {
            "format_version": ALIAS_FORMAT_VERSION,
            "cards": dict(sorted(self.cards.items())),
            "notes": dict(sorted(self.notes.items())),
        }

    def dumps(self) -> str:
        """Serialize deterministically: sorted keys, 2-space indent, LF, final newline."""
        return json.dumps(self.to_dict(), ensure_ascii=False, indent=2, sort_keys=True) + "\n"

    @classmethod
    def empty(cls) -> Aliases:
        return cls()

    @classmethod
    def from_dict(cls, data: object) -> Aliases:
        if not isinstance(data, dict):
            raise AliasError("aliases.json must be a JSON object")
        unknown = set(data) - {"format_version", "cards", "notes"}
        if unknown:
            raise AliasError(f"unknown keys in aliases.json: {sorted(unknown)}")
        version = data.get("format_version")
        if isinstance(version, bool) or version != ALIAS_FORMAT_VERSION:
            raise AliasError(f"aliases.json format_version must be {ALIAS_FORMAT_VERSION}")
        cards = data.get("cards", {})
        notes = data.get("notes", {})
        for name, table in (("cards", cards), ("notes", notes)):
            if not isinstance(table, dict) or not all(
                isinstance(k, str) and isinstance(v, str) for k, v in table.items()
            ):
                raise AliasError(f"aliases.json {name!r} must map strings to strings")
        return cls(cards=dict(cards), notes=dict(notes))

    @classmethod
    def loads(cls, text: str | bytes) -> Aliases:
        """Parse aliases.json text. Duplicate keys and NaN are rejected.

        Bytes must be UTF-8 without a BOM (4.4). ``json.loads`` on bytes would also accept
        UTF-16 and UTF-32, so the bytes are decoded here, strictly.
        """
        if isinstance(text, bytes | bytearray):
            try:
                text = bytes(text).decode("utf-8")
            except UnicodeDecodeError as exc:
                raise AliasError(f"aliases.json is not UTF-8: {exc}") from exc
        if text.startswith("\ufeff"):
            raise AliasError("aliases.json must not start with a BOM")
        try:
            data = json.loads(
                text,
                object_pairs_hook=_reject_duplicate_keys,
                parse_constant=_reject_constant,
            )
        except AliasError:
            raise
        except (ValueError, RecursionError) as exc:
            raise AliasError(f"aliases.json is not valid JSON: {exc}") from exc
        return cls.from_dict(data)
