"""The sheet of placement statements (#967) against the plans that read them."""

import doctest

import pytest

from ictdesign.refsheets import placement, sheet
from ictdesign.spaces import placing

ROOM = """\
room TR-1, 16 ft x 12 ft
outline 0 in x 0 in, 16 ft x 0 in, 16 ft x 12 ft, 0 in x 12 ft
tiles 24 in x 24 in, AA01 at 0 in from west wall, 0 in from north wall
guide G1, 60 in from north wall
rack R1, generic-2-post-45u, facing south
  left 60 in from west wall
  front aligned with G1
"""


def test_module_doctests():
    assert doctest.testmod(placement).failed == 0


def test_the_sheet_fits_every_format():
    s = sheet("placing-by-statements")
    assert all(not s.check(f) for f in s.formats)


def test_the_example_room_has_no_problems_and_keeps_its_text():
    plan = placing.from_text(placement.EXAMPLE)
    assert placing.check(plan) == []
    assert placing.from_text(placing.to_text(plan)) == plan


@pytest.mark.parametrize("words", [r[1] for r in placement.STATEMENTS])
def test_every_statement_on_the_sheet_places_a_rack(words):
    plan = placing.from_text(ROOM)
    # the other axis is from a wall, whichever the statement leaves open
    side = words.split()[0] in {"left", "center"}
    other = "rear 0 in from north wall" if side else "left 0 in from west wall"
    made = placing.add(plan, "rack R2, generic-2-post-45u, facing south", [words, other])
    assert placing.statement(words) in made.items[-1].at


def test_every_line_on_the_sheet_reads():
    given = {r[0]: r[1].removesuffix(", ...") for r in placement.LINES}
    start = "room TR-1, 16 ft x 12 ft\n"
    corners = ", 12 ft x 10 ft, 0 in x 10 ft"
    items = {
        "panel": ("rear 0 in from east wall", "right 20 in from north wall"),
        "box": ("rear 0 in from north wall", "left 0 in from west wall"),
        "tray": ("rear 0 in from west wall", "front 0 in from east wall",
                 "left 0 in from north wall"),
    }  # fmt: skip
    text = {
        "room": given["room"],
        "outline": f"{given['room']}\n{given['outline']}{corners}",
        "tiles": f"{start}{given['tiles']}, 8 in from north wall",
        "rack": f"{given['rack']}, clearance front 36 in".join(
            (start, "\n  rear 24 in from north wall\n  left 0 in from west wall")
        ),
    }
    for name, line in given.items():
        if name in items:
            text[name] = f"{start}{line}\n  " + "\n  ".join(items[name])
        elif name in {"keep", "lock"}:
            text[name] = f"{ROOM}{line}"
        elif name not in text:
            text[name] = f"{start}{line}"
    assert text.keys() == given.keys()
    for name, plan in text.items():
        assert placing.from_text(plan).name == "TR-1", name
