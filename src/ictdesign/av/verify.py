"""A verification checklist for an A/V room, after the phases and practice of ANSI/AVIXA
D402.02 (performance verification): what the design checks already prove, and what someone
must still verify on site.

A ``Checklist`` holds items in the standard's phases: pre-integration, systems integration,
post-integration and closeout. ``add_check`` adds an item that one of the library's checks
decides: it passes when the check finds no error, and its warnings go in the note.
``add_item`` adds an item to verify on site, which stays open until someone records a result.
``room_checklist`` starts a room's list from its design checks and the on-site items in
``data/av_verify.toml``:

>>> from ictdesign.av.devices import Device
>>> from ictdesign.av.display import Display, Image
>>> from ictdesign.av.rooms import Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> room = Room("Conference 2.104", rect(0, 0, 6000, 8000), type="conference", seats=14)
>>> seats = arrange(room)
>>> c = room_checklist(room, seats, [Display("D-1", Image.from_diagonal(diagonal_in=86))],
...                    [Device("SP-1", "scheduler", wall=3, offset_mm=2000, outside=True)])
>>> c.summary()
{'pass': 2, 'fail': 2, 'open': 7}
>>> for i in c.items:
...     if i.result == "fail":
...         print(i.id, i.category, "|", i.note[:72])
PRE-4 Seating | Conference 2.104: the boardroom (one table) layout seats 13, not the 14
PRE-5 Video | Conference 2.104: seat E1 is 6.89 m from D-1; an image 1070.9 mm high at

Any other check adds its own item, such as a signal graph's from ``av.signal.check``. An
item someone verifies on site gets its result with ``record``:

>>> c.add_check("Signal", "Signal flow: ports, transports and lengths.", [],
...             phase="systems-integration")
'SYS-2'
>>> c.record("SYS-1", "pass", note="Image 1071 mm high, measured.")
>>> c.summary()
{'pass': 4, 'fail': 2, 'open': 6}

Every value is pending validation (#411).
"""

from collections.abc import Sequence
from dataclasses import dataclass, replace
from functools import cache
from typing import TYPE_CHECKING, Literal

from .. import data
from ..errors import ICTDesignError
from .problems import Problem

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table
    from .rooms import Room
    from .seating import SeatingPlan


__all__ = ["Checklist", "Item", "VerifyError", "phases", "room_checklist"]

Result = Literal["pass", "fail", "open"]


class VerifyError(ICTDesignError):
    """A checklist item the library cannot make sense of."""


@cache
def _phases() -> dict[str, str]:
    return {r["slug"]: r["name"] for r in data.rows("av_verify", "phase")}


@cache
def _prefixes() -> dict[str, str]:
    return {r["slug"]: r["prefix"] for r in data.rows("av_verify", "phase")}


@cache
def _items() -> list[dict]:
    return data.rows("av_verify", "item")


def phases() -> list[str]:
    """The verification phases in order."""
    return list(_phases())


@dataclass(frozen=True, slots=True)
class Item:
    """One checklist item: its ``id``, ``phase``, ``category``, ``text``, ``result`` (pass,
    fail or open), a ``note``, whether a design ``check`` decided it, and its ``source``."""

    id: str
    phase: str
    category: str
    text: str
    result: Result = "open"
    note: str = ""
    check: bool = False
    source: str = ""


class Checklist:
    """A room's verification checklist: ``items`` in phase order, numbered within each phase
    (``PRE-1``, ``SYS-1``, ``POST-1``, ``CLOSE-1``)."""

    def __init__(self, name: str):
        self.name = name
        self._items: list[Item] = []

    @property
    def items(self) -> list[Item]:
        """The items, in phase order and then in the order added."""
        order = phases()
        return sorted(self._items, key=lambda i: order.index(i.phase))

    def _next(self, phase: str) -> str:
        if phase not in _phases():
            raise VerifyError(f"Unknown phase “{phase}”; one of {', '.join(_phases())}.")
        n = sum(1 for i in self._items if i.phase == phase) + 1
        return f"{_prefixes()[phase]}-{n}"

    def add_item(self, category: str, text: str, *, phase: str = "post-integration",
                 source: str = "") -> str:  # fmt: skip
        """Add an item to verify on site, open until ``record``; returns its id."""
        ident = self._next(phase)
        self._items.append(Item(ident, phase, category, text, source=source))
        return ident

    def add_check(self, category: str, text: str, problems: Sequence[Problem], *,
                  phase: str = "pre-integration") -> str:  # fmt: skip
        """Add an item a design check decides: it passes when ``problems`` hold no error,
        and fails otherwise; the problems' messages go in its note. Returns its id."""
        errors = [p for p in problems if p.severity == "error"]
        note = " ".join(p.message for p in problems)
        ident = self._next(phase)
        sources = sorted({p.source for p in problems if p.source})
        self._items.append(Item(ident, phase, category, text,
                                "fail" if errors else "pass", note, True,
                                "; ".join(sources)))  # fmt: skip
        return ident

    def record(self, ident: str, result: Result, *, note: str = "") -> None:
        """Record a result for an item: ``pass`` or ``fail``, with a note."""
        if result not in ("pass", "fail", "open"):
            raise VerifyError("A result is 'pass', 'fail' or 'open'.")
        for k, item in enumerate(self._items):
            if item.id == ident:
                self._items[k] = replace(item, result=result, note=note or item.note)
                return
        raise VerifyError(f"{self.name} has no item {ident}.")

    def summary(self) -> dict[str, int]:
        """How many items pass, fail and are still open."""
        out = {"pass": 0, "fail": 0, "open": 0}
        for i in self._items:
            out[i.result] += 1
        return out

    def table(self, *, title: str = "") -> "Table":
        """The checklist as a ``draw.sheets.Table``: each item's id, phase, category, text,
        whether the design or the site decides it, its result and note."""
        from ..draw.sheets import Column, Table

        names = _phases()
        rows = [(i.id, names[i.phase], i.category, i.text, "design" if i.check else "site",
                 i.result, i.note) for i in self.items]  # fmt: skip
        cols = [Column("Item", 18), Column("Phase", 30), Column("Category", 26),
                Column("Verify", 80), Column("By", 14), Column("Result", 16),
                Column("Note", 70)]  # fmt: skip
        return Table(title or f"{self.name}: verification checklist", cols, rows, size=3.2)


def room_checklist(
    room: "Room",
    seating: "SeatingPlan | None" = None,
    displays: Sequence = (),
    devices: Sequence = (),
) -> Checklist:
    """A room's checklist: an item for each design check that applies (``av.rooms``,
    ``av.seating``, ``av.display`` for each display, ``av.devices``), and the on-site items of
    ``data/av_verify.toml`` for the room, its seating, each display and each device."""
    from . import devices as av_devices
    from . import display as av_display
    from . import rooms as av_rooms
    from . import seating as av_seating

    c = Checklist(room.name)

    def site(applies: str, name: str = "") -> None:
        for row in _items():
            if row["applies"] == applies:
                c.add_item(row["category"], row["text"].format(name=name), phase=row["phase"],
                           source=row["source"])  # fmt: skip

    site("room")
    if seating is not None:
        site("seating")
    for d in displays:
        site("display", d.name)
    for d in devices:
        site("device", d.name)
    c.add_check("Room", "Room size, occupant load and openings checked (av.rooms).",
                av_rooms.check(room))  # fmt: skip
    if seating is not None:
        c.add_check("Seating", "Seating layout, row clearances and accessible seats checked "
                    "(av.seating).", av_seating.check(seating))  # fmt: skip
        for d in displays:
            c.add_check("Video", f"{d.name}: image size and viewing angles checked against the "
                        "seats (av.display).", av_display.check(seating, d))  # fmt: skip
    if devices:
        c.add_check("Accessibility", "Device positions and reach ranges checked (av.devices).",
                    av_devices.check(room, devices))  # fmt: skip
    return c
