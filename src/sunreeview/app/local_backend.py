"""The real study backend of local mode (no GitHub): files on disk, SM-2 or FSRS-6.

Layout below ``<data_dir>/local/``::

    deck/                      deck folder (notes, notetypes, decks; see ``deckstore``)
    media/                     media files by normalized name
    learners/1/                the learner folder of ``store.eventlog.LocalLayout``
        records/events/<device>/<YYYY-MM>[.pN].jsonl    the event log (source of truth)
        cache.sqlite, lock                              disposable cache, writer lock

The learner id is ``1``: local mode has no GitHub id, the contract's id pattern
(``[1-9][0-9]{0,15}``) needs a positive number, and ``1`` is the smallest one. Event lines do
not hold the id, so a later move to ``learners/<real id>/`` changes no byte of the log.

Every change of learner state is an event line (``rev``, ``ovr``, ``undo``, ``cfg``) written
with ``store.append`` (line first, then the cache). Nothing else is state: after the cache
file is deleted, the next start rebuilds the same state from the lines.

The backend is not thread safe. The server calls it one call at a time.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import os
import sqlite3
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from functools import partial
from pathlib import Path
from typing import Any

from sunreeview import events as ev
from sunreeview.app import adopt, trash
from sunreeview.app.deckstore import (
    DECK_SEP,
    CardInfo,
    DeckInfo,
    DeckNameTakenError,
    DeckStore,
    DeckStoreError,
    deck_path_of,
)
from sunreeview.app.local_actions import ActionsMixin
from sunreeview.app.notes import NotesMixin
from sunreeview.app.syncstate import DeviceInfo, SyncState
from sunreeview.events import EventError
from sunreeview.ids import new_device_id
from sunreeview.ioport.apkg.reader import ApkgReader
from sunreeview.ioport.model import (
    DEFAULT_LIMITS,
    ImportedMedia,
    ImportedPackage,
    ImportLimits,
    PackageImportError,
    PackageReader,
)
from sunreeview.ioport.tabular import detect
from sunreeview.ioport.tabular.csv_text import TextTableReader
from sunreeview.ioport.tabular.folder import FolderReader
from sunreeview.ioport.tabular.json_deck import JsonDeckReader
from sunreeview.render.engine import render_card
from sunreeview.render.types import RenderError
from sunreeview.sched import daycount
from sunreeview.sched.fsrs6 import Fsrs6Scheduler
from sunreeview.sched.labels import interval_label
from sunreeview.sched.queue import (
    QueueCard,
    QueueDeck,
    QueueResult,
    build_queue,
    siblings_to_bury,
)
from sunreeview.sched.sm2 import SM2
from sunreeview.sched.types import CardState, CardType, Queue, Rating, SchedConfig, Scheduler
from sunreeview.store import append, rebuild
from sunreeview.store import cache as ca
from sunreeview.store import contentrepo as cr
from sunreeview.store import fold as fo
from sunreeview.store.eventlog import EventLogWriter, LocalLayout, list_devices
from sunreeview.web.backend import (
    MS_MAX,
    AnswerOutcome,
    BadRequestError,
    DeckSummary,
    ImportFailedError,
    ImportNoticeInfo,
    ImportOutcome,
    NotFoundError,
    QueueCounts,
    StaleCardError,
    StudyCard,
    StudyState,
)
from sunreeview.web.deck_api import ConflictError
from sunreeview.web.paths import UnsafePathError, ensure_safe_path

LOCAL_LEARNER_ID = "1"
FSRS6 = Fsrs6Scheduler()
_DAY_SECS = 86_400
_WARNING_LIMIT = 50
EXTEND_MAX = 10_000
"""The most cards one "Study more" press can add to a daily limit."""
SAFE_TOTAL = 1_000_000
"""Ceiling of the cumulative extension of one day, far below the interoperable int range."""


@dataclass(frozen=True, slots=True)
class _Snapshot:
    """Everything one call needs, read once: the clock, the settings and the card states."""

    now_epoch: int
    today: dt.date
    cfg_values: dict[tuple[str, str], Any]
    decks: dict[str, QueueDeck]
    cards: dict[str, QueueCard]
    flags: dict[str, int]
    tokens: dict[str, str]


logger = logging.getLogger(__name__)


class LocalBackend(ActionsMixin, NotesMixin):
    """``StudyBackend`` on real files, plus the actions of the study screen."""

    def __init__(
        self,
        data_dir: Path,
        *,
        now: Callable[[], float] = time.time,
        tz_offset_minutes: int | None = None,
        import_limits: ImportLimits = DEFAULT_LIMITS,
    ) -> None:
        self._now = now
        self._tz_offset = tz_offset_minutes
        self._limits = import_limits
        local = Path(data_dir) / "local"
        self.layout = adopt.learner_layout(Path(data_dir))  # local/learners/1 or the id folder
        self.layout.data_dir.mkdir(parents=True, exist_ok=True)
        self.store = DeckStore(local / "deck", local / "media")
        self.trash_root = local / "trash"
        devices = [d for d in list_devices(self.layout.events_root) if d.startswith("d-")]
        chosen = DeviceInfo.load(self.layout.data_dir / "device.json").device_id  # sync's choice
        self.device_id = chosen or (devices[0] if devices else new_device_id())
        self._writer = EventLogWriter(
            self.layout, self.device_id, clock=lambda: int(self._now() * 1000)
        ).open()
        retimed = self._retime_future_lines()
        self._conn = _connect(self.layout.cache_path)
        self._broken: set[str] = set()
        self._card_memo: dict[str, tuple[tuple[Any, ...], QueueCard, int, str]] = {}
        self._study_root: str | None = None
        self._undo_groups: dict[int, list[int]] = {}
        self._refresh_universe()
        self._open_cache(full=retimed > 0)

    def _retime_future_lines(self) -> int:
        """Pull unsent lines back from a wrong clock before the cache is read from them.

        A clock that ran ahead leaves lines the server would reject (``E_TS``) and every
        later line stays above them. Only lines the server does not hold are rewritten. If
        a future line is already on the server, the writer refuses and the learner is left
        with a log line, not a crash. Returns how many lines were rewritten; the caller must
        then fold the cache again, because cached rows still hold the old ``ts``.
        """
        sstate = SyncState.load(self.layout.sync_state_path)
        prefix = f"events/{self.device_id}/"
        sent = {
            path[len(prefix) :]: entry.size
            for path, entry in sstate.files.items()
            if path.startswith(prefix)
        }
        try:
            count = self._writer.retime_future_lines(sent)
        except EventError as err:
            logger.warning("clock: future lines were not moved back: %s", err)
            return 0
        if count:
            logger.warning("clock: %d unsent lines were moved back to the present", count)
        return count

    # ----- lifecycle and cache --------------------------------------------------------

    def close(self) -> None:
        self._writer.close()
        self._conn.close()

    def detach(self) -> None:
        """Let go of the learner folder so that it can move (first consent, sync manager)."""
        self.close()

    def attach(self, layout: LocalLayout, device_id: str | None) -> None:
        """Open the learner folder again, maybe moved, and write on ``device_id`` from now on."""
        self.layout = layout
        self.layout.data_dir.mkdir(parents=True, exist_ok=True)
        if device_id is None:
            devices = [d for d in list_devices(self.layout.events_root) if d.startswith("d-")]
            device_id = devices[0] if devices else new_device_id()
        self.device_id = device_id
        self._writer = EventLogWriter(
            self.layout, self.device_id, clock=lambda: int(self._now() * 1000)
        ).open()
        retimed = self._retime_future_lines()
        self._conn = _connect(self.layout.cache_path)
        self._open_cache(full=retimed > 0)

    def __enter__(self) -> LocalBackend:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def _refresh_universe(self) -> None:
        self._cards = self.store.cards()
        self._by_deck: dict[str, list[str]] = {}
        for info in self._cards.values():
            self._by_deck.setdefault(info.deck_id, []).append(info.card_key)
        self._version = self.store.deck_version()
        self._broken.clear()

    def _sync_cache(self, *, full: bool = False) -> None:
        rebuild.update_cache(
            self._conn,
            self.layout.events_root,
            aliases=self.store.repo.aliases(),
            deck_cards=self._cards,
            full=full,
        )

    def _open_cache(self, *, full: bool = False) -> None:
        """First sync after the cache file is opened. A damaged file is set aside and rebuilt.

        The cache is disposable (the event files are the truth), so a file that SQLite cannot
        read must not stop the app from starting. A busy database is not damage: let it raise.
        """
        try:
            self._sync_cache(full=full)
        except sqlite3.DatabaseError as exc:
            if "locked" in str(exc) or "busy" in str(exc):
                raise
            self._conn.close()
            path = self.layout.cache_path
            os.replace(path, path.with_name(path.name + ".corrupt"))  # keep it for a look
            for suffix in ("-journal", "-wal", "-shm"):
                path.with_name(path.name + suffix).unlink(missing_ok=True)
            self._conn = _connect(path)
            self._sync_cache(full=True)

    def rebuild_cache(self) -> None:
        """Throw the cache away and fold the event files again."""
        self._sync_cache(full=True)

    def cache_digest(self) -> str:
        return ca.cache_digest(self._conn)

    def _write(self, build: Callable[[int, int], ev.Event]) -> int:
        """Append one line, then update the cache (contract 6.10 rule 5). Return its seq."""
        max_ts = self._conn.execute("SELECT max(ts) FROM events").fetchone()[0]
        out = append.append_new_and_update_cache(
            self._writer,
            build,
            self._conn,
            max_cached_ts=max_ts,
            aliases=self.store.repo.aliases(),
            deck_cards=self._cards,
        )
        if out.cache_error is not None:
            self._sync_cache()  # the line is safe in its file; catch the cache up (or raise)
        return out.appended.seq

    # ----- time and settings ----------------------------------------------------------

    def _offset_minutes(self, now_epoch: int) -> int:
        if self._tz_offset is not None:
            return self._tz_offset
        moment = dt.datetime.fromtimestamp(now_epoch).astimezone()
        offset = moment.utcoffset()
        return int(offset.total_seconds() // 60) if offset is not None else 0

    def _cfg_values(self) -> dict[tuple[str, str], Any]:
        return {
            (key, scope): json.loads(val)
            for key, scope, val in self._conn.execute("SELECT key, scope, val FROM cfg")
        }

    @staticmethod
    def _pick(values: dict[tuple[str, str], Any], key: str, deck_id: str | None, default: Any):
        for scope in (f"d:{deck_id}" if deck_id else "", "all"):
            if scope and (key, scope) in values:
                return values[(key, scope)]
        return default

    def _sched_cfg(
        self,
        values: dict[tuple[str, str], Any],
        offset: int,
        deck_id: str | None,
        extend: tuple[int, int] = (0, 0),
    ) -> SchedConfig:
        base = SchedConfig()
        params = self._pick(values, "fsrs_params", deck_id, ())
        new_limit = self._pick(values, "new_limit", deck_id, base.new_per_day)
        review_limit = self._pick(values, "review_limit", deck_id, base.review_per_day)
        return replace(
            base,
            rollover_hour=values.get(("rollover", "all"), base.rollover_hour),
            utc_offset_min=offset,
            fsrs_enabled=bool(values.get(("fsrs", "all"), False)),
            desired_retention=self._pick(values, "dr", deck_id, base.desired_retention),
            fsrs_params=tuple(params or ()),
            new_per_day=new_limit + extend[0],
            review_per_day=review_limit + extend[1],
        )

    def set_option(self, key: str, scope: str, val: ev.CfgVal) -> None:
        """Write a ``cfg`` line (contract 6.7), for example ``("fsrs", "all", True)``."""
        self._write(lambda seq, ts: ev.Cfg(seq=seq, ts=ts, key=key, scope=scope, val=val))

    @staticmethod
    def _scheduler(cfg: SchedConfig) -> Scheduler:
        return FSRS6 if cfg.fsrs_enabled else SM2

    # ----- snapshot -------------------------------------------------------------------

    def _snapshot(self) -> _Snapshot:
        now_epoch = int(self._now())
        offset = self._offset_minutes(now_epoch)
        values = self._cfg_values()
        today = daycount.learner_today(now_epoch, self._sched_cfg(values, offset, None))
        day = today.isoformat()
        done: dict[tuple[str, str], int] = {}
        for deck, bucket, n in self._conn.execute(
            "SELECT deck, bucket, n FROM deck_day WHERE day = ?", (day,)
        ):
            done[(deck, bucket)] = n
        extend = {
            deck: (new, rev)
            for deck, new, rev in self._conn.execute(
                "SELECT deck, new, rev FROM ext WHERE day = ?", (day,)
            )
        }
        decks: dict[str, QueueDeck] = {}
        for info in self.store.decks.values():
            sub = [d for d in self.store.decks.values() if d.path[: len(info.path)] == info.path]
            decks[info.deck_id] = QueueDeck(
                deck_id=info.deck_id,
                path=info.path,
                cfg=self._sched_cfg(values, offset, info.deck_id, extend.get(info.deck_id, (0, 0))),
                new_done=sum(done.get((d.deck_id, "new"), 0) for d in sub),
                review_done=sum(done.get((d.deck_id, "review"), 0) for d in sub),
            )
        rows = {
            key: (sched, susp, bury_day, flag, reps, lapses, ver)
            for key, sched, susp, bury_day, flag, reps, lapses, ver in self._conn.execute(
                "SELECT card_key, sched, susp, bury_day, flag, reps, lapses, has_state FROM cards"
            )
        }
        cards: dict[str, QueueCard] = {}
        flags: dict[str, int] = {}
        tokens: dict[str, str] = {}
        memo: dict[str, tuple[tuple[Any, ...], QueueCard, int, str]] = {}
        for key, info in self._cards.items():
            if key in self._broken:
                continue
            sched, susp, bury_day, flag, reps, lapses, _ = rows.get(
                key, (None, None, None, None, 0, 0, 0)
            )
            # Everything the card below is built from. While it is equal the card is too, so
            # an answer rebuilds only the cards it changed, whatever wrote the cache.
            pos = None if sched else self.store.notes[info.note_id].note.pos
            sig = (info, pos, sched, susp, bury_day == day, flag, reps, lapses)
            known = self._card_memo.get(key)
            if known is not None and known[0] == sig:
                memo[key] = known
                cards[key], flags[key], tokens[key] = known[1:]
                continue
            if sched:
                state = CardState.from_after(json.loads(sched), reps=reps, lapses=lapses)
            else:
                state = CardState.new_card(pos)
                if reps or lapses:  # a card forgotten back to new keeps its counters
                    state = replace(state, reps=reps, lapses=lapses)
            card = QueueCard(
                card_key=key,
                note_id=info.note_id,
                deck_id=info.deck_id,
                state=state,
                ord=info.ord,
                suspended=bool(susp),
                buried=bury_day == day,
            )
            token = f"{reps}.{_short(sched or 'new')}"
            memo[key] = (sig, card, flag or 0, token)
            cards[key], flags[key], tokens[key] = card, flag or 0, token
        self._card_memo = memo
        return _Snapshot(now_epoch, today, values, decks, cards, flags, tokens)

    def _queue(self, snap: _Snapshot, root: str | None) -> QueueResult:
        if root is None:
            members = list(snap.cards.values())
        else:
            path = snap.decks[root].path
            keep = {d.deck_id for d in snap.decks.values() if d.path[: len(path)] == path}
            members = [c for c in snap.cards.values() if c.deck_id in keep]
        return build_queue(
            members,
            snap.decks.values(),
            now_epoch=snap.now_epoch,
            today=snap.today,
            root_deck_id=root,
        )

    def _prepare_state(self, state: CardState, cfg: SchedConfig) -> CardState:
        """FSRS needs a memory state. A card learned under SM-2 gets one from its interval."""
        if cfg.fsrs_enabled and state.ty != CardType.NEW and (state.s is None or state.d is None):
            return replace(state, s=float(max(state.ivl, 1)), d=5.0)
        return state

    def _require_deck(self, deck_id: str | None) -> None:
        if deck_id is not None and deck_id not in self.store.decks:
            raise NotFoundError("There is no such deck.")

    def _require_card(self, card_id: str) -> CardInfo:
        info = self._cards.get(card_id)
        if info is None:
            raise NotFoundError("There is no such card.")
        return info

    # ----- StudyBackend ---------------------------------------------------------------

    def stats(self, deck: str | None) -> dict[str, Any]:
        """Learner statistics for ``/api/stats`` (``None``: every deck).

        Reads through its own connection: the stats route runs on another worker thread.
        """
        from sunreeview.stats.learner import learner_stats

        if deck is not None and deck not in {d.deck_id for d in self.list_decks()}:
            raise NotFoundError("There is no deck with that id.")
        day, offset = self._day_off()
        conn = ca.connect(self.layout.cache_path)
        try:
            return learner_stats(conn, day, offset, deck=deck, live_cards=self._cards.keys())
        finally:
            conn.close()

    def list_decks(self) -> list[DeckSummary]:
        snap = self._snapshot()
        result = []
        for info in sorted(self.store.decks.values(), key=lambda d: d.path):
            queue = self._queue(snap, info.deck_id)
            counts = QueueCounts(
                new=queue.counts.new, learn=queue.counts.learn, review=queue.counts.review
            )
            keep = self._subtree(snap, info.deck_id)
            total = sum(1 for c in snap.cards.values() if c.deck_id in keep)
            left = counts.new + counts.learn + counts.review
            result.append(
                DeckSummary(
                    deck_id=info.deck_id,
                    name=info.name,
                    path=info.path,
                    counts=counts,
                    total_cards=total,
                    next_due_label=None if left else self._next_due(snap, info.deck_id),
                )
            )
        return result

    @staticmethod
    def _subtree(snap: _Snapshot, root: str | None) -> set[str]:
        if root is None:
            return set(snap.decks)
        path = snap.decks[root].path
        return {d.deck_id for d in snap.decks.values() if d.path[: len(path)] == path}

    def _next_due(self, snap: _Snapshot, root: str | None) -> str | None:
        """When the next card of a finished deck comes back, as a label (``None``: never)."""
        keep = self._subtree(snap, root)
        best: int | None = None
        for card in snap.cards.values():
            if card.deck_id not in keep or card.suspended:
                continue
            st = card.state
            if st.ty == CardType.NEW:
                continue
            if st.qu == Queue.LEARNING and isinstance(st.due, int):
                secs = max(st.due - snap.now_epoch, 60)
            elif isinstance(st.due, str):
                days = daycount.days_until(st.due, snap.today)
                if days <= 0 and not card.buried:
                    continue
                secs = max(days, 1) * _DAY_SECS
            else:
                continue
            best = secs if best is None else min(best, secs)
        return None if best is None else interval_label(best)

    def next_card(self, deck_id: str | None = None) -> StudyState:
        self._require_deck(deck_id)
        self._study_root = deck_id
        while True:
            snap = self._snapshot()
            queue = self._queue(snap, deck_id)
            counts = QueueCounts(
                new=queue.counts.new, learn=queue.counts.learn, review=queue.counts.review
            )
            if not queue.entries:
                return StudyState(
                    card=None, counts=counts, next_due_label=self._next_due(snap, deck_id)
                )
            entry = queue.entries[0]
            try:
                card = self._study_card(snap, entry.card_key, entry.kind)
            except RenderError:
                self._broken.add(entry.card_key)  # X3: skip a card that cannot be rendered
                continue
            return StudyState(card=card, counts=counts, next_due_label=None)

    def _study_card(self, snap: _Snapshot, key: str, kind: str) -> StudyCard:
        info = self._cards[key]
        qcard = snap.cards[key]
        deck = self.store.decks[info.deck_id]
        rnote, nt = self.store.render_note(self.store.notes[info.note_id])
        rendered = render_card(rnote, nt, info.ord, deck_name=deck.name)
        cfg = snap.decks[info.deck_id].cfg
        state = self._prepare_state(qcard.state, cfg)
        intervals = self._scheduler(cfg).preview_intervals(state, snap.now_epoch, snap.today, cfg)
        return StudyCard(
            card_id=key,
            deck_id=info.deck_id,
            deck_name=deck.name,
            queue=kind,
            question_html=rendered.question_html,
            answer_html=rendered.answer_html,
            css=rendered.css,
            intervals=intervals,
            card_token=snap.tokens[key],
            warnings=rendered.warnings,
        )

    def answer(self, card_id: str, rating: Rating, *, ms: int, card_token: str) -> AnswerOutcome:
        try:
            rating = Rating(rating)
        except ValueError:
            raise BadRequestError("rating must be 1 to 4.") from None
        if isinstance(ms, bool) or not isinstance(ms, int) or not 0 <= ms <= MS_MAX:
            raise BadRequestError("ms is out of range.")
        info = self._require_card(card_id)
        snap = self._snapshot()
        qcard = snap.cards.get(card_id)
        if qcard is None:
            raise NotFoundError("There is no such card.")
        if card_token != snap.tokens[card_id]:
            raise StaleCardError("The card changed. Reload it.")
        cfg = snap.decks[info.deck_id].cfg
        state = self._prepare_state(qcard.state, cfg)
        result = self._scheduler(cfg).answer(
            state,
            rating,
            snap.now_epoch,
            snap.today,
            cfg,
            fuzz_seed=ca.card_seed(card_id, snap.today.isoformat()),
        )
        siblings = [
            c for c in snap.cards.values() if c.note_id == info.note_id and c.card_key != card_id
        ]
        buried = siblings_to_bury(qcard, siblings, cfg)
        extra = result.rev_extra
        after = ev.After(**result.after)
        day, off = snap.today.isoformat(), cfg.utc_offset_min
        version = self._version
        parent = self._last_sched_writer(card_id)

        def build(seq: int, ts: int) -> ev.Rev:
            return ev.Rev(
                seq=seq,
                ts=ts,
                card=card_id,
                rating=int(rating),
                rk=extra["rk"],
                ms=ms,
                ivl=extra["ivl"],
                lastivl=extra["lastivl"],
                fac=extra["fac"],
                sched=extra["sched"],
                fq=extra["fq"],
                did=info.deck_id,
                rr=extra.get("rr"),
                day=day,
                off=off,
                cv=version,
                bs=tuple(k.split("-", 1)[1] for k in buried) or None,
                lk=extra.get("lk"),
                pe=parent,
                after=after,
            )

        seq = self._write(build)
        return AnswerOutcome(
            card_id=card_id,
            rating=rating,
            next_due_label=result.next_due_label,
            event_id=f"{self.device_id}:{seq}",
            next=self.next_card(self._root_for(info.deck_id)),
        )

    def _last_sched_writer(self, card_key: str) -> str | None:
        """Event id of the last effective schedule write of the card that this device knows.

        This is the ``pe`` of the next schedule write (contract 6.3). The fold records a fork
        when ``pe`` differs from its own last writer, so a missing ``pe`` would make every
        second answer of a card count as a concurrent one (7.6).
        """
        aliases = self.store.repo.aliases()
        cancelled: dict[str, list[tuple[int, int]]] = {}
        for dev, lo, hi in self._conn.execute("SELECT device, lo, hi FROM cancel"):
            cancelled.setdefault(dev, []).append((lo, hi))
        best: tuple[int, bytes, int] | None = None
        best_id: str | None = None
        rows = self._conn.execute(
            "SELECT e.device, e.seq, e.ts, e.body FROM evgroup g JOIN events e"
            " ON e.file_id = g.file_id AND e.line_no = g.line_no"
            " WHERE g.grp = ? AND e.k IN ('rev', 'ovr')",
            (fo.GROUP_SEP.join(("c", card_key)),),
        )
        for dev, seq, ts, body in rows:
            if any(lo <= seq <= hi for lo, hi in cancelled.get(dev, ())):
                continue
            line = json.loads(body)
            if line.get("after") is None:
                continue  # a rev without a schedule, or an override that is not a sched write
            if line["k"] == "rev" and aliases.resolve_card(line["card"]) != card_key:
                continue  # a sibling's answer that only buried this card
            if line["k"] == "ovr" and line.get("op") != "sched":
                continue
            key = (ts, dev.encode("ascii"), seq)
            if best is None or key > best:
                best, best_id = key, f"{dev}:{seq}"
        return best_id

    def _root_for(self, deck_id: str) -> str | None:
        """The deck the learner is studying, if it still holds this card's deck."""
        root = self._study_root
        if root is not None and root in self.store.decks:
            path = self.store.decks[root].path
            if self.store.decks[deck_id].path[: len(path)] == path:
                return root
            return deck_id
        return None if root is None else deck_id

    def media_path(self, name: str) -> Path:
        try:
            stored = cr.normalize_media_name(name)
            target = ensure_safe_path(self.store.media_root, stored)
        except (cr.RepoPathError, UnsafePathError):
            raise NotFoundError("There is no such media file.") from None
        if not target.is_file():
            raise NotFoundError("There is no such media file.")
        return target

    def add_media(self, name: str, data: bytes) -> None:
        """Store an uploaded file (``web.media_api.MediaBackend``); the name is its sha1."""
        sha1 = hashlib.sha1(data, usedforsecurity=False).hexdigest()
        self.store.put_media(ImportedMedia(name, None, data, len(data), sha1))

    # ----- import ---------------------------------------------------------------------

    def _reader_for(self, path: Path) -> PackageReader:
        kind = detect.detect(path)
        if kind == detect.KIND_APKG:
            return ApkgReader()  # type: ignore[return-value]  # protocol 'extensions' is mutable
        if kind == detect.KIND_TABLE:
            return TextTableReader()  # type: ignore[return-value]  # protocol 'extensions' is mutable
        if kind == detect.KIND_JSON:
            return JsonDeckReader()  # type: ignore[return-value]  # protocol 'extensions' is mutable
        if kind == detect.KIND_FOLDER:
            return FolderReader(ApkgReader())  # type: ignore[arg-type]  # protocol 'extensions' is mutable
        raise ImportFailedError(
            "This file type cannot be imported.",
            detail={"code": "E_FORMAT", "source_ref": path.name},
        )

    def import_file(self, path: Path) -> ImportOutcome:
        path = Path(path)
        reader = self._reader_for(path)
        try:
            package = reader.read(path, self._limits)
        except PackageImportError as exc:
            raise ImportFailedError(
                str(exc), detail={"code": exc.code, "source_ref": exc.source_ref}
            ) from exc
        with package:
            outcome = self._write_package(package)
        self._refresh_universe()
        self._sync_cache()
        return outcome

    def _write_package(self, package: ImportedPackage) -> ImportOutcome:
        warnings = [
            ImportNoticeInfo(code=w.code, message=w.message, source_ref=w.source_ref)
            for w in package.warnings
        ]

        def notice(code: str, message: str, ref: str | None = None) -> None:
            warnings.append(ImportNoticeInfo(code=code, message=message, source_ref=ref))

        added = skipped = updated = media_added = 0
        for item in package.media:
            try:
                if self.store.put_media(item):
                    media_added += 1
            except DeckStoreError as exc:
                notice("W_MEDIA_SKIPPED", f"media file skipped: {exc}", item.name)
        notetype_ids: dict[str, str] = {}
        for nt in package.notetypes:
            notetype_ids[nt.key] = self.store.ensure_notetype(nt)
        deck_names: dict[tuple[str, ...], DeckInfo] = {}
        for deck in package.decks:
            info = self.store.ensure_deck(deck.path, deck.description)
            deck_names[info.path] = info
        for imp in package.notes:
            ntid = notetype_ids.get(imp.notetype_key)
            if ntid is None:
                skipped += 1
                notice("W_NOTE_SKIPPED", "the note has an unknown notetype", imp.source_ref)
                continue
            try:
                path = deck_path_of(imp.deck_path)
                deck = deck_names.get(path) or self.store.ensure_deck(path)
                deck_names[deck.path] = deck
                outcome, replaced = self.store.put_note(imp, ntid, deck)
                if replaced:
                    notice("W_GUID_REPLACED", "the note had no usable guid", imp.source_ref)
            except (DeckStoreError, PackageImportError) as exc:
                skipped += 1
                notice("W_NOTE_SKIPPED", f"note skipped: {exc}", imp.source_ref)
                continue
            if outcome == "added":
                added += 1
            elif outcome == "updated":
                updated += 1
            else:
                skipped += 1
        return ImportOutcome(
            source_format=package.source_format,
            decks=tuple(sorted(d.name for d in deck_names.values())),
            notes_added=added,
            notes_skipped=skipped,
            notes_updated=updated,
            media_added=media_added,
            warnings=tuple(warnings[:_WARNING_LIMIT]),
        )

    # ----- shared by the action methods (``app.local_actions``) and the note editor ----------

    def _override(self, op: str, tgt: str, val: Any, **extra: Any) -> int:
        """Append one ``ovr`` line and return its seq.

        A schedule write names the sched write it replaces in ``pe`` (7.6).
        """
        if op == "sched" and "pe" not in extra:
            extra["pe"] = self._last_sched_writer(tgt)
        return self._write(lambda seq, ts: ev.Ovr(seq=seq, ts=ts, op=op, tgt=tgt, val=val, **extra))

    def extend_limits(self, deck_id: str | None, *, new: int = 0, rev: int = 0) -> dict[str, Any]:
        """Raise today's new and review limits of a deck and its sub decks ("Study more").

        ``deck_id`` ``None`` means every deck. The extension is cumulative for the day, so
        a second call adds to the first. One ``ovr extend`` line per deck (contract 6.5 and
        7.5), written as one undo step: the study screen's undo takes all of them back.
        """
        for name, value in (("new", new), ("rev", rev)):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 <= value <= EXTEND_MAX
            ):
                raise BadRequestError(f"{name} must be a whole number from 0 to {EXTEND_MAX}.")
        if new == 0 and rev == 0:
            raise BadRequestError("Choose how many cards to add.")
        if deck_id is None:
            deck_ids = sorted(self.store.decks)
        else:
            self._require_deck(deck_id)
            deck_ids = [d.deck_id for d in self.store.subtree(deck_id)]
        day, off = self._day_off()
        have = {
            deck: (n, r)
            for deck, n, r in self._conn.execute(
                "SELECT deck, new, rev FROM ext WHERE day = ?", (day,)
            )
        }
        seqs = []
        for deck in deck_ids:
            old_new, old_rev = have.get(deck, (0, 0))
            total = ev.ExtendVal(
                new=min(old_new + new, SAFE_TOTAL), rev=min(old_rev + rev, SAFE_TOTAL)
            )
            seqs.append(self._override("extend", deck, total, day=day, off=off))
        self._write_group(seqs)
        return {"decks": len(deck_ids), "new": new, "rev": rev}

    def _day_off(self) -> tuple[str, int]:
        now_epoch = int(self._now())
        offset = self._offset_minutes(now_epoch)
        cfg = self._sched_cfg(self._cfg_values(), offset, None)
        return daycount.learner_today(now_epoch, cfg).isoformat(), offset

    def _state_of(self, card_id: str) -> tuple[_Snapshot, CardState]:
        snap = self._snapshot()
        qcard = snap.cards.get(card_id)
        if qcard is None:
            raise NotFoundError("There is no such card.")
        return snap, qcard.state

    # ----- deck management (the optional ``DeckManagementBackend``) --------------------
    # The event log is never rewritten. A deleted deck leaves the queue because its cards
    # are no longer in ``self._cards`` (orphan cards, contract 7.8); their lines stay.

    def _reload_decks(self) -> None:
        self.store.reload()
        self._refresh_universe()
        self._sync_cache()

    def delete_deck(self, deck_id: str) -> dict[str, Any]:
        """Move the deck, its sub decks and their notes to the trash. History stays."""
        self._require_deck(deck_id)
        decks = trash.decks_of(self.store, deck_id)
        in_tree = {d.deck_id for d in decks}
        notes = sum(1 for e in self.store.notes.values() if e.deck_id in in_tree)
        cards = sum(1 for c in self._cards.values() if c.deck_id in in_tree)
        # A note lives in exactly one deck folder, so nothing outside the tree loses a note.
        try:
            entry = trash.move_to_trash(
                self.trash_root,
                self.store.repo.root / "decks",
                decks,
                notes=notes,
                deleted_at=dt.datetime.fromtimestamp(self._now(), dt.UTC),
            )
        except trash.TrashError as exc:
            raise BadRequestError("The deck could not be moved to the trash.") from exc
        self._reload_decks()
        if self._study_root in in_tree:
            self._study_root = None
        return {
            "trash_id": entry.trash_id,
            "name": entry.name,
            "decks": len(decks),
            "notes": notes,
            "cards": cards,
        }

    def list_trash(self) -> list[dict[str, Any]]:
        return [e.to_dict() for e in trash.list_entries(self.trash_root)]

    def restore_trash(self, trash_id: str) -> dict[str, Any]:
        try:
            result = trash.restore(self.store, self.trash_root, trash_id)
        except trash.TrashNotFoundError:
            raise NotFoundError("There is no such trash item.") from None
        except trash.TrashBrokenError:
            raise BadRequestError("This trash item cannot be restored.") from None
        except (trash.TrashError, DeckStoreError, OSError) as exc:
            raise BadRequestError("The trash item could not be restored.") from exc
        self._reload_decks()
        return result.to_dict()

    def purge_trash(self, trash_id: str) -> dict[str, Any]:
        """Remove one trash item. Only the trash folder changes; the log is not touched."""
        try:
            trash.purge(self.trash_root, trash_id)
        except trash.TrashNotFoundError:
            raise NotFoundError("There is no such trash item.") from None
        except OSError as exc:
            raise BadRequestError("The trash item could not be removed.") from exc
        return {"trash_id": trash_id}

    def rename_deck(self, deck_id: str, new_name: str) -> dict[str, Any]:
        """Rename a deck. ``A::B`` moves it below ``A``. Sub decks follow."""
        self._require_deck(deck_id)
        path = tuple(p.strip() for p in new_name.split(DECK_SEP))
        if not path or not all(path):
            raise BadRequestError("The name must not have an empty part.")
        try:
            info = self.store.rename_deck(deck_id, path)
        except DeckNameTakenError as exc:
            raise ConflictError("A deck with this name already exists.") from exc
        except DeckStoreError as exc:
            raise BadRequestError(str(exc)) from exc
        return {"deck_id": info.deck_id, "name": info.name}

    def reset_deck(self, deck_id: str) -> dict[str, Any]:
        """Make all cards of the deck and its sub decks new again (the ``forget`` override).

        One ``ovr`` line per card that has progress, then one cache update for all of them.
        """
        self._require_deck(deck_id)
        snap = self._snapshot()
        in_tree = {d.deck_id for d in self.store.subtree(deck_id)}
        todo = [
            c
            for c in snap.cards.values()
            if c.deck_id in in_tree
            and (c.state.ty != CardType.NEW or c.state.reps or c.state.lapses)
        ]
        max_ts = self._conn.execute("SELECT max(ts) FROM events").fetchone()[0]
        val = ev.SchedVal(why="forget", rc=True)
        try:
            for card in sorted(todo, key=lambda c: c.card_key):
                pos = self.store.notes[card.note_id].note.pos
                after = ev.After(ty=0, qu=0, due=pos, ivl=0, fac=0, left=0, s=None, d=None, pos=pos)
                parent = self._last_sched_writer(card.card_key)  # the cache is not updated yet
                self._writer.append_new(
                    partial(_forget_event, card.card_key, val, after, parent), max_cached_ts=max_ts
                )
        finally:
            self._sync_cache()
        return {"cards_reset": len(todo)}


def _forget_event(
    card_key: str, val: ev.SchedVal, after: ev.After, parent: str | None, seq: int, ts: int
) -> ev.Ovr:
    return ev.Ovr(seq=seq, ts=ts, op="sched", tgt=card_key, val=val, pe=parent, after=after)


def _connect(path: Path) -> sqlite3.Connection:
    """Open the cache like ``store.cache.connect`` but usable from the server's worker threads.

    The server calls the backend from a thread pool, one call at a time, so one connection
    may move between threads as long as two calls never overlap.
    """
    conn = sqlite3.connect(str(path), isolation_level=None, check_same_thread=False)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.create_function("sr_note_of", 1, ca._sql_note_of, deterministic=True)
    conn.create_function("sr_seed", 2, ca._sql_seed, deterministic=True)
    return conn


def _short(text: str) -> str:
    return hashlib.sha1(text.encode("utf-8"), usedforsecurity=False).hexdigest()[:10]
