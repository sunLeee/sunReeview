"""Scenarios S2 and S3: a bad search says where it is wrong, a hostile one is refused fast."""

from __future__ import annotations

import json
import time
from pathlib import Path

import pytest
from _search_helpers import open_deck

from sunreeview.search import SearchError, parse
from sunreeview.web.search_api import search_error_response, search_notes

BAD = [
    ("dog (cat", "missing closing parenthesis", 4),
    ("dog cat)", "unmatched closing parenthesis", 7),
    ('front:"dog', "missing closing quote", 6),
    ("dog or", "'or' needs a term after it", 4),
    ("is:soon", "is: knows", 3),
    ("flag:9", "flag: must be 0 to 7", 5),
    ("prop:ivl>>3", "prop:", 9),
    ("rated:1:7", "rating", 8),
    ("hello \\q", "unknown escape", 6),
    ("re:(unclosed", "invalid regex", 3),
    ("-", "'-' needs a term", 0),
]


def test_a_syntax_error_is_an_e_search_with_the_position(tmp_path: Path) -> None:
    backend, engine, _ = open_deck(tmp_path)
    for query, message, pos in BAD:
        with pytest.raises(SearchError) as caught:
            engine.search(query)
        assert message in caught.value.message and caught.value.pos == pos, query
    response = search_error_response(_error("dog (cat"))
    assert response.status_code == 422
    assert json.loads(response.body) == {
        "code": "E_SEARCH",
        "message": "missing closing parenthesis",
        "pos": 4,
    }
    with pytest.raises(ValueError, match="sort must be"):
        search_notes(engine, "", sort="colour")
    backend.close()


def _error(query: str) -> SearchError:
    try:
        parse(query)
    except SearchError as exc:
        return exc
    raise AssertionError("no error")


def test_hostile_regexes_and_huge_queries_are_refused_in_time(tmp_path: Path) -> None:
    backend, engine, _ = open_deck(tmp_path)
    started = time.monotonic()
    for query in (
        "re:(a+)+$",
        "re:(a|aa)+$",
        "re:(x*)*y",
        "re:a*a*a*b",
        "re:(?=a)b",
        "re:" + "a" * 500,
        "x" * 5_000,
        "(" * 5_000 + "a" + ")" * 5_000,
        " or ".join(f"w{i}" for i in range(2_000)),
        "*a" * 100,
    ):
        with pytest.raises(SearchError):
            engine.search(query)
    assert time.monotonic() - started < 2.0
    backend.close()


def test_a_slow_but_allowed_regex_stops_at_the_time_limit(tmp_path: Path) -> None:
    backend, engine, _ = open_deck(tmp_path)
    folder = tmp_path / "long"
    folder.mkdir()
    (folder / "long.csv").write_text(
        "\n".join(f"{'a' * 900}{i},back" for i in range(40)) + "\n", encoding="utf-8"
    )
    backend.import_file(folder)
    engine_slow = type(engine)(engine._src, time_limit=0.3)
    started = time.monotonic()
    with pytest.raises(SearchError, match="took too long"):
        engine_slow.search("re:a*a*b")
    assert time.monotonic() - started < 3.0
    backend.close()
