"""Unit tests for the pure helpers in scripts/regen_golden.py. No anki needed."""

from __future__ import annotations

import datetime as dt
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
from types import ModuleType

import pytest


def _at(hour: int, minute: int = 0) -> dt.datetime:
    return dt.datetime(2026, 12, 17, hour, minute, 0)


def test_dump_json_is_canonical(regen: ModuleType) -> None:
    out = regen.dump_json({"b": [1, 2.5], "a": "한글", "c": {"z": 1, "y": None}})
    text = out.decode("utf-8")
    assert text == "\n".join(
        [
            "{",
            '  "a": "한글",',
            '  "b": [',
            "    1,",
            "    2.5",
            "  ],",
            '  "c": {',
            '    "y": null,',
            '    "z": 1',
            "  }",
            "}",
            "",
        ]
    )
    assert not out.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in out


def test_floats_are_rounded_to_six_decimals_and_zero_is_unsigned(regen: ModuleType) -> None:
    data = json.loads(regen.dump_json({"x": 0.12345678, "z": -0.0000001, "i": 3, "t": True}))
    assert data == {"x": 0.123457, "z": 0.0, "i": 3, "t": True}
    assert regen.dump_json({"z": -0.0000001}) == regen.dump_json({"z": 0.0})


@pytest.mark.parametrize("bad", [float("nan"), float("inf"), float("-inf")])
def test_non_finite_floats_are_rejected(regen: ModuleType, bad: float) -> None:
    with pytest.raises(regen.GoldenError):
        regen.dump_json({"x": bad})


def test_strip_bidi(regen: ModuleType) -> None:
    assert regen.strip_bidi("⁨1⁩m") == "1m"


@pytest.mark.parametrize(
    ("hour", "minute", "inside"),
    [(1, 59, False), (2, 0, True), (3, 59, True), (4, 0, False), (14, 0, False)],
)
def test_clock_shift_window(regen: ModuleType, hour: int, minute: int, inside: bool) -> None:
    assert regen.in_clock_shift_window(_at(hour, minute)) is inside
    wait = regen.seconds_until_window_end(_at(hour, minute))
    assert (wait > 0) is inside


def test_wait_until_window_end_lands_after_04(regen: ModuleType) -> None:
    now = _at(3, 30)
    end = now + dt.timedelta(seconds=regen.seconds_until_window_end(now))
    assert not regen.in_clock_shift_window(end)
    assert (end.hour, end.minute) == (4, 0)


def test_prepare_environment_rejects_a_wrong_test_mode(
    regen: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANKI_TEST_MODE", "0")
    with pytest.raises(regen.GoldenError, match="ANKI_TEST_MODE must be 1"):
        regen.prepare_environment()


def test_prepare_environment_refuses_the_clock_shift_window(
    regen: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    class FakeDatetime(dt.datetime):
        @classmethod
        def now(cls, tz=None):  # noqa: ANN001, ANN206
            return cls(2026, 12, 17, 3, 0, 0)

    monkeypatch.setenv("ANKI_TEST_MODE", "1")
    monkeypatch.setattr(regen.dt, "datetime", FakeDatetime)
    with pytest.raises(regen.GoldenError, match="02:00-04:00"):
        regen.prepare_environment()


def test_oracle_reports_a_missing_anki_wheel(
    regen: ModuleType, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("ANKI_TEST_MODE", "1")
    monkeypatch.setattr(regen, "in_clock_shift_window", lambda _now: False)
    # None entries make the imports fail even when the oracle wheel is installed and loaded.
    for name in ("anki", "anki.buildinfo"):
        monkeypatch.setitem(sys.modules, name, None)
    with pytest.raises(regen.GoldenError, match="anki is not installed"):
        regen.Oracle()


def test_parser_maps_dash_dash_check(regen: ModuleType) -> None:
    parser = regen.build_parser()
    assert parser.parse_args(["--check"]).check is True
    assert parser.parse_args(["check"]).command == "check"
    assert parser.parse_args(["fixture-v18", "--force"]).force is True


def test_main_without_a_command_prints_help(regen: ModuleType, capsys) -> None:  # noqa: ANN001
    assert regen.main([]) == 2
    assert "usage" in capsys.readouterr().out


def _junit(path: Path, tests: int, skipped: int, failures: int) -> Path:
    path.write_text(
        f'<testsuites><testsuite name="pytest" tests="{tests}" skipped="{skipped}" '
        f'failures="{failures}" errors="0"/></testsuites>',
        encoding="utf-8",
    )
    return path


@pytest.mark.parametrize(
    ("tests", "skipped", "failures", "rc"),
    [(12, 0, 0, 0), (0, 0, 0, 1), (12, 1, 0, 1), (12, 0, 1, 1)],
)
def test_junit_gate(
    regen: ModuleType, tmp_path: Path, tests: int, skipped: int, failures: int, rc: int
) -> None:
    assert regen.cmd_junit_gate(_junit(tmp_path / "j.xml", tests, skipped, failures)) == rc


def test_normalize_v18_collection_on_a_synthetic_database(
    regen: ModuleType, tmp_path: Path
) -> None:
    path = tmp_path / "c.sqlite"
    with closing(sqlite3.connect(path)) as db:
        db.create_collation("unicase", lambda a, b: (a > b) - (a < b))
        db.executescript(
            """
            create table col (ver integer, crt integer);
            create table decks (id integer, name text collate unicase);
            create table notetypes (id integer, name text collate unicase);
            create table fields (ntid integer, ord integer, name text collate unicase);
            create table templates (ntid integer, ord integer, name text collate unicase);
            create table notes (id integer, mid integer, flds text, tags text, guid text);
            create table cards (id integer, nid integer, did integer, ord integer, type integer,
              queue integer, due integer, ivl integer, factor integer, reps integer,
              lapses integer, "left" integer, data text);
            create table revlog (id integer);
            insert into col values (18, 0);
            insert into decks values (1, 'Parent' || char(31) || 'Child');
            insert into notetypes values (5, 'Basic');
            insert into fields values (5, 0, 'Front'), (5, 1, 'Back');
            insert into templates values (5, 0, 'Card 1');
            insert into notes values (10, 5, 'q' || char(31) || 'a', ' b a ', 'random-guid');
            insert into cards values (20, 10, 1, 0, 1, 1, 1000600, 0, 0, 1, 0, 1,
              '{"lrt":1000000}');
            insert into revlog values (1), (2);
            """
        )
        db.commit()
    out = regen.normalize_v18_collection(path)
    assert out["col_ver"] == 18
    assert out["decks"] == ["Parent::Child"]
    assert out["notetypes"] == {"Basic": {"fields": ["Front", "Back"], "templates": ["Card 1"]}}
    assert out["notes"] == [{"notetype": "Basic", "fields": ["q", "a"], "tags": ["a", "b"]}]
    (card,) = out["cards"]
    assert card["due_offset_s"] == 600
    assert card["deck"] == "Parent::Child"
    assert card["left"] == 1
    assert out["revlog_count"] == 2
    assert "guid" not in json.dumps(out)
