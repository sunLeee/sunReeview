"""``learners/<id>/profile.json`` of the sunReeview data contract (5.3, 10.1, 10.2).

``profile.json`` holds only consent, the sync state and the enrolled decks. It has no free
text and no device list. This module provides

* the fixed consent item vocabulary (5.3) and the items that are never collected,
* a strict parser and a deterministic serializer (``Profile.loads`` / ``Profile.dumps``),
* the write rule of 5.3 and V11 (``rev`` must grow, ``sync.epoch`` never shrinks and must
  grow when sync is switched on again, CI-42 option B) as ``check_write``,
* the server gate of V13 as ``check_accepts_events``,
* the winner rule for two concurrent writers (``pick_winner``),
* the shared state machine K0-K5 with its twelve transitions T1-T12 (10.2), and pure
  functions that produce the next profile for each transition that writes the file.

Only the standard library is used. Timestamps are passed in by the caller; this module
never reads the clock, so every result is reproducible.

K0 (not consented) has no file: a profile object always carries a consent. K4 and K5 are
not stored in ``profile.json``; ``derive_state`` takes them from the caller (an erasure
request is pending, the roster says ``erased``).
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from enum import Enum
from typing import Any

from sunreeview.ids import DECK_ID_RE, GITHUB_ID_RE

# ---------------------------------------------------------------------------
# Vocabulary and limits (contract 5.3)
# ---------------------------------------------------------------------------

PROFILE_FORMAT_VERSION = 1
PROFILE_MAX_BYTES = 4096
"""Default ``limits.profile_bytes`` (11.3)."""
MAX_ENROLLED_DECKS = 64

CONSENT_ITEMS: tuple[str, ...] = (
    "card_id",
    "rating",
    "timestamp",
    "duration",
    "sched_state",
    "device_id",
    "utc_offset",
    "app_version",
    "deck_version",
)
"""The fixed consent vocabulary, in the order of the 5.3 table."""

CONSENT_ITEM_SOURCES: Mapping[str, str] = {
    "card_id": "rev.card, ovr.tgt",
    "rating": "rev.rating",
    "timestamp": "ts, day",
    "duration": "rev.ms",
    "sched_state": "after, sched",
    "device_id": "device id in the file path",
    "utc_offset": "off",
    "app_version": "cfg app",
    "deck_version": "rev.cv",
}
"""Where each consent item shows up in the event lines (5.3 table)."""

NOT_COLLECTED: tuple[str, ...] = (
    "card_body_edits",
    "free_text",
    "ip_address",
    "device_name",
    "location",
    "iana_timezone_name",
)
"""What is never collected (5.3 and 10.1 item 7). The line schema enforces it by structure."""

LOGIN_ALIAS_RE = re.compile(r"[A-Za-z0-9-]{1,39}")
CONSENT_VERSION_RE = re.compile(r"[0-9]{4}-[0-9]{2}-[a-z]")
TS_RE = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z")

_TOP_KEYS = (
    "format_version",
    "github_id",
    "login_alias",
    "created_at",
    "consent",
    "sync",
    "enrolled_decks",
    "rev",
    "updated_at",
)
_CONSENT_KEYS = ("version", "at", "items")
_SYNC_KEYS = ("enabled", "epoch", "at")
_DECK_KEYS = ("deck", "at")

PROFILE_ERROR_CODES = frozenset(
    {"E_SCHEMA", "E_FORMAT", "E_SIZE", "E_STALE", "E_CONSENT", "E_SYNC_OFF"}
)


class ProfileError(ValueError):
    """A ``profile.json`` or a write of it broke a contract rule.

    ``code`` is the contract's rejection code (11.3); ``field`` names the field when known.
    """

    def __init__(self, code: str, detail: str, *, field: str | None = None) -> None:
        self.code = code
        self.detail = detail
        self.field = field
        where = f"{field}: " if field else ""
        super().__init__(f"{code}: {where}{detail}")


class TransitionError(ValueError):
    """A state-machine transition is not allowed from the current state (10.2)."""


# ---------------------------------------------------------------------------
# Strict value helpers
# ---------------------------------------------------------------------------


def _err(field: str | None, detail: str, code: str = "E_SCHEMA") -> ProfileError:
    return ProfileError(code, detail, field=field)


def _is_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _int(value: object, name: str, lo: int, hi: int = 2**53 - 1) -> int:
    if not _is_int(value):
        raise _err(name, "must be an integer")
    assert isinstance(value, int)
    if not lo <= value <= hi:
        raise _err(name, f"must be between {lo} and {hi}")
    return value


def _timestamp(value: object, name: str) -> str:
    """Accept only ``YYYY-MM-DDTHH:MM:SSZ`` that is also a real calendar time."""
    if not isinstance(value, str):
        raise _err(name, "must be a string")
    match = TS_RE.fullmatch(value)
    if match is None:
        raise _err(name, "must look like 2026-12-17T01:23:45Z")
    try:
        year, month, day, hour, minute, second = (int(g) for g in match.groups())
        datetime(year, month, day, hour, minute, second)
    except ValueError:
        raise _err(name, "is not a real calendar time") from None
    return value


def format_timestamp(moment: datetime) -> str:
    """Format an aware or naive-UTC ``datetime`` in the profile timestamp form.

    An aware value is converted to UTC first, so the ``Z`` is never put on local time.
    """
    if moment.tzinfo is not None:
        moment = moment.astimezone(UTC)
    return moment.strftime("%Y-%m-%dT%H:%M:%SZ")


def _keys(obj: object, name: str, allowed: Sequence[str], strict: bool) -> Mapping[str, Any]:
    if not isinstance(obj, dict):
        raise _err(name, "must be an object")
    missing = [k for k in allowed if k not in obj]
    if missing:
        raise _err(name, f"missing keys {missing}")
    if strict:
        unknown = sorted(set(obj) - set(allowed))
        if unknown:
            raise _err(name, f"unknown keys {unknown}")
    return obj


def _consent_version(value: object, name: str) -> str:
    if not isinstance(value, str) or CONSENT_VERSION_RE.fullmatch(value) is None:
        raise _err(name, "must look like 2026-12-a")
    return value


# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Consent:
    version: str
    at: str
    items: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Sync:
    enabled: bool
    epoch: int
    at: str


@dataclass(frozen=True, slots=True)
class EnrolledDeck:
    deck: str
    at: str


@dataclass(frozen=True, slots=True)
class Profile:
    """A parsed ``profile.json``. Build changes with the transition functions below."""

    github_id: int
    login_alias: str
    created_at: str
    consent: Consent
    sync: Sync
    enrolled_decks: tuple[EnrolledDeck, ...]
    rev: int
    updated_at: str
    format_version: int = PROFILE_FORMAT_VERSION

    # -- conversion -------------------------------------------------------

    def to_dict(self) -> dict[str, Any]:
        """Return the JSON object in contract key order. Consent items use vocabulary order."""
        items = sorted(self.consent.items, key=_item_order)
        return {
            "format_version": self.format_version,
            "github_id": self.github_id,
            "login_alias": self.login_alias,
            "created_at": self.created_at,
            "consent": {"version": self.consent.version, "at": self.consent.at, "items": items},
            "sync": {
                "enabled": self.sync.enabled,
                "epoch": self.sync.epoch,
                "at": self.sync.at,
            },
            "enrolled_decks": [{"deck": d.deck, "at": d.at} for d in self.enrolled_decks],
            "rev": self.rev,
            "updated_at": self.updated_at,
        }

    def dumps(self, *, max_bytes: int = PROFILE_MAX_BYTES) -> str:
        """Serialize deterministically (2-space indent, LF, final newline).

        The object is validated first, so an invalid profile cannot be written.
        """
        data = self.to_dict()
        Profile.from_dict(data)
        text = json.dumps(data, ensure_ascii=False, indent=2) + "\n"
        if len(text.encode("utf-8")) > max_bytes:
            raise _err(None, f"profile is larger than {max_bytes} bytes", "E_SIZE")
        return text

    def to_bytes(self, *, max_bytes: int = PROFILE_MAX_BYTES) -> bytes:
        return self.dumps(max_bytes=max_bytes).encode("utf-8")

    @classmethod
    def from_dict(cls, data: object, *, strict: bool = True) -> Profile:
        """Validate a decoded JSON object.

        ``strict`` rejects unknown keys (the server side, V11: there is no free-text
        channel). With ``strict=False`` unknown keys are ignored, which is how an older app
        reads a newer file (14.2); they are dropped, never preserved.
        """
        top = _keys(data, "profile", _TOP_KEYS, strict)
        version = top["format_version"]
        if not _is_int(version) or version != PROFILE_FORMAT_VERSION:
            raise _err("format_version", f"must be {PROFILE_FORMAT_VERSION}", "E_FORMAT")
        github_id = _int(top["github_id"], "github_id", 1, 10**16 - 1)
        if GITHUB_ID_RE.fullmatch(str(github_id)) is None:  # pragma: no cover - guarded above
            raise _err("github_id", "is not a valid GitHub id")
        alias = top["login_alias"]
        if not isinstance(alias, str) or LOGIN_ALIAS_RE.fullmatch(alias) is None:
            raise _err("login_alias", "must match [A-Za-z0-9-]{1,39}")
        created_at = _timestamp(top["created_at"], "created_at")

        c = _keys(top["consent"], "consent", _CONSENT_KEYS, strict)
        raw_items = c["items"]
        if not isinstance(raw_items, list):
            raise _err("consent.items", "must be a list")
        for item in raw_items:
            if not isinstance(item, str) or item not in CONSENT_ITEMS:
                raise _err("consent.items", f"unknown consent item {item!r}")
        if len(set(raw_items)) != len(raw_items):
            raise _err("consent.items", "duplicate consent item")
        consent = Consent(
            _consent_version(c["version"], "consent.version"),
            _timestamp(c["at"], "consent.at"),
            tuple(sorted(raw_items, key=_item_order)),
        )

        s = _keys(top["sync"], "sync", _SYNC_KEYS, strict)
        if not isinstance(s["enabled"], bool):
            raise _err("sync.enabled", "must be a boolean")
        sync = Sync(s["enabled"], _int(s["epoch"], "sync.epoch", 1), _timestamp(s["at"], "sync.at"))

        raw_decks = top["enrolled_decks"]
        if not isinstance(raw_decks, list):
            raise _err("enrolled_decks", "must be a list")
        if len(raw_decks) > MAX_ENROLLED_DECKS:
            raise _err("enrolled_decks", f"at most {MAX_ENROLLED_DECKS} decks")
        decks: list[EnrolledDeck] = []
        for entry in raw_decks:
            d = _keys(entry, "enrolled_decks[]", _DECK_KEYS, strict)
            deck = d["deck"]
            if not isinstance(deck, str) or DECK_ID_RE.fullmatch(deck) is None:
                raise _err("enrolled_decks[].deck", "must be a 12 character base32 deck_id")
            decks.append(EnrolledDeck(deck, _timestamp(d["at"], "enrolled_decks[].at")))
        if len({d.deck for d in decks}) != len(decks):
            raise _err("enrolled_decks", "duplicate deck")

        return cls(
            github_id=github_id,
            login_alias=alias,
            created_at=created_at,
            consent=consent,
            sync=sync,
            enrolled_decks=tuple(decks),
            rev=_int(top["rev"], "rev", 1),
            updated_at=_timestamp(top["updated_at"], "updated_at"),
        )

    @classmethod
    def loads(
        cls,
        text: str | bytes,
        *,
        strict: bool = True,
        max_bytes: int = PROFILE_MAX_BYTES,
    ) -> Profile:
        """Parse ``profile.json`` text. Duplicate keys, NaN, a BOM and oversize input fail."""
        raw = text.encode("utf-8") if isinstance(text, str) else text
        if len(raw) > max_bytes:
            raise _err(None, f"profile is larger than {max_bytes} bytes", "E_SIZE")
        if raw.startswith(b"\xef\xbb\xbf"):
            raise _err(None, "profile starts with a byte order mark")
        try:
            decoded = raw.decode("utf-8")
        except UnicodeDecodeError:
            raise _err(None, "profile is not valid UTF-8") from None
        try:
            data = json.loads(
                decoded, object_pairs_hook=_no_duplicates, parse_constant=_no_constants
            )
        except ProfileError:
            raise
        except (ValueError, RecursionError) as exc:
            raise _err(None, f"profile is not valid JSON: {exc}") from exc
        return cls.from_dict(data, strict=strict)


def _item_order(item: str) -> int:
    return CONSENT_ITEMS.index(item)


def _no_duplicates(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key, value in pairs:
        if key in out:
            raise _err(None, f"duplicate key {key!r}")
        out[key] = value
    return out


def _no_constants(name: str) -> Any:
    raise _err(None, f"invalid JSON constant {name}")


# ---------------------------------------------------------------------------
# Consent comparison (5.1 min_consent, 10.7)
# ---------------------------------------------------------------------------


def consent_is_current(profile: Profile, min_consent: str) -> bool:
    """True when ``consent.version`` is at least ``min_consent`` (plain string order, 5.1)."""
    _consent_version(min_consent, "min_consent")
    return profile.consent.version >= min_consent


def consent_covers_all_items(profile: Profile) -> bool:
    """True when the consent lists every item in the vocabulary."""
    return set(profile.consent.items) == set(CONSENT_ITEMS)


# ---------------------------------------------------------------------------
# Write rules (5.3 write rules, V11, V13)
# ---------------------------------------------------------------------------


def check_write(
    stored: Profile | None,
    new: Profile,
    *,
    folder_id: int | str,
) -> None:
    """Check a new ``profile.json`` against the stored one (5.3 rule 3, V11).

    * ``new.github_id`` must equal the folder id.
    * ``new.rev`` must be greater than ``stored.rev``, otherwise ``E_STALE``.
    * ``sync.epoch`` never shrinks. When the stored profile has sync disabled and the new one
      has it enabled, the epoch must be greater than the stored one. Every other increase is
      accepted: the server cannot see a switch off and on that happened offline (CI-42,
      option B). The app itself raises the epoch by 1 when it switches sync on again.
    * A first submission has epoch 1 or more. A learner who consents offline and switches sync
      off and on before the first upload has epoch 2 or more (CI-42, first-submission rule).
    """
    folder = str(folder_id)
    if GITHUB_ID_RE.fullmatch(folder) is None or new.github_id != int(folder):
        raise _err("github_id", "does not match the folder id")
    if stored is None:
        if new.sync.epoch < 1:
            raise _err("sync.epoch", "a first profile has epoch 1 or more")
        return
    if stored.github_id != new.github_id:
        raise _err("github_id", "differs from the stored profile")
    if new.rev <= stored.rev:
        raise _err("rev", f"must be greater than the stored rev {stored.rev}", "E_STALE")
    step = new.sync.epoch - stored.sync.epoch
    if step < 0:
        raise _err("sync.epoch", "must not shrink")
    if not stored.sync.enabled and new.sync.enabled and step < 1:
        raise _err("sync.epoch", "must grow when sync is switched on again")


def check_accepts_events(profile: Profile | None, min_consent: str) -> None:
    """Gate for new event lines (V13, 10.7).

    No profile, an outdated consent version, or a consent that does not list every item
    gives ``E_CONSENT``. ``sync.enabled`` false gives ``E_SYNC_OFF``.
    """
    _consent_version(min_consent, "min_consent")
    if profile is None:
        raise _err("profile", "no profile with a consent", "E_CONSENT")
    if not profile.sync.enabled:
        raise _err("sync.enabled", "sync is switched off", "E_SYNC_OFF")
    if not consent_is_current(profile, min_consent):
        raise _err(
            "consent.version",
            f"{profile.consent.version} is older than {min_consent}",
            "E_CONSENT",
        )
    if not consent_covers_all_items(profile):
        raise _err("consent.items", "does not list every collected item", "E_CONSENT")


def pick_winner(a: bytes, b: bytes) -> bytes:
    """Pick the winner of two concurrently written ``profile.json`` files (5.3 rule 2).

    The larger ``rev`` wins. On a tie the later ``updated_at`` wins. On a further tie the
    file whose bytes have the larger sha256 digest wins. Identical bytes return ``a``.
    """

    def key(raw: bytes) -> tuple[int, str, bytes]:
        parsed = Profile.loads(raw, max_bytes=max(PROFILE_MAX_BYTES, len(raw)))
        return parsed.rev, parsed.updated_at, hashlib.sha256(raw).digest()

    return a if key(a) >= key(b) else b


# ---------------------------------------------------------------------------
# State machine (10.2)
# ---------------------------------------------------------------------------


class ShareState(Enum):
    """The six states of 10.2."""

    K0 = "K0"  # not consented: offline only, no profile.json
    K1 = "K1"  # sync on
    K2 = "K2"  # sync off
    K3 = "K3"  # consent renewal needed
    K4 = "K4"  # erasure requested
    K5 = "K5"  # erased


@dataclass(frozen=True, slots=True)
class Transition:
    id: str
    src: ShareState
    event: str
    dst: ShareState
    normal: bool


K0, K1, K2, K3, K4, K5 = (
    ShareState.K0,
    ShareState.K1,
    ShareState.K2,
    ShareState.K3,
    ShareState.K4,
    ShareState.K5,
)

TRANSITIONS: tuple[Transition, ...] = (
    Transition("T1", K0, "consent", K1, True),
    Transition("T2", K1, "sync_off", K2, True),
    Transition("T3", K2, "sync_on", K1, True),
    Transition("T4", K1, "consent_version_raised", K3, True),
    Transition("T5", K3, "reconsent", K1, True),
    Transition("T7", K1, "erase_request", K4, True),
    Transition("T9", K4, "erase_done", K5, True),
    Transition("T12", K5, "rejoin", K0, True),
    Transition("T6", K3, "reconsent_declined", K2, False),
    Transition("T8", K2, "erase_request", K4, False),
    Transition("T10", K4, "erase_withdrawn", K2, False),
    Transition("T11", K4, "erase_retry", K4, False),
)
"""The 12 transitions of 10.2: 8 normal (T1-T5, T7, T9, T12) and 4 failure (T6, T8, T10, T11)."""

_TABLE: Mapping[tuple[ShareState, str], Transition] = {(t.src, t.event): t for t in TRANSITIONS}


def find_transition(state: ShareState, event: str) -> Transition:
    """Return the transition of ``event`` from ``state`` or raise ``TransitionError``."""
    found = _TABLE.get((state, event))
    if found is None:
        raise TransitionError(f"event {event!r} is not allowed in state {state.value}")
    return found


def next_state(state: ShareState, event: str) -> ShareState:
    return find_transition(state, event).dst


def derive_state(
    profile: Profile | None,
    *,
    min_consent: str,
    erasure_requested: bool = False,
    roster_status: str | None = None,
) -> ShareState:
    """Work out the state from stored facts.

    K5: the roster says ``erased``. K4: an erasure request is pending. K0: no profile.
    K2: sync is off (an outdated consent does not matter while sync is off). K3: sync is on
    but the consent is older than ``min_consent``. K1: otherwise.
    """
    _consent_version(min_consent, "min_consent")
    if roster_status == "erased":
        return K5
    if erasure_requested:
        return K4
    if profile is None:
        return K0
    if not profile.sync.enabled:
        return K2
    if not consent_is_current(profile, min_consent):
        return K3
    return K1


# ---------------------------------------------------------------------------
# Transition functions: the profile each file-writing transition produces
# ---------------------------------------------------------------------------


def _bump(profile: Profile, at: str, **changes: Any) -> Profile:
    """Return the next version of ``profile``: ``rev`` + 1, ``updated_at`` = ``at``."""
    _timestamp(at, "at")
    return replace(profile, rev=profile.rev + 1, updated_at=at, **changes)


def _checked_consent(
    version: str, at: str, items: Collection[str], min_consent: str | None
) -> Consent:
    _consent_version(version, "consent.version")
    _timestamp(at, "consent.at")
    if set(items) != set(CONSENT_ITEMS) or len(set(items)) != len(list(items)):
        raise _err("consent.items", "a consent must list every item exactly once", "E_CONSENT")
    if min_consent is not None and version < _consent_version(min_consent, "min_consent"):
        raise _err("consent.version", f"{version} is older than {min_consent}", "E_CONSENT")
    return Consent(version, at, tuple(sorted(items, key=_item_order)))


def grant_consent(
    github_id: int,
    login_alias: str,
    at: str,
    *,
    version: str,
    items: Collection[str] = CONSENT_ITEMS,
    min_consent: str | None = None,
) -> Profile:
    """T1 (K0 to K1) and T12 (K5 to K0 then T1): create a profile on consent.

    The new profile has ``rev`` 1, sync enabled at epoch 1 and no decks. ``items`` must be
    the whole vocabulary; a partial consent cannot sync.
    """
    consent = _checked_consent(version, at, items, min_consent)
    profile = Profile(
        github_id=github_id,
        login_alias=login_alias,
        created_at=at,
        consent=consent,
        sync=Sync(True, 1, at),
        enrolled_decks=(),
        rev=1,
        updated_at=at,
    )
    Profile.from_dict(profile.to_dict())  # validates every field
    return profile


def turn_sync_off(profile: Profile, at: str, *, min_consent: str) -> Profile:
    """T2 (K1 to K2) and T6 (K3 to K2, re-consent declined). The epoch stays the same."""
    state = derive_state(profile, min_consent=min_consent)
    event = {K1: "sync_off", K3: "reconsent_declined"}.get(state)
    if event is None:
        raise TransitionError(f"cannot switch sync off in state {state.value}")
    return _bump(profile, at, sync=Sync(False, profile.sync.epoch, at))


def turn_sync_on(
    profile: Profile,
    at: str,
    *,
    min_consent: str,
    new_consent: Consent | None = None,
) -> Profile:
    """T3 (K2 to K1): switch sync on again. The epoch grows by 1.

    The caller must also start a new device id and seal the unsent lines (10.3). If the
    consent is older than ``min_consent`` a fresh ``new_consent`` must come with it.
    """
    state = derive_state(profile, min_consent=min_consent)
    if state is not K2:
        raise TransitionError(f"cannot switch sync on in state {state.value}")
    consent = profile.consent
    if new_consent is not None:
        consent = _checked_consent(
            new_consent.version, new_consent.at, new_consent.items, min_consent
        )
    elif not consent_is_current(profile, min_consent):
        raise TransitionError("the consent is outdated; re-consent is needed to switch sync on")
    return _bump(profile, at, consent=consent, sync=Sync(True, profile.sync.epoch + 1, at))


def reconsent(
    profile: Profile,
    at: str,
    *,
    min_consent: str,
    version: str,
    items: Collection[str] = CONSENT_ITEMS,
) -> Profile:
    """T5 (K3 to K1): the learner agrees to the new consent. Sync and epoch stay as they are."""
    state = derive_state(profile, min_consent=min_consent)
    if state is not K3:
        raise TransitionError(f"cannot re-consent in state {state.value}")
    consent = _checked_consent(version, at, items, min_consent)
    return _bump(profile, at, consent=consent)


def request_erasure(profile: Profile, at: str, *, min_consent: str) -> Profile:
    """T7 (K1 to K4) and T8 (K2 to K4): the profile as it must be while erasure is pending.

    The contract does not say what ``profile.json`` holds in K4. Because K4 returns to K2
    when the request is withdrawn (T10), sync is switched off here, so no event goes out
    while the erasure runs. If sync is already off the profile is returned unchanged.
    """
    state = derive_state(profile, min_consent=min_consent)
    if state is K2:
        return profile
    if state is K1:
        return _bump(profile, at, sync=Sync(False, profile.sync.epoch, at))
    raise TransitionError(f"cannot request erasure in state {state.value}")


def withdraw_erasure(profile: Profile, at: str) -> Profile:
    """T10 (K4 to K2): the request is withdrawn. Sync is off afterwards."""
    if not profile.sync.enabled:
        return profile
    return _bump(profile, at, sync=Sync(False, profile.sync.epoch, at))


def enroll_deck(profile: Profile, deck_id: str, at: str) -> Profile:
    """Add an enrolled deck (at most 64). Enrolling a deck twice returns the same profile."""
    if any(d.deck == deck_id for d in profile.enrolled_decks):
        return profile
    decks = (*profile.enrolled_decks, EnrolledDeck(deck_id, at))
    new = _bump(profile, at, enrolled_decks=decks)
    Profile.from_dict(new.to_dict())
    return new


def change_login_alias(profile: Profile, login_alias: str, at: str) -> Profile:
    """Record a changed GitHub login (it is only an alias, never used for checks)."""
    if login_alias == profile.login_alias:
        return profile
    new = _bump(profile, at, login_alias=login_alias)
    Profile.from_dict(new.to_dict())
    return new
