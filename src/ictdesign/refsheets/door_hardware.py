"""Reference sheet: door hardware at a glance, the four hands of a door and the lock functions,
from ``security.doors``, ``security.fit`` and ``data/security_hardware.toml``."""

import re

from ..draw import Drawing, Text
from ..draw.drawing import INK
from ..draw.sheets import Column, Table
from ..security.doors import HANDINGS, LockFunction, lock_functions
from ..security.fit import plan_handing
from ..spaces.floor import rect
from ..spaces.walls import WallOpening, plan_shapes, walls
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 4.0
ROOM_W_MM = 60.0  # each hand's panel, on paper
DOOR_MM = 22.0
GAP_MM = 14.0

# A door in the south wall of a room, seen from outside (south of it, facing north): the
# wall runs east to west, so its end is the viewer's left. Swinging away from the viewer is
# swinging into the room.
PLAN = {
    "LH": ("end", "in"),
    "RH": ("start", "in"),
    "LHR": ("end", "out"),
    "RHR": ("start", "out"),
}

OUTSIDE = {
    "free": "Always free",
    "key": "Locked by key, button or turn",
    "locked": "Always locked",
    "electric": "Locked and unlocked by the controller",
}

_STANDARD = re.compile(r"ANSI/BHMA A156\.\d+(?: and A156\.\d+)?")


def _standard(f: LockFunction) -> str:
    m = _STANDARD.search(f.source)
    return m.group(0) if m else ""


def _inside(f: LockFunction) -> str:
    return "Always free" if f.inside_free else "Key"


def function_rows() -> list[tuple[str, ...]]:
    """A row for each lock function: its name, the outside, the inside and its standard.

    >>> function_rows()[0]
    ('Passage', 'Always free', 'Always free', 'ANSI/BHMA A156.2 and A156.13')
    """
    return [(f.name, OUTSIDE[f.outside], _inside(f), _standard(f))
            for f in lock_functions().values()]  # fmt: skip


def function_table() -> DataTable:
    """The lock functions as data: what each does outside and inside, and its source.

    >>> function_table().rows[-1]["free_egress"]
    False
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f.slug, "name": f.name, "outside": OUTSIDE[f.outside], "inside": _inside(f),
         "free_egress": f.inside_free, "standard": _standard(f), "source": f.source}
        for f in lock_functions().values()
    )  # fmt: skip
    return DataTable("functions", "Lock functions", "name",
                     (Field("name", "Function"), Field("outside", "Outside"),
                      Field("inside", "Inside"), Field("free_egress", "Free egress"),
                      Field("standard", "Standard")), rows)  # fmt: skip


def hand_panel(hand: str, x: float, y: float) -> list:
    """One hand drawn as a door in the south wall of a room, seen from outside (below)."""
    hinge, swing = PLAN[hand]
    wall_y = y + 10 + DOOR_MM  # room for the hand's name and an inward swing above the wall
    room = walls(rect(x, wall_y - 2 * DOOR_MM, ROOM_W_MM, 2 * DOOR_MM))
    south = room[2]
    door = WallOpening(3, DOOR_MM, 1, hinge=hinge, swing=swing)  # type: ignore[arg-type]
    assert plan_handing(door, south, outside="other") == hand  # the sheet agrees with the model
    out = plan_shapes((south,), [door], wall_width=1.2)
    mid = x + ROOM_W_MM / 2
    away = "away from you" if swing == "in" else "toward you"
    side = "left" if hand.startswith("L") else "right"
    out += [
        Text(mid, y + 3, hand, FONT_MM * 1.6, color=INK, layer="notes"),
        Text(x, wall_y - 3, "Inside", FONT_MM * 0.8, color=INK, anchor="start", layer="notes"),
        Text(x, wall_y + 4, "Outside", FONT_MM * 0.8, color=INK, anchor="start", layer="notes"),
        Text(mid, wall_y + DOOR_MM + 5, f"Hinges {side}, swings {away}", FONT_MM * 0.8,
             color=INK, layer="notes"),
    ]  # fmt: skip
    return out


def door_hardware_drawing() -> Drawing:
    """The four hands, two by two, beside a table of the lock functions."""
    panel_h = 10 + 2 * DOOR_MM + 7
    table = Table(
        "Lock functions",
        [Column("Function", 58), Column("Outside", 58), Column("Inside", 26),
         Column("Standard", 64)],
        function_rows(),
        size=3.6,
    )  # fmt: skip
    hands_w = 2 * ROOM_W_MM + GAP_MM
    height = max(2 * panel_h + GAP_MM, table.height())
    d = Drawing(view=(0, 0, hands_w + 16 + table.width, height), units="mm", stroke=0.25,
                font=FONT_MM, title="Door hardware at a glance")  # fmt: skip
    for i, hand in enumerate(HANDINGS):
        col, row = i % 2, i // 2
        d.add(*hand_panel(hand, col * (ROOM_W_MM + GAP_MM), row * (panel_h + GAP_MM)))
    d.add(*table.draw(hands_w + 16, 0))
    return d


def door_hardware_at_a_glance() -> ReferenceSheet:
    """The four hands of a door, drawn by the swing model the door plan uses and checked
    against the hand the schedule's checks read from it, and the lock functions with what each
    does outside and inside.

    >>> s = door_hardware_at_a_glance()
    >>> s.title
    'Door hardware at a glance: hands and lock functions'
    >>> s.category
    'Physical security and A/V'
    """
    functions = list(lock_functions().values())
    locked_in = [f.name for f in functions if not f.inside_free]
    alt = (
        "Four plan views of a door in a wall, seen from outside: "
        + "; ".join(
            f"{h}, hinges {'left' if h.startswith('L') else 'right'}, swings "
            f"{'away from you' if PLAN[h][1] == 'in' else 'toward you'}"
            for h in HANDINGS
        )
        + ". Table of lock functions: "
        + "; ".join(
            f"{r[0]}, outside {r[1].lower()}, inside {r[2].lower()}" for r in function_rows()
        )  # fmt: skip
        + "."
    )
    return ReferenceSheet(
        slug="door-hardware-at-a-glance",
        revision=2,  # labels stack over the shapes in the SVG and PDF
        title="Door hardware at a glance: hands and lock functions",
        lede=(
            "Name a door's hand from its outside, the side it is locked against: the hinges "
            "are on your left or right, and the door swings away from you or, for a reverse "
            "hand, toward you."
        ),
        body=door_hardware_drawing(),
        alt=alt,
        notes=(
            "A pair's hand is its active leaf's. On an egress door the inside must open "
            "without a key, a tool or special knowledge, so a function keyed inside ("
            + ", ".join(locked_in)
            + ") is only for doors off the means of egress. Electrified "
            "functions also need their release on fire alarm and loss of power, as the egress "
            "rules say.",
        ),
        sources=tuple(
            dict.fromkeys(f"{_standard(f)} function descriptions, by reference" for f in functions)
        ),  # fmt: skip
        verify=("ANSI/BHMA A156 series function descriptions and IBC 2021 1010.2 (#412)",),
        formats=("wide", "letter", "a4"),
        data=(function_table(),),
        category="Physical security and A/V",
    )
