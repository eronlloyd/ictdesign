"""RF block diagrams drawn from a DAS tree, so the diagram and the levels cannot disagree.

``block_diagram`` lays out a ``network.wireless.das`` tree from its source, left to right:
coax as dashed links labeled with size, length and loss, passives, pads and amplifiers as
blocks, and each antenna with the EIRP it radiates per channel. The composite power at each
block's input is written above it. A coupler's through branch carries on along the row and its
tap drops to the row below; a splitter's branches stack the same way. Problems that
``das.check`` finds are numbered in red beside what they concern and listed under the drawing,
as ``schematic.models`` does. An amplifier named in ``optical`` is drawn as an RF over fiber
link: an electrical to optical converter, a fiber, and the optical to electrical end that
puts its gain back.

>>> from ictdesign.network.wireless.das import parse
>>> from ictdesign.schematic.rf import block_diagram
>>> tree = parse("BDA 33dBm/4 > coax:1/2:20 > split:2(ant:ceiling-omni:A1 | ant:ceiling-omni:A2)")
>>> d = block_diagram(tree, mhz=860)
>>> [type(e).__name__ for e in d.elements][:4]
['Box', 'Line', 'Link', 'Box']
>>> d.title
'BDA: DAS block diagram at 860 MHz'
"""

from collections.abc import Iterable
from typing import Any

from ..network.wireless.das import (
    Amp,
    Ant,
    Cable,
    Element,
    Loss,
    Pad,
    Split,
    Tap,
    Tree,
    check,
    downlink,
)
from ..network.wireless.problems import Problem
from .elements import Box, Line
from .elements import Element as Drawn
from .models import _Marks
from .schematic import Schematic
from .telecom import Link

__all__ = ["block_diagram"]

ROW_MM = 26.0  # one antenna's row
CABLE_MM = 30.0  # a coax run's length on the drawing
GAP_MM = 8.0  # between a block and the wire that leaves it


def _num(x: float) -> str:
    return f"{x:g}".replace("-", "−")


def _leaves(e: Element) -> int:
    if isinstance(e, Ant):
        return 1
    if isinstance(e, Split):
        return sum(_leaves(k) for k in e.branches)
    if isinstance(e, Tap):
        return _leaves(e.tap) + _leaves(e.through)
    return _leaves(e.next)


def _branch(ref: str, i: int) -> str:
    return f"{ref}.{i}.1"


def _next(ref: str) -> str:
    head, _, last = ref.rpartition(".")
    return f"{head}.{int(last) + 1}" if head else str(int(last) + 1)


class _Builder:
    def __init__(self, tree: Tree, mhz: float, problems: list[Problem], optical):
        self.d = Schematic(f"{tree.source.name}: DAS block diagram at {mhz:g} MHz")
        self.d.theta = 0.0
        self.tree, self.mhz = tree, mhz
        self.down = downlink(tree, mhz=mhz)
        self.problems, self.optical = problems, set(optical)
        self.marks = _Marks(self.d)

    def mark(self, box: Drawn, *keys: str) -> None:
        found = [p for p in self.problems if any(k in p.refs for k in keys)]
        self.marks.add((box.ne[0] + 1.0, box.ne[1] - 1.0), found, align="start")

    def block(self, text: str, at, ref: str, *keys: str, **data) -> Drawn:
        box = Box(text, id=f"n-{ref}", ref=ref, **data).at(at).anchor("west")
        level = self.down.inputs_dbm.get(ref)
        if level is not None:
            box.label(f"{_num(level)} dBm")
        self.d += box
        self.mark(box, ref, *keys)
        return box

    def wire(self, a, b) -> None:
        if abs(a[1] - b[1]) < 1e-9:
            self.d += Line().at(a).to(b)
            return
        self.d += Line().at(a).to((a[0], b[1]))
        self.d += Line().at((a[0], b[1])).to(b)

    def draw(self, e: Element, ref: str, at) -> None:
        y = at[1]
        if isinstance(e, Cable):
            loss = e.loss_db(self.mhz)
            link = Link("coaxial", id=f"n-{ref}", ref=ref).at(at).right().length(CABLE_MM)
            self.d += link.label(f"{e.coax} {e.length_m:g} m\n{_num(-loss)} dB")
            self.mark_link(link, ref)
            self.draw(e.next, _next(ref), link.end)
            return
        if isinstance(e, Ant):
            lvl = self.down.antenna(e.name)
            kind = e.antenna
            text = f"{e.name}\n{kind.name}\n{_num(lvl.eirp_per_channel_dbm)} dBm EIRP/ch"
            if e.offset_db:
                text += f"\n(offset {_num(e.offset_db)} dB)"
            box = Box(text, id=f"n-{e.name}", ref=ref, antenna=e.name).at(at).anchor("west")
            self.d += box.label(f"{_num(lvl.composite_dbm)} dBm")
            self.mark(box, ref, e.name)
            return
        if isinstance(e, Amp) and ref in self.optical:
            eo = self.block("E/O\nRF over fiber", at, ref)
            fiber = Link("smf-os2", id=f"n-{ref}-fiber").at(eo.east).right().length(CABLE_MM)
            self.d += fiber.label("fiber")
            oe = Box(f"O/E\n{_num(e.gain_db)} dB, NF {_num(e.noise_figure_db)} dB",
                     id=f"n-{ref}-oe").at(fiber.end).anchor("west")  # fmt: skip
            self.d += oe
            self.leave(oe, e.next, _next(ref))
            return
        if isinstance(e, Loss):
            box = self.block(f"Loss\n{_num(e.loss_db)} dB", at, ref)
        elif isinstance(e, Pad):
            box = self.block(f"Pad {_num(e.loss_db)} dB\n{e.power_w:g} W", at, ref)
        elif isinstance(e, Amp):
            box = self.block(f"Amp\n{_num(e.gain_db)} dB, NF {_num(e.noise_figure_db)} dB",
                             at, ref)  # fmt: skip
        elif isinstance(e, Split):
            box = self.block(f"Split\n{len(e.branches)}-way", at, ref)
            rows, kids = 0, list(enumerate(e.branches, 1))
            for i, kid in kids:
                start = (box.east[0] + GAP_MM, y + rows * ROW_MM)
                self.wire(box.east if rows == 0 else (box.east[0] + GAP_MM / 2, y), start)
                self.draw(kid, _branch(ref, i), start)
                rows += _leaves(kid)
            if len(kids) > 1:
                self.d += Line().at(box.east).to((box.east[0] + GAP_MM / 2, y))
            return
        elif isinstance(e, Tap):
            box = self.block(f"Tap\n{_num(e.coupling_db)} dB", at, ref)
            through = (box.east[0] + GAP_MM, y)
            self.wire(box.east, through)
            self.draw(e.through, _branch(ref, 2), through)
            drop = (box.south[0], y + _leaves(e.through) * ROW_MM)
            start = (box.east[0] + GAP_MM, drop[1])
            self.d += Line().at(box.south).to(drop).label("tap", "left")
            self.d += Line().at(drop).to(start)
            self.draw(e.tap, _branch(ref, 1), start)
            return
        else:  # pragma: no cover (every element is drawn above)
            raise TypeError(type(e).__name__)
        self.leave(box, e.next, _next(ref))

    def leave(self, box: Drawn, nxt: Element, ref: str) -> None:
        start = (box.east[0] + GAP_MM, box.east[1])
        self.wire(box.east, start)
        self.draw(nxt, ref, start)

    def mark_link(self, link: Drawn, ref: str) -> None:
        found = [p for p in self.problems if ref in p.refs]
        self.marks.add((link.center[0], link.center[1] + 6.0), found, align="middle")


def block_diagram(
    tree: Tree,
    *,
    mhz: float,
    uplink_mhz: float | None = None,
    problems: list[Problem] | None = None,
    optical: Iterable[str] = (),
    **check_kw: Any,
) -> Schematic:
    """A DAS tree's block diagram at ``mhz`` (its highest downlink frequency, where coax loses
    most): every block with the composite power at its input and every antenna with its EIRP
    per channel. ``problems`` are drawn in red where they are; by default they are what
    ``das.check`` finds at ``mhz`` and ``uplink_mhz`` (``**check_kw`` go to it: the spread
    target, the PIM requirement, the least EIRP). ``optical`` names the positions (``"3"``) of
    amplifiers that are RF over fiber links, drawn with their fiber.

    Parameters
    ----------
    tree
        The DAS tree.
    mhz
        The downlink frequency.
    uplink_mhz
        The uplink frequency, for the checks.
    problems
        The problems to draw; what ``das.check`` finds by default.
    optical
        The positions of amplifiers that are RF over fiber links.
    **check_kw
        Arguments of ``das.check``.

    Returns
    -------
    Schematic
        The block diagram.
    """
    if problems is None:
        problems = check(tree, downlink_mhz=mhz, uplink_mhz=uplink_mhz, **check_kw)
    b = _Builder(tree, mhz, problems, optical)
    src = tree.source
    text = f"{src.name}\n{_num(src.composite_dbm)} dBm, {src.carriers} ch"
    box = Box(text, id="n-source", source=src.name).at((0.0, 0.0)).anchor("west")
    b.d += box
    b.leave(box, tree.root, "1")
    for p in problems:  # problems of the whole tree (the spread) are listed, not placed
        if p.message not in b.marks.numbered:
            b.marks.numbered.append(p.message)
    bounds = b.d.bounds()
    if b.marks.numbered and bounds is not None:
        b.marks.list((bounds[0], bounds[3] + 8.0))
    return b.d
