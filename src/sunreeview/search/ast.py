"""The syntax tree of the search language and its one error type."""

from __future__ import annotations

from dataclasses import dataclass


class SearchError(ValueError):
    """A search expression cannot be parsed or run. ``pos`` is a 0-based character offset."""

    code = "E_SEARCH"

    def __init__(self, message: str, pos: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.pos = pos


@dataclass(frozen=True, slots=True)
class All:
    """The empty expression: every note."""


@dataclass(frozen=True, slots=True)
class And:
    items: tuple[Node, ...]


@dataclass(frozen=True, slots=True)
class Or:
    items: tuple[Node, ...]


@dataclass(frozen=True, slots=True)
class Not:
    item: Node


@dataclass(frozen=True, slots=True)
class Text:
    """Plain text over every field. ``pattern`` is the raw text, escapes already resolved
    into a ``Pattern`` of literal and wildcard parts."""

    pattern: Pattern
    nc: bool = False
    word: bool = False


@dataclass(frozen=True, slots=True)
class Field:
    name: Pattern
    value: Pattern | None  # None: the value is a regex (``regex``)
    regex: str | None = None
    nc: bool = False


@dataclass(frozen=True, slots=True)
class Regex:
    regex: str
    pos: int = 0


@dataclass(frozen=True, slots=True)
class Deck:
    pattern: Pattern


@dataclass(frozen=True, slots=True)
class Tag:
    pattern: Pattern | None  # None: ``tag:none``


@dataclass(frozen=True, slots=True)
class NoteType:
    pattern: Pattern


@dataclass(frozen=True, slots=True)
class Card:
    number: int | None
    pattern: Pattern | None


@dataclass(frozen=True, slots=True)
class Is:
    kind: str  # new, learn, review, due, suspended, buried


@dataclass(frozen=True, slots=True)
class Flag:
    number: int


@dataclass(frozen=True, slots=True)
class Added:
    days: int


@dataclass(frozen=True, slots=True)
class Rated:
    days: int
    rating: int | None


@dataclass(frozen=True, slots=True)
class Prop:
    name: str  # ivl, due, reps, lapses, ease
    op: str
    value: float


@dataclass(frozen=True, slots=True)
class Dupe:
    notetype: str
    text: str


@dataclass(frozen=True, slots=True)
class Pattern:
    """Text with ``*`` and ``_`` wildcards. ``parts`` holds literal strings and the markers
    ``"*"`` (any run) and ``"_"`` (one character) as ``(is_wild, text)`` pairs."""

    parts: tuple[tuple[bool, str], ...]

    @property
    def has_wildcard(self) -> bool:
        return any(wild for wild, _ in self.parts)

    @property
    def literal(self) -> str:
        return "".join(text for wild, text in self.parts if not wild)


Node = (
    All
    | And
    | Or
    | Not
    | Text
    | Field
    | Regex
    | Deck
    | Tag
    | NoteType
    | Card
    | Is
    | Flag
    | Added
    | Rated
    | Prop
    | Dupe
)

CARD_LEVEL = (Card, Is, Flag, Rated, Prop)


def needs_cards(node: Node) -> bool:
    """True when a node tests card state, so a note matches through one of its cards."""
    if isinstance(node, CARD_LEVEL):
        return True
    if isinstance(node, (And, Or)):
        return any(needs_cards(n) for n in node.items)
    if isinstance(node, Not):
        return needs_cards(node.item)
    return False


def has_regex(node: Node) -> bool:
    """True when the tree runs a user regex (such a search is checked against the clock often)."""
    if isinstance(node, Regex) or (isinstance(node, Field) and node.regex is not None):
        return True
    if isinstance(node, (And, Or)):
        return any(has_regex(n) for n in node.items)
    if isinstance(node, Not):
        return has_regex(node.item)
    return False
