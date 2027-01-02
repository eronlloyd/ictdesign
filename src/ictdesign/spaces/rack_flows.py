"""Where a fitted rack's cables go, as bands: each as wide as the number of cables in it
(#1041).

``rack_cabling.cabling_elevation`` draws every cable along its path, which shows the lanes on
the uprights and hides the counts. ``cable_flows`` draws the counts, as a
``draw.sankey.SankeyChart``: the rack in the middle, from top to bottom, what stays inside it at
the left and what leaves it at the right.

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
from dataclasses import dataclass, replace
from itertools import cycle
from typing import TYPE_CHECKING

from ..draw import MUTED, Drawing, Text, standard_layers
from ..draw.sankey import Flow as Band
from ..draw.sankey import SankeyChart
from .rack_cabling import Link, uplinks
from .racks import RackError

if TYPE_CHECKING:
    from .fitted_racks import FittedRack

__all__ = ["Block", "Flow", "cable_flows", "rack_blocks", "rack_flows"]

# Up to three kinds of cable of one look, in shades of its color.
_COLORS = {"singlemode": ("#a88700", "#d9a400", "#6b5600"),
           "multimode": ("#12807f", "#3fb5ae", "#0a4f4e"),
           "copper": ("#2a62c9", "#7aa2ea", "#173a7a")}  # fmt: skip
_WIDE_MM, _FONT_MM = 250.0, 4.0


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


def cable_flows(rack: FittedRack) -> Drawing:
    """The rack's cables as bands, each as wide as its count: what stays in the rack goes to the
    left, to the piece it ends in, and what leaves goes to the right, to the place outside. The
    equipment stands in the middle in the order it has in the rack, and each kind of cable has
    its own color. Notes name the equipment with no cables, and the interconnect cartridges,
    which join trays without any.

    Parameters
    ----------
    rack
        The rack, with its cables.

    Returns
    -------
    Drawing
        The drawing.
    """
    blocks, flows = rack_blocks(rack), rack_flows(rack)
    title = f"{rack.name}: {len(rack.links)} cables"
    notes = _notes(rack, blocks, {f.block for f in flows})
    names = [f"{f'{b.count} × ' if b.count > 1 else ''}{b.name}, {b.units}" for b in blocks]
    desc = f"{len(rack.links)} cables of {rack.name} as bands as wide as their count."
    if not flows:
        d = Drawing(units="mm", title=f"{rack.name}, cable flows", desc=desc,
                    layers=standard_layers())  # fmt: skip
        d.add(*(Text(0, i * 1.5 * _FONT_MM, line, _FONT_MM, anchor="start", layer="notes",
                     color=MUTED) for i, line in enumerate((title, *notes))))  # fmt: skip
        return d.fit(3)
    shades = {look: cycle(colors) for look, colors in _COLORS.items()}
    kinds = {f.kind: f.look for f in flows}
    colors = {kind: next(shades[look]) for kind, look in kinds.items()}
    bands = []
    for f in flows:
        end, block = f.to[:1].upper() + f.to[1:].replace("\n", ", "), names[f.block]
        if not f.leaves and end[1:2].islower():  # a word, not a name in capitals
            end = end[:1].lower() + end[1:]
        a, b = (block, end) if f.leaves else (f"Ports of {end}", block)
        bands.append(Band(a, b, f.count, kind=f.kind, color=colors[f.kind]))
    used = [names[i] for i in sorted({f.block for f in flows})]
    sides = {f.leaves for f in flows}
    stages = (*(("Stays in the rack",) if False in sides else ()), "The rack, top to bottom",
              *(("Leaves the rack",) if True in sides else ()))  # fmt: skip
    chart = SankeyChart(
        tuple(bands), unit="cables", title=title, notes=notes, keep=tuple(used), balance=False,
        stages=stages, legend=True, step_mm=_WIDE_MM * 0.22, width_mm=_WIDE_MM,
        height_mm=_FONT_MM * (16 + 6.5 * len(used) + 1.6 * len(notes)),
        font_mm=_FONT_MM)  # fmt: skip
    return replace(chart.drawing(), title=f"{rack.name}, cable flows", desc=desc)


def _notes(rack: FittedRack, blocks: tuple[Block, ...], cabled: set[int]) -> tuple[str, ...]:
    """What the bands leave out: equipment with no cables, and the cartridges that need none."""
    out = []
    if bare := [b for i, b in enumerate(blocks) if i not in cabled]:
        out.append("No cables start at " + ", ".join(f"{b.name} ({b.units})" for b in bare) + ".")
    if inner := rack.interconnect():
        out.append(f"{inner['cartridges']} interconnect cartridges join trays at "
                   f"{inner['connectors']} connectors, with no cables.")  # fmt: skip
    return tuple(out)
