"""Portability: stdlib sqlite3 deterministic user functions (plan v2 1.14, unverified item U7).

The cache (Lane B) registers its SQL functions with ``create_function(..., deterministic=True)``
so SQLite may use them in indexes and generated columns. These tests check that the standard
library module on this machine honours the flag, so a CI failure on another OS is visible.
"""

from __future__ import annotations

import sqlite3


def _fold(text: str) -> str:
    return text.casefold()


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
