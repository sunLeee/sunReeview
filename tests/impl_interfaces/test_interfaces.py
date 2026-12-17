"""Minimal checks of the shared interfaces: they import, they are frozen, the Protocols check."""

from __future__ import annotations

import dataclasses
import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from sunreeview import events, ids
from sunreeview.ioport import model as im
from sunreeview.render import types as rt
from sunreeview.sched import types as st
from sunreeview.web import backend as be

NOTE_ID = "a" * 16
TEMPLATE_ID = "0badf00d"


def _frozen_instances() -> list[Any]:
    qc = be.QueueCounts(new=1, learn=0, review=2)
    card = be.StudyCard(
        card_id="x",
        deck_id="d",
        deck_name="D",
        queue="new",
        question_html="q",
        answer_html="a",
        css="",
        intervals={st.Rating.GOOD: "1d"},
        card_token="t",
    )
    state = be.StudyState(card=card, counts=qc)
    return [
        st.CardState.new_card(3),
        st.SchedConfig(),
        st.AnswerResult(st.CardState.new_card(), {}, {}, "1m"),
        rt.Field("Front"),
        rt.CardTemplate("Card 1", "{{Front}}", "{{Back}}"),
        rt.Notetype("nt", "Basic", "standard", (rt.Field("Front"),), ()),
        rt.Note("n", "nt", {"Front": "x"}),
        rt.RenderedCard("q", "a", "", (), 0),
        im.ImportLimits(),
        im.ImportNotice("W_UNSUPPORTED", "m"),
        im.ImportedMedia("a.png", None, b"x", 1, "0" * 40),
        im.ImportedNote("g", "nt", ("x",), (), ("D",), "ref"),
        im.ImportedDeck(("D",)),
        im.ImportedPackage("csv", (), (), (), ()),
        qc,
        card,
        state,
        be.AnswerOutcome(
            card_id="x", rating=st.Rating.GOOD, next_due_label="1d", event_id="e", next=state
        ),
        be.DeckSummary(deck_id="d", name="D", path=("D",), counts=qc, total_cards=3),
        be.ImportOutcome(
            source_format="csv",
            decks=(),
            notes_added=0,
            notes_skipped=0,
            notes_updated=0,
            media_added=0,
        ),
    ]


@pytest.mark.parametrize("obj", _frozen_instances(), ids=lambda o: type(o).__name__)
def test_dataclasses_are_frozen(obj: Any) -> None:
    assert dataclasses.is_dataclass(obj)
    first = dataclasses.fields(obj)[0].name
    with pytest.raises(dataclasses.FrozenInstanceError):
        setattr(obj, first, getattr(obj, first))


def test_enum_values_follow_the_contract() -> None:
    assert [int(r) for r in st.Rating] == [1, 2, 3, 4]
    assert [int(t) for t in st.CardType] == [0, 1, 2, 3]
    assert [int(q) for q in st.Queue] == [0, 1, 2, 3]
    assert [int(k) for k in st.RevKind] == [0, 1, 2, 3]
    assert (st.FQ_NEW, st.FQ_LEARN, st.FQ_DAY, st.FQ_REVIEW) == events.FQ_VALUES
    assert (st.SCHED_SM2, st.SCHED_FSRS6) == ("sm2", "fsrs6")


def test_card_state_after_round_trips_through_the_event_parser() -> None:
    state = st.CardState(
        ty=st.CardType.REVIEW,
        qu=st.Queue.REVIEW,
        due="2026-12-20",
        ivl=3,
        fac=2500,
        left=0,
        s=2.5,
        d=5.0,
        reps=4,
        lapses=1,
        lrt=1_800_000_000,
        odue=0,
    )
    after = state.to_after()
    assert set(after) <= set(events.AFTER_KEYS)
    assert set(events.AFTER_REQUIRED) <= set(after)
    assert "reps" not in after
    line = {
        "v": 1,
        "seq": 1,
        "ts": 1_800_000_000_000,
        "k": "rev",
        "card": ids.card_key(NOTE_ID, template_id=TEMPLATE_ID),
        "rating": 3,
        "rk": 1,
        "fq": "review",
        "did": "a" * 12,
        "ms": 1500,
        "ivl": 3,
        "lastivl": 1,
        "fac": 2500,
        "day": "2026-12-17",
        "off": 540,
        "sched": "sm2",
        "cv": "0" * 12,
        "after": after,
    }
    event = events.event_from_dict(line, device_id="d-" + "a" * 12)
    assert isinstance(event, events.Rev)
    assert event.after is not None
    back = st.CardState.from_after(after, reps=4, lapses=1)
    assert back == state


def test_new_card_matches_the_fold_initial_state() -> None:
    after = st.CardState.new_card(7).to_after()
    assert after == {
        "ty": 0,
        "qu": 0,
        "due": 7,
        "ivl": 0,
        "fac": 0,
        "left": 0,
        "s": None,
        "d": None,
    }


def test_sched_config_defaults_and_validation() -> None:
    cfg = st.SchedConfig()
    assert cfg.learn_steps_min == (1.0, 10.0)
    assert cfg.desired_retention == 0.9
    with pytest.raises(ValueError, match="rollover_hour"):
        st.SchedConfig(rollover_hour=24)
    with pytest.raises(ValueError, match="fsrs_params"):
        st.SchedConfig(fsrs_params=(1.0,) * 20)
    # Day 2026-12-17 ends at 04:00 local on the 18th; local time is UTC+9.
    cfg9 = st.SchedConfig(utc_offset_min=540)
    end = dt.datetime(2026, 12, 17, 19, 0, tzinfo=dt.UTC)
    assert cfg9.next_day_start_epoch(dt.date(2026, 12, 17)) == int(end.timestamp())


def test_scheduler_protocol_is_runtime_checkable() -> None:
    class Fake:
        name = "sm2"

        def answer(self, state, rating, now_epoch, today, cfg, *, fuzz_seed=None):
            return st.AnswerResult(state, state.to_after(), {}, "1m")

        def preview_intervals(self, state, now_epoch, today, cfg):
            return {r: "1m" for r in st.Rating}

    assert isinstance(Fake(), st.Scheduler)
    assert not isinstance(object(), st.Scheduler)
    result = Fake().answer(
        st.CardState.new_card(), st.Rating.GOOD, 0, dt.date(2026, 12, 17), st.SchedConfig()
    )
    assert result.after["ty"] == 0


def test_renderer_protocol_and_notetype_checks() -> None:
    class Fake:
        def render(self, note, notetype, card_ord, *, media_base="/media/"):
            return rt.RenderedCard("q", "a", notetype.css, (), card_ord)

    assert isinstance(Fake(), rt.Renderer)
    assert not isinstance(object(), rt.Renderer)
    with pytest.raises(rt.RenderError) as err:
        rt.Notetype("k", "n", "weird", (), ())
    assert err.value.code == "E_NOTETYPE"
    with pytest.raises(rt.RenderError):
        rt.Notetype("k", "n", "standard", (rt.Field("A"), rt.Field("A")), ())


def test_package_reader_protocol_and_error_codes() -> None:
    class Fake:
        name = "fake"
        extensions = (".fake",)

        def sniff(self, path: Path) -> bool:
            return path.suffix == ".fake"

        def read(
            self, path: Path, limits: im.ImportLimits = im.DEFAULT_LIMITS
        ) -> im.ImportedPackage:
            return im.ImportedPackage("csv", (), (), (), ())

    assert isinstance(Fake(), im.PackageReader)
    assert not isinstance(object(), im.PackageReader)
    errors = [
        im.PackageImportError,
        im.UnsupportedFormatError,
        im.UnsafePackageError,
        im.LimitExceededError,
        im.TooNewError,
        im.CorruptPackageError,
        im.MissingDependencyError,
    ]
    assert [e.code for e in errors] == list(im.IMPORT_ERROR_CODES)
    assert all(issubclass(e, im.PackageImportError) for e in errors)


def test_import_limits_and_media_rules() -> None:
    limits = im.ImportLimits(max_notes=2)
    limits.check("notes", 2)
    with pytest.raises(im.LimitExceededError):
        limits.check("notes", 3)
    assert im.DEFAULT_LIMITS.max_depth > 0
    with pytest.raises(ValueError, match="exactly one"):
        im.ImportedMedia("a.png", None, None, 0, "0" * 40)
    note = im.ImportedNote("g", "nt", ("a", "b"), (), ("D",), "row 1")
    assert note.field_map(["Front", "Back"]) == {"Front": "a", "Back": "b"}
    with pytest.raises(im.CorruptPackageError):
        note.field_map(["Front"])


def test_imported_package_cleanup_removes_the_work_folder(tmp_path: Path) -> None:
    work = tmp_path / "work"
    work.mkdir()
    (work / "a.bin").write_bytes(b"x")
    with im.ImportedPackage("apkg-v11", (), (), (), (), workdir=work):
        assert work.exists()
    assert not work.exists()


def test_study_backend_protocol_and_json_shapes() -> None:
    counts = be.QueueCounts(new=1, learn=2, review=3)

    class Fake:
        def list_decks(self):
            return []

        def next_card(self, deck_id=None):
            return be.StudyState(card=None, counts=counts)

        def answer(self, card_id, rating, *, ms, card_token):
            raise be.StaleCardError("stale")

        def import_file(self, path):
            raise be.ImportFailedError("bad", detail={"code": "E_FORMAT"})

        def media_path(self, name):
            raise be.NotFoundError("no media")

    assert isinstance(Fake(), be.StudyBackend)
    assert not isinstance(object(), be.StudyBackend)
    assert Fake().next_card().to_dict() == {
        "card": None,
        "counts": {"new": 1, "learn": 2, "review": 3},
        "next_due_label": None,
    }
    card = be.StudyCard(
        card_id="c",
        deck_id="d",
        deck_name="D",
        queue="new",
        question_html="q",
        answer_html="a",
        css="",
        intervals={st.Rating.EASY: "4d", st.Rating.AGAIN: "1m"},
        card_token="t",
    )
    assert list(card.to_dict()["intervals"]) == ["1", "4"]


def test_backend_errors_carry_status_and_json() -> None:
    cases = [
        (be.BadRequestError, 400, "bad_request"),
        (be.NotFoundError, 404, "not_found"),
        (be.StaleCardError, 409, "stale_card"),
        (be.ImportFailedError, 422, "import_failed"),
        (be.BackendError, 500, "internal_error"),
    ]
    for cls, status, code in cases:
        err = cls("m")
        assert (err.status, err.code) == (status, code)
        assert err.to_dict() == {"error": code, "message": "m"}
    detail = be.ImportFailedError("m", detail={"code": "E_LIMIT"}).to_dict()
    assert detail["detail"] == {"code": "E_LIMIT"}
    assert set(im.IMPORT_ERROR_CODES) >= {"E_LIMIT"}
