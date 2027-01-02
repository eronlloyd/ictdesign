"""One review of a whole layout: every check of a layout is in it, and it says which ran."""

import ast
import re
from importlib import import_module
from pathlib import Path

import pytest

import ictdesign
from ictdesign.problems import Problem
from ictdesign.spaces import review as module
from ictdesign.spaces.floor import Floor, Layout, Pathway, PlacedRack, Space, rect
from ictdesign.spaces.racks import Rack, rack_type
from ictdesign.spaces.review import Ran, Review, review

SRC = Path(ictdesign.__file__).parent
ELSEWHERE = {  # checks of a layout that ``review`` doesn't name, and why
    "spaces.hall.check_heights": "check_layout runs it",
    "spaces.hall.check_profile": "check_layout runs it",
    "pathways.jhooks.check_climbs": "takes the J-hook runs; pathways.review runs it",
    "cabling.devices.check_networks": "takes the address plan to hold the layout against",
    "planning.platform_profiles.check_platform": "takes the platform to hold the layout against",
    "planning.floor.recheck.recheck": "compares a layout with a newer model of its building",
    "planning.floor.recheck.recheck_in": "compares a layout with its room as it is now",
    "planning.floor.doors.check_in_doors": "names the check-in doors",
    "planning.floor.rules.check_in_walk_m": "measures a walk",
    "planning.floor.column_checks.check_columns": "keeps the planner's own way beside a column: "
    "the floor and overhead checks run here",
    "planning.floor.raised.check_raised": "lays out a raised floor too, for the hall planner",
    "planning.floor.underfloor.check_under": "lays out a raised floor too, for the hall planner",
    "planning.floor.cameras.check_cameras": "takes what the planned cameras must do",
    "planning.floor.hall_wifi.check_access_points": "takes what the planned access points must do",
    "planning.floor.lights.check_lights": "takes how bright the hall must be",
}


def _checks_of_a_layout():
    for path in SRC.rglob("*.py"):
        parts = path.relative_to(SRC).with_suffix("").parts
        if any(p.startswith("_") and p != "__init__" for p in parts):
            continue
        for n in ast.parse(path.read_text(encoding="utf-8")).body:
            if not isinstance(n, ast.FunctionDef) or n.name.startswith("_") or not n.args.args:
                continue
            first = n.args.args[0].annotation
            takes = ast.unparse(first) if first else ""
            if "check" in n.name and "Layout" in takes and "Sequence" not in takes:
                yield ".".join([*(p for p in parts if p != "__init__"), n.name])


def test_every_check_of_a_layout_is_in_the_review():
    named = {c.function for c in module._CHECKS}
    written = set(_checks_of_a_layout())
    assert not sorted(written - named - set(ELSEWHERE)), "Add these to spaces.review._CHECKS."
    assert not sorted((named | set(ELSEWHERE)) - written)
    assert len({c.name for c in module._CHECKS}) == len(module._CHECKS)


@pytest.mark.parametrize("check", module._CHECKS, ids=lambda c: c.name)
def test_each_check_is_there_and_an_empty_layout_skips_it(check):
    path, _, name = check.function.rpartition(".")
    assert callable(getattr(import_module(f"ictdesign.{path}"), name))
    empty = review(Layout(Floor("L1", rect(0, 0, 9000, 9000))))
    if check.name == "floor":
        assert [r.name for r in empty.ran] == ["floor"]
    else:
        (skipped,) = [s for s in empty.skipped if s.name == check.name]
        assert skipped.why == check.missing and skipped.why.startswith("The layout has no ")


def _room() -> Layout:
    layout = Layout(Floor("L1", rect(0, 0, 9000, 6000)))
    layout.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 9000, 6000)))
    rack = Rack(rack_type("generic-4-post-42u"), name="R1")
    layout.racks.append(PlacedRack(rack, x_mm=3000, y_mm=2500))
    layout.pathways.append(Pathway("Tray", ((500, 2800), (8500, 2800)), carrier="ladder"))
    return layout


def test_what_a_layout_has_is_checked():
    layout = _room()
    found = layout.review()
    ran = {r.name: r for r in found.ran}
    assert {"floor", "telecom-spaces", "supports", "moves", "joints"} <= ran.keys()
    assert "outlets" not in ran
    assert list(ran["floor"].problems) == layout.check()
    assert {(p.kind, p.message) for r in found.ran for p in r.problems} == {
        (p.kind, p.message) for p in found.problems
    }


def test_a_check_that_needs_more_says_what():
    why = {s.name: s for s in _room().review().skipped}["trapezes"]
    assert why.why == ("It needs the weight of the cables on each pathway: call "
                       "ictdesign.pathways.trapezes.check_trapezes.")  # fmt: skip
    assert why.function == "ictdesign.pathways.trapezes.check_trapezes"


def test_a_conduit_is_known_by_its_product():
    layout = _room()
    layout.pathways.append(Pathway("C1", ((500, 900), (8500, 900)), product="conduit:emt-27"))
    why = {s.name: s.why for s in layout.review().skipped}
    assert why["conduit-supports"].startswith("It needs the cables in each conduit")
    assert why["j-hooks"] == "The layout has no J-hooks."


def test_a_bad_part_stops_only_its_own_checks():
    layout = _room()
    layout.pathways.append(Pathway("Odd", ((500, 900), (8500, 900)), carrier="string"))
    found = layout.review()
    stopped = [r.name for r in found.ran if r.problems and r.problems[0].kind == "cannot-check"]
    assert "supports" in stopped and "floor" not in stopped
    assert not found.ok


def test_check_always_gives_problems():
    """Anything public named ``check`` returns a list of what is wrong; what gives figures too is
    named for them, as ``rack_report`` and ``ups.calculate`` are."""
    wrong = []
    for path in SRC.rglob("*.py"):
        body = ast.parse(path.read_text(encoding="utf-8")).body
        for owner in [None, *(n for n in body if isinstance(n, ast.ClassDef))]:
            for n in owner.body if owner else body:
                if isinstance(n, ast.FunctionDef) and n.name == "check":
                    gives = ast.unparse(n.returns) if n.returns else ""
                    if not re.fullmatch(r"list\[\w*(Problem|Finding)\]", gives):
                        wrong.append(f"{path.relative_to(SRC)}:{n.lineno} gives {gives}")
    assert not wrong


def test_problems_come_once_and_errors_first():
    same, other = Problem("a", "one", severity="warning"), Problem("b", "two")
    found = Review((Ran("x", "f", (same,)), Ran("y", "g", (same, other))), ())
    assert found.problems == [other, same] and not found.ok
    assert str(found) == ("2 checks ran, 0 skipped: 1 error, 1 warning\n"
                          "error (b): two\nwarning (a): one")  # fmt: skip
    assert Review((Ran("x", "f", (same,)),), ()).ok
