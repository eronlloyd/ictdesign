import doctest

import pytest

from ictdesign.av import verify
from ictdesign.av.display import Display, Image
from ictdesign.av.problems import Problem
from ictdesign.av.rooms import Room
from ictdesign.av.seating import arrange
from ictdesign.av.verify import Checklist, VerifyError, phases, room_checklist
from ictdesign.spaces.floor import rect


def test_doctests():
    assert doctest.testmod(verify, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def test_phases_in_order():
    assert phases() == ["pre-integration", "systems-integration", "post-integration", "closeout"]


def test_checks_pass_on_warnings_and_fail_on_errors():
    c = Checklist("R")
    warn = Problem("x", "Just advice.", severity="warning", source="S1")
    err = Problem("y", "Wrong.", source="S2")
    a = c.add_check("Cat", "Warned", [warn])
    b = c.add_check("Cat", "Erred", [err, warn])
    items = {i.id: i for i in c.items}
    assert (a, b) == ("PRE-1", "PRE-2")
    assert items[a].result == "pass" and items[a].note == "Just advice."
    assert items[b].result == "fail" and items[b].source == "S1; S2"


def test_record_and_errors():
    c = Checklist("R")
    k = c.add_item("Audio", "Listen.", phase="closeout")
    assert k == "CLOSE-1"
    c.record(k, "fail", note="Hum on line 2.")
    assert c.summary() == {"pass": 0, "fail": 1, "open": 0}
    with pytest.raises(VerifyError):
        c.record("CLOSE-9", "pass")
    with pytest.raises(VerifyError):
        c.record(k, "maybe")  # type: ignore[arg-type]
    with pytest.raises(VerifyError):
        c.add_item("Audio", "Listen.", phase="someday")


def test_a_passing_room_and_the_table():
    room = Room("Huddle 3.010", rect(0, 0, 4000, 5000), type="conference", seats=5)
    seats = arrange(room)
    tv = Display("D-1", Image.from_diagonal(diagonal_in=75))
    c = room_checklist(room, seats, [tv])
    assert c.summary()["fail"] == 0
    t = c.table()
    assert t.title == "Huddle 3.010: verification checklist"
    assert t.rows[0][0] == "PRE-1"
    assert {r[4] for r in t.rows} == {"design", "site"}
