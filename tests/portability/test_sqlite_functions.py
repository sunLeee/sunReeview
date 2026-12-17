"""Portability: stdlib sqlite3 deterministic user functions (plan v2 1.14, unverified item U7).

The cache (Lane B) registers its SQL functions with ``create_function(..., deterministic=True)``
so SQLite may use them in indexes and generated columns. These tests check that the standard
library module on this machine honours the flag, so a CI failure on another OS is visible.
"""

from __future__ import annotations

import sqlite3

import pytest

SQLITE_VERSION = sqlite3.sqlite_version_info


def _fold(text: str) -> str:
    return text.casefold()


def test_deterministic_flag_is_accepted() -> None:
    con = sqlite3.connect(":memory:")
    con.create_function("fold", 1, _fold, deterministic=True)
    assert con.execute("SELECT fold('ABC')").fetchone() == ("abc",)


def test_sqlite_is_new_enough_for_deterministic_functions() -> None:
    # Python's documentation requires SQLite 3.8.3 for the flag.
    assert SQLITE_VERSION >= (3, 8, 3)


def test_deterministic_function_allowed_in_expression_index() -> None:
    con = sqlite3.connect(":memory:")
    con.create_function("fold", 1, _fold, deterministic=True)
    con.execute("CREATE TABLE t (x TEXT)")
    con.execute("CREATE INDEX t_fold ON t (fold(x))")
    con.executemany("INSERT INTO t VALUES (?)", [("Ab",), ("aB",), ("zz",)])
    rows = con.execute("SELECT x FROM t WHERE fold(x) = 'ab' ORDER BY x").fetchall()
    assert rows == [("Ab",), ("aB",)]
    plan = " ".join(
        str(r) for r in con.execute("EXPLAIN QUERY PLAN SELECT x FROM t WHERE fold(x)='ab'")
    )
    assert "t_fold" in plan


def test_non_deterministic_function_is_rejected_in_index() -> None:
    """The flag really matters: without it SQLite refuses the index. That proves it is honoured."""
    con = sqlite3.connect(":memory:")
    con.create_function("fold", 1, _fold, deterministic=False)
    con.execute("CREATE TABLE t (x TEXT)")
    with pytest.raises(sqlite3.OperationalError):
        con.execute("CREATE INDEX t_fold ON t (fold(x))")


@pytest.mark.skipif(SQLITE_VERSION < (3, 31, 0), reason="generated columns need SQLite 3.31")
def test_deterministic_function_in_generated_column() -> None:
    con = sqlite3.connect(":memory:")
    con.create_function("fold", 1, _fold, deterministic=True)
    con.execute("CREATE TABLE t (x TEXT, y TEXT GENERATED ALWAYS AS (fold(x)) VIRTUAL)")
    con.execute("INSERT INTO t (x) VALUES ('HeLLo')")
    assert con.execute("SELECT y FROM t").fetchone() == ("hello",)


def test_null_and_unicode_arguments_round_trip() -> None:
    con = sqlite3.connect(":memory:")
    con.create_function("ident", 1, lambda v: v, deterministic=True)
    assert con.execute("SELECT ident(NULL)").fetchone() == (None,)
    assert con.execute("SELECT ident('한글 ✓')").fetchone() == ("한글 ✓",)
    assert con.execute("SELECT ident(x'00ff')").fetchone() == (b"\x00\xff",)


def test_python_exception_in_function_surfaces_as_sqlite_error() -> None:
    con = sqlite3.connect(":memory:")

    def boom(_: object) -> object:
        raise ValueError("boom")

    con.create_function("boom", 1, boom, deterministic=True)
    with pytest.raises(sqlite3.OperationalError):
        con.execute("SELECT boom(1)")
