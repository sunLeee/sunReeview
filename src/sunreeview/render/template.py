"""Anki card template syntax: lexer, parser and renderer.

Ported from Anki rslib/src/template.rs (commit d0d3522): the handlebar lexer (including the
legacy ``{{=<% %>=}}`` syntax and comments), the parser, ``field_is_empty`` and the rendering
rules for conditionals and replacements. The lexer is a linear scanner instead of nom.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from functools import lru_cache

from sunreeview.render.filters import FilterContext, apply_filters
from sunreeview.render.textutil import MAX_NESTING, MAX_TEMPLATE_CHARS, Budget
from sunreeview.render.types import RenderError

COMMENT_START = "<!--"
COMMENT_END = "-->"
ALT_DIRECTIVE = "{{=<% %>=}}"


@dataclass(frozen=True, slots=True)
class Text:
    text: str


@dataclass(frozen=True, slots=True)
class Replacement:
    key: str
    filters: tuple[str, ...]  # order of application


@dataclass(frozen=True, slots=True)
class Conditional:
    key: str
    negated: bool
    children: tuple[Node, ...]


Node = Text | Replacement | Conditional


def _classify(inner: str) -> tuple[str, str, tuple[str, ...]]:
    """Return (kind, key, filters). Kind is one of repl, open, neg, close."""
    start = inner.lstrip("{").strip()
    if len(start.encode()) >= 2:
        if start[0] == "#":
            return "open", start[1:].lstrip(), ()
        if start[0] == "/":
            return "close", start[1:].lstrip(), ()
        if start[0] == "^":
            return "neg", start[1:].lstrip(), ()
    parts = start.split(":")
    return "repl", parts[-1], tuple(reversed(parts[:-1]))


def _tokens(template: str):
    """Yield (kind, a, b): ("text", s), ("comment", s) or (kind, key, filters)."""
    start_tag, end_tag = "{{", "}}"
    stripped = template.lstrip()
    if stripped.startswith(ALT_DIRECTIVE):
        while stripped.startswith(ALT_DIRECTIVE):
            stripped = stripped[len(ALT_DIRECTIVE) :]
        template = stripped
        start_tag, end_tag = "<%", "%>"
    pos = 0
    length = len(template)
    next_tag = next_comment = -2  # -2: not searched yet, -1: none left
    tag_end = comment_end = 0
    while pos < length:
        if next_tag != -1 and next_tag < pos:
            next_tag = template.find(start_tag, pos)
            if next_tag >= 0:
                tag_end = template.find(end_tag, next_tag + len(start_tag))
                if tag_end < 0:
                    next_tag = -1  # no closing tag anywhere after this point
        if next_comment != -1 and next_comment < pos:
            next_comment = template.find(COMMENT_START, pos)
            if next_comment >= 0:
                comment_end = template.find(COMMENT_END, next_comment + len(COMMENT_START))
                if comment_end < 0:
                    next_comment = -1
        candidates = [p for p in (next_tag, next_comment) if p >= 0]
        if not candidates:
            yield "text", template[pos:], ()
            return
        first = min(candidates)
        if first > pos:
            yield "text", template[pos:first], ()
            pos = first
        if first == next_tag:
            inner = template[first + len(start_tag) : tag_end]
            pos = tag_end + len(end_tag)
            yield (*_classify(inner),)
        else:
            inner = template[first + len(COMMENT_START) : comment_end]
            pos = comment_end + len(COMMENT_END)
            yield "comment", inner, ()


def _fail(message: str, code: str = "E_TEMPLATE") -> RenderError:
    return RenderError(message, code=code)


@lru_cache(maxsize=512)
def parse_template(template: str) -> tuple[Node, ...]:
    """Parse a template. Raise ``RenderError`` (E_TEMPLATE or E_LIMIT) if it is broken."""
    if len(template) > MAX_TEMPLATE_CHARS:
        raise _fail("template is too large", "E_LIMIT")
    # Each frame: (key, negated, nodes of that conditional).
    stack: list[tuple[str, bool, list[Node]]] = [("", False, [])]
    for kind, key, filters in _tokens(template):
        nodes = stack[-1][2]
        if kind == "text":
            nodes.append(Text(key))
        elif kind == "comment":
            nodes.append(Text(f"{COMMENT_START}{key}{COMMENT_END}"))
        elif kind == "repl":
            nodes.append(Replacement(key, filters))
        elif kind in ("open", "neg"):
            if len(stack) > MAX_NESTING:
                raise _fail("conditionals are nested too deeply", "E_LIMIT")
            stack.append((key, kind == "neg", []))
        else:  # close
            if len(stack) == 1:
                raise _fail(
                    f"Found '{{{{/{key}}}}}', but missing '{{{{#{key}}}}}' or '{{{{^{key}}}}}'"
                )
            open_key, negated, children = stack[-1]
            if open_key != key:
                raise _fail(f"Found '{{{{/{key}}}}}', but expected '{{{{/{open_key}}}}}'")
            stack.pop()
            stack[-1][2].append(Conditional(open_key, negated, tuple(children)))
    if len(stack) > 1:
        raise _fail(f"Missing '{{{{/{stack[-1][0]}}}}}'")
    return tuple(stack[0][2])


def template_renders_with_fields(nodes: tuple[Node, ...], nonempty: set[str]) -> bool:
    """True if the template shows something when only ``nonempty`` fields have content."""
    return not _template_is_empty(nodes, nonempty)


def _template_is_empty(nodes: tuple[Node, ...], nonempty: set[str]) -> bool:
    for node in nodes:
        if isinstance(node, Text):
            continue
        if isinstance(node, Replacement):
            if node.key in nonempty:
                return False
        elif isinstance(node, Conditional):
            present = node.key in nonempty
            if node.negated == present:  # a branch that is not taken
                continue
            if not _template_is_empty(node.children, nonempty):
                return False
    return True


_CLOZE_COND = re.compile(r"c[0-9]+")


def is_cloze_conditional(key: str) -> bool:
    return _CLOZE_COND.fullmatch(key) is not None


@dataclass(slots=True)
class RenderState:
    """Everything one template needs: field texts, the side and the work budget."""

    fields: Mapping[str, str]
    nonempty: set[str]
    filter_ctx: FilterContext
    budget: Budget
    front_marker: str  # stands in for {{FrontSide}} on the answer side


def _no_such_field(key: str, filters: tuple[str, ...]) -> RenderError:
    shown = ":".join([*reversed(filters), ""])
    return _fail(f"Found '{{{{{shown}{key}}}}}', but there is no field called '{key}'")


def _check_branch(nodes: tuple[Node, ...], state: RenderState) -> None:
    """Check keys in a branch that is not rendered, so a typo is not hidden."""
    for node in nodes:
        if isinstance(node, Replacement):
            if node.key == "FrontSide" or (not node.key and node.filters):
                continue
            if node.key not in state.fields:
                raise _no_such_field(node.key, node.filters)
        elif isinstance(node, Conditional):
            _check_condition(node, state)
            _check_branch(node.children, state)


def _check_condition(node: Conditional, state: RenderState) -> bool:
    key = node.key
    if key in state.nonempty:
        present = True
    elif key in state.fields or is_cloze_conditional(key):
        present = False
    else:
        prefix = "^" if node.negated else "#"
        raise _fail(f"Found '{{{{{prefix}{key}}}}}', but there is no field called '{key}'")
    return present != node.negated


def render_nodes(nodes: tuple[Node, ...], state: RenderState, out: list[str]) -> None:
    for node in nodes:
        if isinstance(node, Text):
            state.budget.emit(len(node.text))
            out.append(node.text)
        elif isinstance(node, Conditional):
            if _check_condition(node, state):
                render_nodes(node.children, state, out)
            else:
                _check_branch(node.children, state)
        elif node.key == "FrontSide":
            if not state.filter_ctx.question:
                out.append(state.front_marker)
        elif not node.key and node.filters:
            continue  # an empty field name with filters has nothing to filter
        else:
            text = state.fields.get(node.key)
            if text is None:
                raise _no_such_field(node.key, node.filters)
            state.budget.spend(len(text))
            result = apply_filters(text, node.filters, node.key, state.filter_ctx)
            state.budget.emit(len(result))
            out.append(result)
