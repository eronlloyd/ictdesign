"""Where a fitted rack's cables go, as bands: each as wide as the number of cables in it
(#1041).

``rack_cabling.cabling_elevation`` draws every cable along its path, which shows the lanes on
the uprights and hides the counts. ``cable_flows`` draws the counts: the rack in the middle, what
stays inside it at the left and what leaves it at the right.

>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> cabled = fitted_rack("mgx-1.2-cabled")
>>> [(f.count, f.kind, f.to) for f in rack_flows(cabled) if f.leaves]
[(2, 'LC/UPC, OM4', 'management spine'), (40, 'MPO-16/APC, OS2', 'leaf switches'), \
(32, 'MPO-16/APC, OS2', 'leaf switches')]
>>> [b.units for b in rack_blocks(cabled) if b.kind == "compute"]
['units 27 to 36', 'units 10 to 17']
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from itertools import groupby
from typing import TYPE_CHECKING

from ..draw import INK, MUTED, Drawing, Line, Polygon, Rect, Style, Text, standard_layers
from ..draw.text import wrap
from .rack_cabling import Link, uplinks
from .racks import RackError

if TYPE_CHECKING:
    from .fitted_racks import FittedRack

__all__ = ["Block", "Flow", "cable_flows", "rack_blocks", "rack_flows"]

_LOOKS = {"singlemode": ("#f3d567", "#a88700"), "multimode": ("#93d3d3", "#12807f"),
          "copper": ("#a4bdec", "#2a62c9")}  # fmt: skip
_LEFT, _BAR, _RACK, _WIDE = 262.0, 14.0, 430.0, 250.0  # the columns, in drawing mm
_REACH = 154.0  # between a column of ends and the rack
_UNIT, _LEAST = 15.0, 50.0  # a unit's height, and a block's least: two lines of text
_PER_CABLE = 3.0  # a cable's width in a band, at most


@dataclass(frozen=True, slots=True)
class Block:
    """Pieces of one kind that stand one above the other: ``name``, their lowest and highest
    unit, and how many there are."""

    name: str
    kind: str
    low: int
    high: int
    count: int

    @property
    def units(self) -> str:
        """``unit 45`` or ``units 10 to 17``."""
        one = self.low == self.high
        return f"unit {self.low}" if one else f"units {self.low} to {self.high}"


@dataclass(frozen=True, slots=True)
class Flow:
    """``count`` cables of one ``kind`` from a block to one end: a piece in the rack, or, when it
    ``leaves``, a place outside."""

    count: int
    source: str
    to: str
    kind: str
    look: str
    leaves: bool
    block: int


def _look(link: Link) -> str:
    kind = link.assembly.type
    if kind.startswith("smf"):
        return "singlemode"
    return "multimode" if kind.startswith(("mmf", "aoc")) else "copper"


def rack_blocks(rack: FittedRack) -> tuple[Block, ...]:
    """The rack's equipment from the top down, with pieces of one kind that touch as one block."""
    out: list[Block] = []
    for p in sorted(rack.placed, key=lambda p: p.unit):
        units = rack.units(p)
        last = out[-1] if out else None
        if last and last.name == p.item.name and last.high + 1 == units[0]:
            out[-1] = Block(last.name, last.kind, last.low, units[-1], last.count + 1)
        else:
            out.append(Block(p.item.name, p.item.kind, units[0], units[-1], 1))
    return tuple(reversed(out))


def _kind(link: Link) -> str:
    """A cable in a few words: ``MPO-16/APC, OS2``."""
    end, (family, _, grade) = link.assembly.a, link.assembly.type.partition("-")
    names = {"8p8c": "RJ45", "": "module"}
    connector = names.get(end.connector, end.connector.upper())
    if end.connector == "mpo":
        connector += f"-{link.assembly.profile.a_positions}"
    if end.polish:
        connector += f"/{end.polish.upper()}"
    return f"{connector}, {(grade or family).upper().replace('CAT', 'Cat ')}"


def rack_flows(rack: FittedRack) -> tuple[Flow, ...]:
    """The rack's cables counted by the block they start in and the end they go to: a piece in
    the rack, with its unit, or a place outside. Blocks go from the top down.

    Raises
    ------
    RackError
        A cable starts or ends at a unit with nothing in it.
    """
    blocks = rack_blocks(rack)
    at = {str(u): i for i, b in enumerate(blocks) for u in range(b.low, b.high + 1)}
    names = {str(p.unit): f"{p.item.name}\nunit {p.unit}" for p in rack.placed}
    outside = {id(k) for k in uplinks(rack)}
    counts: Counter[tuple] = Counter()
    for k in rack.links:
        unit, far = k.a.partition("/")[0], k.b.partition("/")[0]
        if unit not in at or (far and far not in names):
            raise RackError(f"{k.name}: there is nothing at one of its units.")
        leaves = id(k) in outside
        to = (k.to or "outside the rack") if leaves else names[far]
        counts[at[unit], to, _kind(k), _look(k), leaves] += 1
    return tuple(Flow(n, blocks[i].name, to, kind, look, leaves, i)
                 for (i, to, kind, look, leaves), n in sorted(counts.items()))  # fmt: skip


def _curve(x0: float, a: tuple[float, float], x1: float, b: tuple[float, float]) -> tuple:
    """A band from the heights ``a`` at ``x0`` to ``b`` at ``x1``, level at both ends."""
    steps = [k / 24 for k in range(25)]
    ease = [t * t * (3 - 2 * t) for t in steps]
    top = [(x0 + (x1 - x0) * t, a[0] + (b[0] - a[0]) * e) for t, e in zip(steps, ease, strict=True)]
    low = [(x0 + (x1 - x0) * t, a[1] + (b[1] - a[1]) * e) for t, e in zip(steps, ease, strict=True)]
    return (*top, *reversed(low))


def cable_flows(rack: FittedRack) -> Drawing:
    """The rack's cables as bands, each as wide as its count: what stays in the rack goes to the
    left, by the piece it ends in, and what leaves goes to the right, by the place. The rack
    itself is a column of blocks from top to bottom, not to scale, and a bar along it stands for
    the interconnect cartridges, which join its trays with no cable.

    Parameters
    ----------
    rack
        The rack, with its cables.

    Returns
    -------
    Drawing
        The drawing.
    """
    from .rack_equipment import EQUIPMENT_STYLES

    blocks, flows = rack_blocks(rack), rack_flows(rack)
    d = Drawing(units="mm", title=f"{rack.name}, cable flows", font=16.0, stroke=0.8,
                desc=f"{len(rack.links)} cables of {rack.name} as bands as wide as their count.",
                layers=standard_layers(), styles=dict(EQUIPMENT_STYLES))  # fmt: skip
    d.styles |= {f"flow-{k}": Style(layer="equipment", fill=fill, stroke=line, width=0.8)
                 for k, (fill, line) in _LOOKS.items()}  # fmt: skip
    d.styles |= {"flow-name": Style(layer="equipment/labels", color=INK),
                 "flow-note": Style(layer="notes", color=MUTED),
                 "flow-end": Style(layer="equipment", fill="#52514e"),
                 "flow-edge": Style(layer="notes", stroke=MUTED, width=1.2, dash=True)}  # fmt: skip

    # The rack: blocks as tall as their units, with a gap where units are free.
    tops: list[float] = []
    y, above = 0.0, None
    for b in blocks:
        if above is not None:
            y += 16.0 if above.low - b.high > 1 else 3.0
        tops.append(y)
        y += max(b.count * _UNIT, _LEAST)
        above = b
    bottom = y
    tall = [max(b.count * _UNIT, _LEAST) for b in blocks]

    # One width for every cable, so that the fullest block still holds its bands.
    side = Counter((f.block, f.leaves) for f in flows for _ in range(f.count))
    each = min([_PER_CABLE, *(tall[i] * 0.86 / n for (i, _), n in side.items())])

    x0, x1 = _RACK, _RACK + _WIDE
    joined = [i for i, b in enumerate(blocks) if b.kind in ("compute", "switch")
              and any(c.kind == "interconnect" for p in rack.placed if p.item.name == b.name
                      for c in p.item.connections)]  # fmt: skip
    inner = rack.interconnect() if joined else {}
    wide = _WIDE - (34 if inner else 0)
    for b, top, high in zip(blocks, tops, tall, strict=True):
        style = f"{'power' if b.kind.startswith(('power', 'battery')) else b.kind}-front"
        d.add(Rect(x0, top, _WIDE, high, style=style if style in d.styles else "compute-front",
                   title=b.name))  # fmt: skip
        words = wrap(f"{b.count} × {b.name}" if b.count > 1 else b.name, 13, wide - 14)[:2]
        d.add(Text(x0 + wide / 2, top + high / 2 - 8, "\n".join(words), 13, style="flow-name"),
              Text(x0 + wide / 2, top + high / 2 + 8 + 8 * (len(words) - 1), b.units, 11,
                   style="flow-note"))  # fmt: skip
    if inner:
        top, low = tops[joined[0]], tops[joined[-1]] + tall[joined[-1]]
        d.add(Rect(x1 - 30, top, 22, low - top, rx=4, style="switch-side",
                   title="interconnect cartridges"),
              Text(x1 - 19, (top + low) / 2, f"{inner['cartridges']} interconnect cartridges, "
                   f"{inner['connectors']} connectors, no cables", 12, color="#ffffff",
                   rotate=90, layer="equipment/labels"))  # fmt: skip

    for leaves in (False, True):
        mine = [f for f in flows if f.leaves is leaves]
        if not mine:
            continue
        near = x1 if leaves else x0
        far = near + _REACH if leaves else near - _REACH
        ends: dict[str, list[Flow]] = {}
        for f in mine:
            ends.setdefault(f.to, []).append(f)
        middle = {i: tops[i] + tall[i] / 2 for i in range(len(blocks))}
        order = sorted(ends, key=lambda t: sum(f.count * middle[f.block] for f in ends[t])
                       / sum(f.count for f in ends[t]))  # fmt: skip
        rooms = [max(sum(f.count for f in ends[t]) * each, 74.0) for t in order]
        at = max((bottom - sum(rooms) - 26 * (len(rooms) - 1)) / 2, 0.0)
        place: dict[int, float] = {}  # where the next band of each block starts
        for i in {f.block for f in mine}:
            place[i] = middle[i] - side[i, leaves] * each / 2
        starts: dict[int, tuple[float, float]] = {}
        for _, group in groupby(sorted(mine, key=lambda f: (f.block, order.index(f.to))),
                                key=lambda f: f.block):  # fmt: skip
            for f in group:
                starts[id(f)] = (place[f.block], place[f.block] + f.count * each)
                place[f.block] = starts[id(f)][1]
        for to, room in zip(order, rooms, strict=True):
            total = sum(f.count for f in ends[to])
            y = at + (room - total * each) / 2
            d.add(Rect(min(far, far + (_BAR if leaves else -_BAR)), y, _BAR, total * each,
                       style="flow-end", title=to.replace("\n", ", ")))  # fmt: skip
            for f in ends[to]:
                out, end = starts[id(f)], (y, y + f.count * each)
                title = f"{f.count} × {f.kind}: {f.source} to {to}".replace("\n", ", ")
                d.add(Polygon(_curve(near, out, far, end), style=f"flow-{f.look}", title=title))
                size = min(15.0, max(f.count * each * 0.8, 11.0))
                x = near + (_REACH * 0.13 if leaves else -_REACH * 0.13)
                over = f.count * each < 12
                d.add(Text(x, out[0] - 8 if over else sum(out) / 2, f"{f.count}", size,
                           style="flow-name"))  # fmt: skip
                y = end[1]
            _name_end(d, to, ends[to], far, at + room / 2, leaves)
            at += room + 26
    if any(f.leaves for f in flows):
        d.add(Line(x1 + _REACH * 0.5, -34, x1 + _REACH * 0.5, bottom + 14, style="flow-edge"),
              Text(x1 + _REACH * 0.5 + 8, -26, "Leaves the rack", 13, anchor="start",
                   style="flow-note"))  # fmt: skip
    if not all(f.leaves for f in flows):
        d.add(Text(x0 - 8, -26, "Stays in the rack", 13, anchor="end", style="flow-note"))
    d.add(Text(x0 + _WIDE / 2, -26, "The rack, top to bottom", 13, style="flow-note"),
          Text(x0 + _WIDE / 2, bottom + 34, f"{rack.name}: {len(rack.links)} cables", 18),
          Text(x0 + _WIDE / 2, bottom + 58, "A band is as wide as its number of cables. "
               "Heights in the rack are not to scale.", 12, style="flow-note"))  # fmt: skip
    return d.fit(12)


def _name_end(d: Drawing, to: str, flows: list[Flow], x: float, y: float, leaves: bool) -> None:
    """What an end is, how many cables it takes, and of which kinds."""
    x += (_BAR + 10) * (1 if leaves else -1)
    anchor = "start" if leaves else "end"
    kinds: Counter[str] = Counter()
    for f in flows:
        kinds[f.kind] += f.count
    lines = [
        w for part in (to[:1].upper() + to[1:]).split("\n") for w in wrap(part, 14, _LEFT - 30)
    ]
    lines += [f"{n} × {kind}" for kind, n in kinds.items()]
    named = len(lines) - len(kinds)
    y -= (len(lines) - 1) * 9
    for i, line in enumerate(lines):
        d.add(Text(x, y + i * 18, line, 14 if i < named else 12, anchor=anchor,
                   style="flow-name" if i < named else "flow-note"))  # fmt: skip
