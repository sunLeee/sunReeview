"""Study queue: which cards to show today and in which order (Anki v3 queue builder).

Ported from Anki (commit d0d3522) rslib/src/scheduler/queue/{mod,learning,main}.rs,
queue/builder/{mod,gathering,burying,intersperser}.rs and decks/limits.rs, with Anki's
defaults: new cards gathered by deck then position and sorted by template, reviews by due
date then a seeded shuffle, new and day-learning cards mixed in among the reviews.

This module is pure. The caller passes plain ``QueueCard`` and ``QueueDeck`` values and the
clock. Suspended and buried cards are flags of the card, not queues (contract 6.4), and are
never put in the queue. The order is: intraday learning cards that are due now, the main
queue (reviews with day-learning and new cards mixed in), then intraday learning cards that
come due within the learn-ahead time.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass
from enum import Enum

from sunreeview.sched import daycount
from sunreeview.sched.f32 import f32
from sunreeview.sched.types import (
    FQ_DAY,
    FQ_LEARN,
    FQ_NEW,
    FQ_REVIEW,
    CardState,
    CardType,
    Queue,
    SchedConfig,
)

DEFAULT_LEARN_AHEAD_SECS = 1200


class Mix(Enum):
    """How a group of cards is merged into the reviews (Anki ``ReviewMix``)."""

    MIX = "mix"
    BEFORE = "before"
    AFTER = "after"


@dataclass(frozen=True, slots=True, kw_only=True)
class QueueDeck:
    """A deck as the queue sees it: its path, its preset and what was done today."""

    deck_id: str
    path: tuple[str, ...]
    cfg: SchedConfig
    new_done: int = 0
    review_done: int = 0


@dataclass(frozen=True, slots=True, kw_only=True)
class QueueCard:
    """A card as the queue sees it. ``ord`` is the template index (cloze number minus 1)."""

    card_key: str
    note_id: str
    deck_id: str
    state: CardState
    ord: int = 0
    suspended: bool = False
    buried: bool = False


@dataclass(frozen=True, slots=True)
class QueueEntry:
    """One card in the queue. ``kind`` is a ``FQ_*`` value: the queue it is shown from."""

    card_key: str
    kind: str


@dataclass(frozen=True, slots=True)
class Counts:
    new: int
    learn: int
    review: int


@dataclass(frozen=True, slots=True)
class QueueResult:
    """The ordered queue and its counts. ``next_learn_epoch`` is when the first intraday card
    that is not yet in the queue comes due (before the day ends), or None."""

    entries: tuple[QueueEntry, ...]
    counts: Counts
    next_learn_epoch: int | None


def default_seed(card_key: str, today: dt.date) -> int:
    """The shuffle seed of a card on a day: the same value as ``store.cache.card_seed``."""
    digest = hashlib.sha256((card_key + today.isoformat()).encode("utf-8")).digest()
    return int.from_bytes(digest[:8], "big") >> 1


# ---------------------------------------------------------------------------
# Limits (decks/limits.rs)
# ---------------------------------------------------------------------------


class _Limits:
    """Remaining new and review slots of one deck."""

    __slots__ = ("cap_new", "new", "review")

    def __init__(self, deck: QueueDeck, *, new_ignore_review_limit: bool) -> None:
        review = deck.cfg.review_per_day - deck.review_done
        new = deck.cfg.new_per_day - deck.new_done
        if not new_ignore_review_limit:
            review -= deck.new_done
            new = min(new, review)
        self.review = max(review, 0)
        self.new = max(new, 0)
        self.cap_new = not new_ignore_review_limit

    def decrement_review(self) -> None:
        self.review = max(self.review - 1, 0)
        if self.cap_new:
            self.new = min(self.new, self.review)

    def decrement_new(self) -> None:
        self.new = max(self.new - 1, 0)


def _is_under(path: tuple[str, ...], root: tuple[str, ...]) -> bool:
    return path[: len(root)] == root


@dataclass(frozen=True, slots=True)
class _BuryMode:
    new: bool
    review: bool
    interday: bool

    def merged(self, other: _BuryMode) -> _BuryMode:
        return _BuryMode(
            self.new or other.new, self.review or other.review, self.interday or other.interday
        )

    def buries(self, kind: str) -> bool:
        return {FQ_NEW: self.new, FQ_REVIEW: self.review, FQ_DAY: self.interday}.get(kind, False)


# ---------------------------------------------------------------------------
# Merging (builder/intersperser.rs)
# ---------------------------------------------------------------------------


def _intersperse(one: Sequence[QueueEntry], two: Sequence[QueueEntry]) -> list[QueueEntry]:
    """Spread ``two`` evenly among ``one``."""
    ratio = f32(f32(len(one) + 1) / f32(len(two) + 1))
    out: list[QueueEntry] = []
    i = j = 0
    while i < len(one) or j < len(two):
        if i < len(one) and j < len(two):
            if f32(f32(j + 1) * ratio) < f32(i + 1):
                out.append(two[j])
                j += 1
            else:
                out.append(one[i])
                i += 1
        elif i < len(one):
            out.append(one[i])
            i += 1
        else:
            out.append(two[j])
            j += 1
    return out


def _merge(reviews: list[QueueEntry], extra: list[QueueEntry], mode: Mix) -> list[QueueEntry]:
    if mode is Mix.BEFORE:
        return extra + reviews
    if mode is Mix.AFTER:
        return reviews + extra
    return _intersperse(reviews, extra)


# ---------------------------------------------------------------------------
# The builder
# ---------------------------------------------------------------------------


def build_queue(
    cards: Iterable[QueueCard],
    decks: Iterable[QueueDeck],
    *,
    now_epoch: int,
    today: dt.date,
    root_deck_id: str | None = None,
    learn_ahead_secs: int = DEFAULT_LEARN_AHEAD_SECS,
    new_mix: Mix = Mix.MIX,
    day_learn_mix: Mix = Mix.MIX,
    new_ignore_review_limit: bool = False,
    seed_for: Callable[[str, dt.date], int] = default_seed,
) -> QueueResult:
    """Build today's queue for ``root_deck_id`` and its sub decks, or for all decks.

    Limits come from each deck's preset and what was done today. A child deck is limited by
    its parents as far up as the root. The settings of the root deck (mixes) are passed in.
    Suspended and buried cards, cards of unknown decks and cards that are not due today are
    left out. ``seed_for`` must be deterministic (the default is ``store.cache.card_seed``).
    """
    deck_list = sorted(decks, key=lambda d: d.path)
    by_id = {d.deck_id: d for d in deck_list}
    if root_deck_id is not None and root_deck_id not in by_id:
        raise ValueError("unknown root deck")
    root_path = by_id[root_deck_id].path if root_deck_id is not None else ()
    active = [d for d in deck_list if _is_under(d.path, root_path)]
    limits = {
        d.deck_id: _Limits(d, new_ignore_review_limit=new_ignore_review_limit) for d in active
    }
    deck_order = {d.deck_id: i for i, d in enumerate(active)}

    # a deck's chain: itself and the parents that are active, up to the root of the study
    def chain(deck: QueueDeck) -> list[_Limits]:
        return [
            limits[p.deck_id]
            for p in active
            if len(p.path) <= len(deck.path) and deck.path[: len(p.path)] == p.path
        ]

    chains = {d.deck_id: chain(d) for d in active}

    intraday: list[tuple[QueueCard, int]] = []  # (card, due epoch)
    day_learning: list[tuple[QueueCard, int]] = []  # (card, due in days from today)
    reviews: list[tuple[QueueCard, int]] = []
    new_cards: list[QueueCard] = []
    day_cfg = active[0].cfg if active else SchedConfig()  # the rollover hour is global
    day_end = now_epoch + daycount.secs_until_rollover(now_epoch, today, day_cfg)

    for card in cards:
        if card.suspended or card.buried or card.deck_id not in limits:
            continue
        st = card.state
        if st.ty == CardType.NEW:
            new_cards.append(card)
        elif st.qu == Queue.LEARNING and isinstance(st.due, int):
            if st.due < day_end:
                intraday.append((card, st.due))
        elif st.qu in (Queue.REVIEW, Queue.DAY_LEARN) and isinstance(st.due, str):
            late = -daycount.days_until(st.due, today)
            if late >= 0:  # due today or overdue
                (reviews if st.qu == Queue.REVIEW else day_learning).append((card, late))

    # Sibling bury: a card with burying on buries the siblings gathered after it, not itself.
    seen: dict[str, _BuryMode] = {}

    def note_seen(card: QueueCard) -> _BuryMode | None:
        cfg = by_id[card.deck_id].cfg
        mine = _BuryMode(cfg.bury_new_siblings, cfg.bury_review_siblings, cfg.bury_review_siblings)
        previous = seen.get(card.note_id)
        seen[card.note_id] = mine if previous is None else previous.merged(mine)
        return previous

    # 1. intraday learning (no limits). It is gathered first so that it can bury siblings.
    for card, _ in intraday:
        note_seen(card)

    def take(card: QueueCard, *, kind: str) -> bool:
        """Apply the limits and the sibling bury of one gathered card."""
        chain_ = chains[card.deck_id]
        if any((lim.new if kind == FQ_NEW else lim.review) <= 0 for lim in chain_):
            return False
        previous = note_seen(card)
        if previous is not None and previous.buries(kind):
            return False
        for lim in chain_:
            if kind == FQ_NEW:
                lim.decrement_new()
            else:
                lim.decrement_review()
        return True

    def shuffle_key(card: QueueCard) -> int:
        return seed_for(card.card_key, today)

    # 2. interday learning, then reviews: by due date (most overdue first), then shuffled
    def by_due(group: list[tuple[QueueCard, int]]) -> list[QueueCard]:
        return [c for c, _ in sorted(group, key=lambda x: (-x[1], shuffle_key(x[0])))]

    day_taken = [c for c in by_due(day_learning) if take(c, kind=FQ_DAY)]
    review_taken = [c for c in by_due(reviews) if take(c, kind=FQ_REVIEW)]

    # 3. new cards: decks in name order, lowest position first, then stable by template
    def position(card: QueueCard) -> int:
        return card.state.due if isinstance(card.state.due, int) else 0

    new_sorted = sorted(
        new_cards, key=lambda c: (deck_order[c.deck_id], position(c), c.ord, c.card_key)
    )
    new_taken = [c for c in new_sorted if take(c, kind=FQ_NEW)]
    new_taken.sort(key=lambda c: c.ord)  # stable: keeps the gather order inside one template

    # intraday learning order: cards answered before first, then by due time
    intraday.sort(key=lambda x: (x[0].state.reps == 0, x[1], x[0].card_key))
    now_part = [QueueEntry(c.card_key, FQ_LEARN) for c, due in intraday if due <= now_epoch]
    ahead_cutoff = now_epoch + learn_ahead_secs
    ahead_part = [
        QueueEntry(c.card_key, FQ_LEARN) for c, due in intraday if now_epoch < due <= ahead_cutoff
    ]
    later = [due for _, due in intraday if due > ahead_cutoff]

    reviews_entries = [QueueEntry(c.card_key, FQ_REVIEW) for c in review_taken]
    day_entries = [QueueEntry(c.card_key, FQ_DAY) for c in day_taken]
    new_entries = [QueueEntry(c.card_key, FQ_NEW) for c in new_taken]
    main = _merge(_merge(reviews_entries, day_entries, day_learn_mix), new_entries, new_mix)

    counts = Counts(
        new=len(new_entries),
        learn=len(now_part) + len(ahead_part) + len(day_entries),
        review=len(reviews_entries),
    )
    return QueueResult(
        entries=tuple(now_part + main + ahead_part),
        counts=counts,
        next_learn_epoch=min(later) if later else None,
    )


def siblings_to_bury(
    answered: QueueCard, siblings: Iterable[QueueCard], cfg: SchedConfig
) -> list[str]:
    """The sibling cards a given answer buries for the day (the ``bs`` field of a ``rev``).

    Anki buries new siblings if ``bury_new_siblings`` is on and review and day-learning
    siblings if ``bury_review_siblings`` is on. Suspended and already buried cards, the
    answered card, and cards of other notes are skipped.
    """
    keys: list[str] = []
    for card in siblings:
        if (
            card.card_key == answered.card_key
            or card.note_id != answered.note_id
            or card.suspended
            or card.buried
        ):
            continue
        st = card.state
        if st.ty == CardType.NEW:
            hit = cfg.bury_new_siblings
        elif st.qu in (Queue.REVIEW, Queue.DAY_LEARN):
            hit = cfg.bury_review_siblings
        else:
            hit = False  # intraday learning cards are never buried
        if hit:
            keys.append(card.card_key)
    return keys
