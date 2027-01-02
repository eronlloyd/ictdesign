"""A hall's result explained in steps that the planner writes itself (#1490)."""

import dataclasses
import doctest
import re
import subprocess
import sys

import pytest

from ictdesign.cli import main
from ictdesign.draw import _credit
from ictdesign.draw.sequence import Action, Step, check, moments
from ictdesign.planning.floor import explain as module
from ictdesign.planning.floor.explain import explain, parts_of
from ictdesign.planning.floor.hall_file import example
from ictdesign.planning.floor.hall_results import problems, results
from ictdesign.planning.floor.rules import RuleError
from ictdesign.planning.floor.search import search
from ictdesign.problems import Problem

from .test_planning_floor_assumptions import ROOM, plan  # noqa: F401 (a fixture)
from .test_planning_floor_hall_set import FULLER


@pytest.fixture(scope="module")
def one():
    hall = example()
    found = search(**hall.request(), target_value=8)
    return hall, found, explain(hall, found)


@pytest.fixture(scope="module")
def full(plan):  # noqa: F811 (the fixture of the other module)
    """A small hall that uses nearly everything."""
    hall, found, made = plan(ROOM + FULLER)
    return hall, found, made, explain(hall, found, finished=[made])


def test_the_docs_example():
    assert doctest.testmod(module).failed == 0
    assert doctest.testmod(_credit).failed == 0


def test_it_needs_no_reference_sheets():
    """A browser's copy of the library is sent without them."""
    code = """if True:
        import sys
        sys.modules["ictdesign.refsheets"] = None  # importing it fails
        from ictdesign.planning.floor.explain import explain
        from ictdesign.planning.floor.hall_file import example
        from ictdesign.planning.floor.search import search
        hall = example()
        told = explain(hall, search(**hall.request(), target_value=8))
        assert b"CC BY 4.0" in told.svg()"""
    subprocess.run([sys.executable, "-c", code], check=True)


def test_every_step_plays(one, full):
    for shown in (one[2], full[3]):
        assert check(shown.sequence, shown.drawing) == []
        svg = shown.svg()
        assert b"@keyframes" in svg
        assert not re.search(rb"<svg[^>]* width=", svg)  # it fills the window


def test_a_caption_stays_long_enough_to_read(one):
    shown = one[2]
    for step, m in zip(shown.sequence.steps, moments(shown.sequence, shown.drawing), strict=True):
        assert m.end_s - m.start_s >= 1 + len(step.caption.split()) / 3 - 0.1


def test_every_problem_in_the_notes_is_in_the_data(full):
    hall, found, made, _ = full
    notes = " ".join(results(hall, hall.ruleset(), found, [made])["notes"])
    got = problems(hall, made)
    assert got == sorted(got, key=lambda p: not p.is_error)
    assert len({p.message for p in got}) == len(got)
    told = {p.kind for p in got if p.message in notes}
    assert told  # and no kind of problem is in the data but not in the notes, or the other way
    assert {p.kind for p in got if not p.kind.startswith("mda-")} == {
        k for k in told if not k.startswith("mda-")}  # fmt: skip


def test_the_worst_problems_come_first_and_the_rest_are_counted(full):
    hall, found, made, _ = full
    kinds = {(p.severity, p.kind) for p in problems(hall, made) if not p.kind.startswith("mda-")}
    assert len(kinds) > 1
    steps = explain(hall, found, finished=[made], most_problems=1).sequence.steps
    said = [s.caption for s in steps if s.name.startswith("problem")]
    assert len(said) == 2
    assert said[1].startswith(f"And {len(kinds) - 1} more kind")


def test_a_problem_marks_the_parts_it_names():
    ids = {"Row 1": ("rack-group:Row 1",), "Row 1 tray": ("pathway:Row 1 tray",)}
    by_ref = Problem("x", "Something about Row 1.", ("Row 1 tray",))
    assert parts_of(by_ref, ids) == ("pathway:Row 1 tray",)
    by_words = Problem("x", "The tray Row 1 tray is low, and Row 12 isn't here.", (3,))
    assert parts_of(by_words, ids) == ("pathway:Row 1 tray",)
    assert parts_of(Problem("x", "Nothing by name."), ids) == ()
    assert parts_of(by_ref, {}) == ()


def test_there_must_be_something_to_explain(one):
    hall, found, _ = one
    with pytest.raises(RuleError, match="at least one"):
        explain(hall, found, most_problems=0)


def test_a_search_with_no_layout(one):
    hall, found, _ = one
    with pytest.raises(RuleError, match="no layout to explain"):
        explain(hall, dataclasses.replace(found, designs=()))


def test_the_command_writes_it(tmp_path, capsys):
    assert main(["hall-plan", "--example", str(tmp_path)]) == 0
    hall, out = str(tmp_path / "hall.toml"), tmp_path / "out"
    assert main(["hall-plan", hall, "--explain", "--quiet"]) == 2  # nowhere to write it
    assert main(["hall-plan", hall, "-o", str(out), "--explain", "--quiet"]) == 0
    assert "1. Hall 1: 8 pods" in capsys.readouterr().out
    assert b"ictdesign.dev" in (out / "layout-1-explained.svg").read_bytes()
    assert main(["hall-plan", hall, "-o", str(out), "--quiet"]) == 0
    assert not (out / "layout-1-explained.svg").exists()  # an earlier run's


def test_the_file_has_its_size_unless_told(one):
    assert re.search(rb'<svg[^>]* width="[\d.]+mm"', one[2].timeline.svg(fonts=False))


def test_a_part_the_plan_leaves_out_is_not_marked(one):
    steps = [(Step("a", "A", (Action("ring", ("space:Pod 1", "space:Gone"), stay="step"),)), ""),
             (Step("b", "B", (Action("pulse", ("space:Gone",)),)), "")]  # fmt: skip
    a, b = module._staged(steps, one[2].drawing)
    assert a.actions[-1].parts == ("space:Pod 1",)
    assert b.actions == ()
