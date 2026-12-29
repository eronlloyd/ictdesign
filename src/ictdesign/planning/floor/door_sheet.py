"""A planned hall's secured doors as plain data, on its plan and as schedules (#994).

``said`` and ``notes`` tell what ``planning.floor.door_security`` worked out. ``add_doors`` marks
what is at each door on the hall's plan: its lock, reader, contact, exit sensor, release and alarm.
``door_sheet`` is the door schedule, the hardware sets, the cables and what the controller has to
hold. ``ictutils hall-plan`` writes it as ``layout-1-doors.svg``. The guide
[Secure a hall's doors](https://www.ictdesign.dev/howto/secure-hall-doors/) uses it.

>>> from ictdesign.planning.floor.door_security import DoorSecurity, secure
>>> from ictdesign.planning.floor.doors import DoorUse, with_uses
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, rect
>>> way_in = Keepout("D1", rect(0, 500, 100, 1000), "door")
>>> room = Layout(Floor("Hall", rect(0, 0, 20_000, 10_000), [way_in]))
>>> found = secure(with_uses(room, [DoorUse("D1", ("check-in",))]), DoorSecurity(camera=""))
>>> [(m.letter, m.what) for m in marks(found.doors[0])]
[('L', 'lock'), ('R', 'card reader'), ('C', 'door contact'), ('X', 'exit sensor')]
>>> print(notes(found)[0])
the doors take 1 reader port, 2 inputs and 1 output, and hold 0.35 A at 24 V.
>>> door_sheet(found, "Hall 1").title
'Hall 1: doors'
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ...draw import Circle, Component, Drawing, Group, Layer, Text, Transform, Use
from ...draw.sheets import Column, Table
from ...geometry.plan import bounding_box
from ...precision import fmt
from ...security.lock_power import battery_ah_for
from ...security.sheets import door_schedule, hardware_schedule
from ...security.wiring import cable_schedule

if TYPE_CHECKING:
    from ...geometry.plan import Box, Point
    from .door_security import SecuredDoor, SecuredHall

__all__ = ["DoorMark", "add_doors", "door_sheet", "marks", "notes", "said"]

LAYER = "security/access"
_MARKS = {
    "electrified-lock": ("L", "lock"), "electric-strike": ("L", "lock"),
    "electromagnetic-lock": ("L", "lock"), "reader": ("R", "card reader"),
    "door-position-switch": ("C", "door contact"), "request-to-exit": ("X", "exit sensor"),
    "manual-release": ("B", "button to leave by"), "exit-alarm": ("A", "exit alarm"),
}  # fmt: skip
_COLOR = "#7c2d12"
_RING, _STEP = 210.0, 480.0  # a mark's radius, and from one to the next
_TEXT, _GAP = 2.6, 9.0  # the tables', in mm of a sheet their own size


@dataclass(frozen=True, slots=True)
class DoorMark:
    """A device at a door: the ``letter`` that marks it, ``what`` it is, its kind and its place on
    the plan."""

    letter: str
    what: str
    kind: str
    at: Point


def marks(door: SecuredDoor) -> list[DoorMark]:
    """The devices at a door, in a row outside its wall.

    Parameters
    ----------
    door
        The door.

    Returns
    -------
    list[DoorMark]
        Its lock, reader, contact, exit sensor, release and alarm, those it has.
    """
    there = {h.category for h in door.hardware.items}
    there |= {"reader"} if door.door.readers else set()
    kinds = [k for k in _MARKS if k in there]
    (x, y), (ix, iy) = door.at, door.inward
    out = []
    for n, k in enumerate(kinds):
        along = (n - (len(kinds) - 1) / 2) * _STEP
        out.append(DoorMark(*_MARKS[k], k, (x - ix * 520 - iy * along, y - iy * 520 + ix * along)))
    return out


def boxes(found: SecuredHall) -> list[Box]:
    """The floor and the wall a door's marks and its tag take on the plan, for other tags to keep
    off.

    Parameters
    ----------
    found
        The doors.

    Returns
    -------
    list[Box]
        A box for the marks of each door, and one for its tag.
    """
    out = []
    for door in found.doors:
        half = max((len(marks(door)) - 1) / 2 * _STEP + _RING, 700)
        (x, y), (ix, iy) = door.at, door.inward
        for a, b in ((-520 - _RING, -520 + _RING), (100, 1200)):
            ends = [
                (x + ix * d - iy * s, y + iy * d + ix * s) for d in (a, b) for s in (-half, half)
            ]
            out.append(bounding_box(ends))
    return out


def add_doors(d: Drawing, found: SecuredHall) -> Drawing:
    """Mark what is at each door on a hall's plan, with what the letters mean under it.

    Parameters
    ----------
    d
        The plan, as ``spaces.floor.floor_plan`` draws it.
    found
        The doors.

    Returns
    -------
    Drawing
        The same drawing.
    """
    d.layers.setdefault(LAYER, Layer(label="Locks and readers"))
    used, box = dict[str, str](), d.bounds()
    for door in found.doors:
        for m in marks(door):
            used[m.letter] = m.what
            (x, y), title = m.at, f"{door.name}: {m.what}"
            d.add(Circle(x, y, _RING, fill="#ffffff", stroke=_COLOR, width=35, layer=LAYER,
                         title=title),
                  Text(x, y, m.letter, 250, color=_COLOR, layer=LAYER, title=title))  # fmt: skip
    if used and box:
        size = max((box[2] - box[0]) / 140, 150)
        what = ", ".join(f"{k} {v}" for k, v in used.items())
        d.add(Text(box[0], box[3] + size * 1.5, f"At the doors: {what}.", size, anchor="start",
                   layer=LAYER))  # fmt: skip
    return d


def _held_a(found: SecuredHall) -> float:
    return round(sum(c.held_a for c in found.circuits), 2)


def said(found: SecuredHall) -> dict[str, Any]:
    """The secured doors as plain data.

    Parameters
    ----------
    found
        The doors.

    Returns
    -------
    dict
        ``people`` and whether that number is ``people_assumed``; the ``doors``, each with its
        ``hardware_set``, ``lock`` (empty for a set of the hall's own), ``readers``, ``leaves``,
        ``swing``, ``handing``, what is ``assumed`` and, with a controller, its ``rack`` and
        ``cable_m``; the ``readers``, ``inputs`` and ``outputs`` a controller needs, and the current
        its supply holds (``held_a``); and the ``problems``, each with its ``severity``.
    """
    p = found.points
    return {
        "people": found.people, "people_assumed": found.people_assumed,
        "doors": [{"door": d.name, "use": d.use, "hardware_set": d.hardware.name, "lock": d.lock,
                   "readers": len(d.door.readers), "leaves": d.opening.leaves,
                   "swing": d.swing, "handing": d.opening.handing, "assumed": list(d.assumed),
                   **({"rack": d.rack, "cable_m": d.cable_m} if d.cable_m is not None else {})}
                  for d in found.doors],
        "readers": p.readers, "inputs": p.inputs, "outputs": p.outputs,
        "held_a": _held_a(found),
        "problems": [{"kind": x.kind, "severity": x.severity, "message": x.message}
                     for x in found.problems],
    }  # fmt: skip


def _many(n: int, one: str) -> str:
    return f"{n:,} {one}{'' if n == 1 else 's'}"


def notes(found: SecuredHall) -> list[str]:
    """What the doors take and what is wrong with them, in sentences.

    Parameters
    ----------
    found
        The doors.

    Returns
    -------
    list[str]
        What a controller has to hold, what is assumed, and each problem.
    """
    p, c = found.points, found.want.controller
    volts = c.voltage_v if c else 24
    out = [f"the doors take {_many(p.readers, 'reader port')}, {_many(p.inputs, 'input')} and "
           f"{_many(p.outputs, 'output')}, and hold {fmt(_held_a(found), 'held_a', places=2)} at "
           f"{volts:g} V."]  # fmt: skip
    if found.people_assumed:
        out.append(f"the ways out are checked for {_many(found.people, 'person')}, from the floor "
                   "area: give the number the architect uses."
                   .replace("persons", "people"))  # fmt: skip
    if ours := [d.name for d in found.doors if "hardware" in d.assumed]:
        out.append(f"the hardware of {', '.join(ours)} is our own proposal, by what the door is "
                   "for: the security designer confirms it.")  # fmt: skip
    return out + [x.message for x in found.problems]


def _controller(found: SecuredHall) -> Table | None:
    """What the doors need of the controller beside what it has."""
    c, p = found.want.controller, found.points
    if c is None:
        return None
    held, inrush = _held_a(found), round(sum(x.inrush_a for x in found.circuits), 2)

    def amps(v: float) -> str:
        return fmt(v, "held_a", places=2)

    rows = [("Reader ports", str(p.readers), str(c.readers)),
            ("Inputs", str(p.inputs), str(c.inputs)),
            ("Outputs", str(p.outputs), str(c.outputs)),
            ("Fused outputs of the supply", str(len(found.circuits)), str(c.supply_outputs)),
            ("Current held", amps(held), amps(c.supply_a)),
            ("Current as every lock moves", amps(inrush), amps(c.supply_a)),
            (f"Battery, UL 294 standby level {c.standby}",
             f"{battery_ah_for(found.circuits, c.standby):g} Ah",
             f"{c.battery_ah:g} Ah")]  # fmt: skip
    return Table(c.name, [Column("What", 70), Column("Needed", 26, align="end"),
                          Column("There", 26, align="end")], rows, _TEXT)  # fmt: skip


def door_sheet(found: SecuredHall, name: str = "") -> Drawing:
    """The schedules of a hall's doors on one sheet.

    Parameters
    ----------
    found
        The doors.
    name
        The hall's name, for the title.

    Returns
    -------
    Drawing
        The door schedule, the hardware sets, the cables and the controller, if there is one, and
        what is wrong or assumed.
    """
    title = f"{name}: doors" if name else "Doors"
    d = Drawing(units="mm", title=title, layers={"schedules": Layer(label="Schedules")})
    d.add(Text(0, -8, title, 5, anchor="start", layer="schedules"))
    tables = [door_schedule(found.schedule, size=_TEXT),
              hardware_schedule(found.schedule, size=_TEXT)]  # fmt: skip
    if (cables := found.cables()) and (panel := _controller(found)):
        tables += [cable_schedule(cables, size=_TEXT), panel]
    tables.append(Table("To confirm or put right", [Column("What", 200)],
                        [(x[0].upper() + x[1:],) for x in notes(found)[1:]] or [("Nothing.",)],
                        _TEXT, ["The codes cited need validation; the authority having "
                                "jurisdiction always wins."]))  # fmt: skip
    y = 0.0
    for n, t in enumerate(tables):
        d.add(Group((Use(Component(f"doors-{n}", tuple(t.draw(0, 0))),
                         Transform(1, 0, 0, 1, 0, y)),), layer="schedules"))  # fmt: skip
        y += t.height() + _GAP
    return d.fit(5)
