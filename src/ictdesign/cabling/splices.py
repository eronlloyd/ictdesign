"""Fiber splices: which strand meets which, in which tray, and the splice diagram.

A ``FiberCable`` has its fibers in buffer tubes, numbered and colored by the TIA-598 code
(``strand`` gives a fiber's tube, colors and stripe). A ``SplicePlan`` joins fibers of cables
on the A side to fibers of cables on the B side, in splice trays; ``check`` finds fibers used
twice, fibers a cable doesn't have and trays over capacity; ``schedule`` lists every splice as
a row for a table or CSV; and ``splice_diagram`` draws a sheet to the Splice.me proposal for a
splice diagram standard: a title block, A cables in a column on the left and B cables on the
right (splitters too, as ``Splitter``), and nothing between them but the splices, computed from
the plan instead of placed by hand; ``bedsheet`` puts a network's sheets on a grid of pages.
Each splice is a group with a ``Meta`` (kind ``splice``) for ``to_svg(interactive=True)``, so
hovering one lights up the whole path from fiber to fiber.

>>> a, b = FiberCable("F1", 24), FiberCable("D1", 12)
>>> plan = SplicePlan([a], [b], tray_capacity=12)
>>> plan.join(a, 1, b, 1, count=12)
>>> [row[0] for row in schedule(plan)][:2], check(plan)
([1, 1], [])
>>> strand(a, 14)
Strand(fiber=14, tube=2, tube_color='Orange', color='Orange', stripe='', port='', tube_stripe='')
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import cache
from typing import Literal, get_args

from ..data import rows
from ..draw import (
    Drawing,
    Group,
    Meta,
    Polyline,
    Rect,
    Style,
    Text,
    Transform,
    standard_layers,
    truncate,
)
from ..errors import ICTDesignError
from ..problems import Problem
from ..schedules import csv_text
from ..serialize import from_dict as _from_dict
from ..serialize import to_dict as _to_dict


class SpliceError(ICTDesignError):
    """A splice plan the library can't use."""


@cache
def colors() -> tuple[tuple[str, str, str], ...]:
    """The twelve colors as (name, abbreviation, hex), in TIA-598 order."""
    found = sorted(rows("fiber_colors", "color"), key=lambda r: r["position"])
    return tuple((r["name"], r["abbr"], r["hex"]) for r in found)


@cache
def _stripes() -> dict[int, tuple[str, str]]:
    found = rows("fiber_colors", "stripe")
    return {r["group"]: (r["color"], r.get("except_black", "")) for r in found}


def color_sources() -> tuple[str, ...]:
    """The sources of the twelve colors' rows, each once."""
    return tuple(dict.fromkeys(r["source"] for r in rows("fiber_colors", "color")))


def color_of(position: int) -> tuple[str, str]:
    """(color, stripe) for a position in the sequence, from 1: 14 is ("Orange", "Black").

    Parameters
    ----------
    position
        The position in the sequence, from 1.

    Returns
    -------
    tuple[str, str]
        (color, stripe).
    """
    if position < 1:
        raise SpliceError("Positions count from 1.")
    names = [c[0] for c in colors()]
    base = names[(position - 1) % 12]
    group = (position - 1) // 12 + 1
    if group == 1:
        return base, ""
    if group not in _stripes():
        raise SpliceError(f"Position {position} is past the color code (48).")
    stripe, except_black = _stripes()[group]
    if base == stripe:
        stripe = except_black or stripe
    return base, stripe


def hex_of(name: str) -> str:
    """The hex color of a TIA-598 color name: ``hex_of("Blue")``.

    Parameters
    ----------
    name
        The color's name.

    Returns
    -------
    str
        The hex color.
    """
    return next(c[2] for c in colors() if c[0] == name)


@cache
def _jackets() -> dict[str, tuple[str, str]]:
    return {r["slug"]: (r["name"], r["hex"]) for r in rows("fiber_colors", "jacket")}


def jacket(cable_type: str) -> tuple[str, str] | None:
    """The premises jacket color, as (name, hex), for a NetBox fiber cable type (TIA-598):
    yellow singlemode, orange OM1 and OM2, aqua OM3 and OM4, lime green OM5. ``None`` for a
    type with no jacket color, such as copper.

    Parameters
    ----------
    cable_type
        A NetBox fiber cable type.

    Returns
    -------
    tuple[str, str] | None
        (name, hex), or None.

    Examples
    --------
    >>> jacket("smf-os2"), jacket("mmf-om5")[0], jacket("cat6a")
    (('Yellow', '#f2c500'), 'Lime green', None)
    """
    return _jackets().get(cable_type)


SpliceKind = Literal["fusion", "mechanical"]
SPLICE_KINDS: tuple[SpliceKind, ...] = get_args(SpliceKind)


@dataclass(frozen=True, slots=True)
class FiberCable:
    """A fiber cable in a splice plan: its name, fiber count and fibers per buffer tube, from
    which the tubes and the TIA-598 colors of each strand follow."""

    name: str
    fibers: int
    fibers_per_tube: int = 12

    def __post_init__(self):
        if self.fibers < 1 or self.fibers_per_tube < 1:
            raise SpliceError(f"{self.name}: a cable needs at least one fiber in a tube.")
        if self.tubes > 48 or self.fibers_per_tube > 48:
            raise SpliceError(f"{self.name}: more tubes or fibers per tube than the color code.")

    @property
    def tubes(self) -> int:
        return -(-self.fibers // self.fibers_per_tube)

    @property
    def heading(self) -> str:
        return f"{self.name} · {self.fibers}F"


@dataclass(frozen=True, slots=True)
class Splitter:
    """A passive optical splitter as equipment on a splice sheet: ``inputs`` and ``outputs``
    pigtails, numbered as ports with the inputs first (``input(k)`` and ``output(k)`` give a
    port's number for ``SplicePlan.join``). Pigtails take the color code in each group.

    An unbalanced splitter or a tap gives each output a share of the power: its ``ratios``,
    in percent, one per output (``(10, 90)`` for a 10/90 tap), which label its outputs. A 2:N
    splitter has two inputs, for a second OLT port or a protected feeder.

    >>> tap = Splitter("TAP-1", 2, ratios=(10, 90))
    >>> tap.heading, strand(tap, 2).port, round(tap.port_loss_db(1, excess_loss_db=0.5), 2)
    ('TAP-1 · 10/90 tap', 'OUT 1 · 10 %', 10.5)
    >>> Splitter("SP-2", 32, 2).heading
    'SP-2 · 2×32 splitter'
    """

    name: str
    outputs: int
    inputs: int = 1
    ratios: tuple[float, ...] = ()

    def __post_init__(self):
        if not 1 <= self.inputs <= 2 or not 2 <= self.outputs <= 64:
            raise SpliceError(f"{self.name}: a splitter has 1 or 2 inputs and 2–64 outputs.")
        if self.ratios:
            if len(self.ratios) != self.outputs:
                raise SpliceError(f"{self.name}: give one ratio per output ({self.outputs}).")
            if any(r <= 0 for r in self.ratios) or abs(sum(self.ratios) - 100) > 0.5:
                raise SpliceError(f"{self.name}: the ratios are positive and add up to 100 %.")

    @property
    def fibers(self) -> int:
        return self.inputs + self.outputs

    @property
    def unbalanced(self) -> bool:
        """It gives its outputs unequal shares (it has ``ratios``)."""
        return bool(self.ratios)

    @property
    def ratio(self) -> str:
        """``1×8`` or ``2×32``; ``10/90`` for an unbalanced splitter."""
        if self.ratios:
            return "/".join(f"{r:g}" for r in self.ratios)
        return f"{self.inputs}×{self.outputs}"

    @property
    def heading(self) -> str:
        kind = "tap" if self.ratios and self.outputs == 2 else "splitter"
        return f"{self.name} · {self.ratio} {kind}"

    @property
    def loss_db(self) -> float | None:
        """The most a PON splitter may lose per path (ITU-T G.671 clause 6.6, ``optical.budget``);
        None for a split G.671 sets no PON limits for, and for an unbalanced splitter, whose
        outputs lose what ``port_loss_db`` gives."""
        from ..optical.budget import SPLITTERS

        if self.ratios:
            return None
        return SPLITTERS.get(f"{self.inputs}x{self.outputs}")

    def port_loss_db(self, k: int, *, excess_loss_db: float = 0.0) -> float:
        """What output ``k`` loses: its ideal share, ``-10·log10(ratio)``, plus the data
        sheet's ``excess_loss_db`` (G.671 clause 6.3 leaves unbalanced losses for further
        study). A balanced splitter's outputs share equally.

        Parameters
        ----------
        k
            The output, from 1.
        excess_loss_db
            The excess loss from the data sheet.

        Returns
        -------
        float
            The output's loss, dB.
        """
        self.output(k)
        share = self.ratios[k - 1] / 100 if self.ratios else 1 / self.outputs
        return -10 * math.log10(share) + excess_loss_db

    def input(self, k: int = 1) -> int:
        if not 1 <= k <= self.inputs:
            raise SpliceError(f"{self.name} has inputs 1–{self.inputs}, not {k}.")
        return k

    def output(self, k: int) -> int:
        if not 1 <= k <= self.outputs:
            raise SpliceError(f"{self.name} has outputs 1–{self.outputs}, not {k}.")
        return self.inputs + k


@dataclass(frozen=True, slots=True)
class Strand:
    """One fiber of a cable, with its number across the cable, its tube, and the TIA-598 colors
    of the tube (and its tracer stripe) and the fiber (and stripe); ``port`` names a splitter's
    ``IN`` or ``OUT n``. Tubes past twelve repeat the twelve colors with a stripe, as fibers
    do, so tube 13 is Blue with a Black ``tube_stripe``."""

    fiber: int  # 1.. across the cable
    tube: int
    tube_color: str
    color: str
    stripe: str  # "" when plain
    port: str = ""  # a splitter's "IN" or "OUT 3"; "" on a cable
    tube_stripe: str = ""  # the tube's tracer stripe; "" when plain and for a splitter

    @property
    def tube_label(self) -> str:
        """The tube's color and stripe, as ``Blue/Black``; "" for a splitter."""
        if not self.tube_color:
            return ""
        return f"{self.tube_color}/{self.tube_stripe}" if self.tube_stripe else self.tube_color

    @property
    def label(self) -> str:
        stripe = f"/{self.stripe}" if self.stripe else ""
        return f"{self.port or self.fiber} {self.color}{stripe}"


Item = FiberCable | Splitter


def strand(cable: Item, fiber: int) -> Strand:
    """Fiber ``fiber`` of ``cable``: its tube and colors (for a splitter, its port: tube 1
    holds the inputs and tube 2 the outputs).

    Parameters
    ----------
    cable
        The cable or splitter.
    fiber
        The fiber or port, from 1.

    Returns
    -------
    Strand
        Its tube and colors.
    """
    if not 1 <= fiber <= cable.fibers:
        raise SpliceError(f"{cable.name} has fibers 1–{cable.fibers}, not {fiber}.")
    if isinstance(cable, Splitter):
        if fiber <= cable.inputs:
            port = "IN" if cable.inputs == 1 else f"IN {fiber}"
            color, stripe = color_of(fiber)
            return Strand(fiber, 1, "", color, stripe, port)
        k = fiber - cable.inputs
        color, stripe = color_of(k)
        port = f"OUT {k} · {cable.ratios[k - 1]:g} %" if cable.ratios else f"OUT {k}"
        return Strand(fiber, 2, "", color, stripe, port)
    tube = (fiber - 1) // cable.fibers_per_tube + 1
    color, stripe = color_of((fiber - 1) % cable.fibers_per_tube + 1)
    tube_color, tube_stripe = color_of(tube)
    return Strand(fiber, tube, tube_color, color, stripe, tube_stripe=tube_stripe)


@dataclass(frozen=True, slots=True)
class Splice:
    """One splice: fiber ``a_fiber`` of cable ``a_cable`` to fiber ``b_fiber`` of ``b_cable``,
    in a tray and slot, fusion or mechanical."""

    a_cable: str
    a_fiber: int
    b_cable: str
    b_fiber: int
    tray: int
    slot: int
    kind: SpliceKind = "fusion"


@dataclass
class SplicePlan:
    """Cables and equipment (splitters) in a closure or panel on the A and B sides, and the
    splices between them. Every splice joins an A-side fiber to a B-side fiber, so a splitter
    goes on the side opposite both its feeder and the cables its outputs serve."""

    a: list[Item]
    b: list[Item]
    splices: list[Splice] = field(default_factory=list)
    tray_capacity: int = 12
    name: str = ""

    def cable(self, name: str) -> Item:
        for c in (*self.a, *self.b):
            if c.name == name:
                return c
        raise SpliceError(f"No cable “{name}” in the plan.")

    def _next_slot(self, tray: int | None) -> tuple[int, int]:
        used: dict[int, int] = {}
        for s in self.splices:
            used[s.tray] = max(used.get(s.tray, 0), s.slot)
        if tray is None:
            tray = max(used, default=1)
            if used.get(tray, 0) >= self.tray_capacity:
                tray += 1
        return tray, used.get(tray, 0) + 1

    def join(self, a: Item | str, a_fiber: int, b: Item | str, b_fiber: int, *, count: int = 1,
             tray: int | None = None, kind: SpliceKind = "fusion") -> None:  # fmt: skip
        """Splice ``count`` fibers in order, from ``a_fiber`` of ``a`` to ``b_fiber`` of ``b``,
        into the next free slots (filling each tray before the next unless ``tray`` is given)."""
        a_name = a if isinstance(a, str) else a.name
        b_name = b if isinstance(b, str) else b.name
        for k in range(count):
            t, slot = self._next_slot(tray)
            self.splices.append(Splice(a_name, a_fiber + k, b_name, b_fiber + k, t, slot, kind))

    def to_dict(self) -> dict:
        """The splice plan as plain data for JSON, under a ``format`` and ``schema``
        header (``ictdesign.serialize``)."""
        return _to_dict(self)

    @classmethod
    def from_dict(cls, data: dict) -> SplicePlan:
        """The splice plan from ``to_dict`` data. Raises ``SerializationError``, a
        ``ValueError`` naming the field that is missing, unknown or wrong."""
        return _from_dict(data, cls)


def check(plan: SplicePlan) -> list[Problem]:
    """Problems with a plan: unknown cables, fibers out of range or used twice, trays and
    slots over capacity or used twice.

    Parameters
    ----------
    plan
        The splice plan.

    Returns
    -------
    list[Problem]
        The problems, each an ``ictdesign.problems.Problem`` with ``source="splices"``. Its
        ``kind`` is ``"side"`` (a cable spliced from the wrong side), ``"cable"`` (unknown),
        ``"fiber"`` (a fiber the cable doesn't have), ``"twice"`` (a fiber spliced twice),
        ``"capacity"`` (a slot past the tray's) or ``"slot"`` (two splices in one slot); its
        ``refs`` are the cable and fiber, or the tray and slot.
    """
    problems = []

    def bad(kind: str, message: str, *refs) -> None:
        problems.append(Problem(kind, message, refs, source="splices"))

    seen: dict[tuple[str, int], Splice] = {}
    slots: dict[tuple[int, int], Splice] = {}
    a_side, b_side = {c.name for c in plan.a}, {c.name for c in plan.b}
    for s in plan.splices:
        if s.a_cable in b_side and s.a_cable not in a_side:
            bad("side", f"{s.a_cable} is on the B side but spliced as an A-side fiber.", s.a_cable)
        if s.b_cable in a_side and s.b_cable not in b_side:
            bad("side", f"{s.b_cable} is on the A side but spliced as a B-side fiber.", s.b_cable)
        for name, fiber in ((s.a_cable, s.a_fiber), (s.b_cable, s.b_fiber)):
            try:
                cable = plan.cable(name)
            except ValueError as exc:
                bad("cable", str(exc), name)
                continue
            if not 1 <= fiber <= cable.fibers:
                bad("fiber", f"{name} has no fiber {fiber}.", name, fiber)
            elif (name, fiber) in seen:
                trays = f"trays {seen[name, fiber].tray} and {s.tray}"
                bad("twice", f"{name} fiber {fiber} is spliced twice ({trays}).", name, fiber)
            seen[name, fiber] = s
        if s.slot > plan.tray_capacity:
            past = f"Tray {s.tray} slot {s.slot} is past its {plan.tray_capacity} slots."
            bad("capacity", past, s.tray, s.slot)
        if (s.tray, s.slot) in slots:
            bad("slot", f"Tray {s.tray} slot {s.slot} holds two splices.", s.tray, s.slot)
        slots[s.tray, s.slot] = s
    return list(dict.fromkeys(problems))


SCHEDULE_HEADER = ("Tray", "Slot", "A cable", "A tube", "A fiber", "A color",
                   "B cable", "B tube", "B fiber", "B color", "Type")  # fmt: skip


def schedule(plan: SplicePlan) -> list[tuple]:
    """One row per splice, by tray and slot (see ``SCHEDULE_HEADER``).

    Parameters
    ----------
    plan
        The splice plan.

    Returns
    -------
    list[tuple]
        The rows.
    """
    out = []
    for s in sorted(plan.splices, key=lambda s: (s.tray, s.slot)):
        a = strand(plan.cable(s.a_cable), s.a_fiber)
        b = strand(plan.cable(s.b_cable), s.b_fiber)
        out.append((s.tray, s.slot, s.a_cable, _tube(a), a.port or a.fiber, _color(a),
                    s.b_cable, _tube(b), b.port or b.fiber, _color(b), s.kind))  # fmt: skip
    return out


def _tube(s: Strand) -> str:
    return f"{s.tube} {s.tube_label}" if not s.port else ""


def _color(s: Strand) -> str:
    return f"{s.color}/{s.stripe}" if s.stripe else s.color


def splice_id(splice: Splice) -> str:
    """A splice's id, by its tray and slot: the same in the schedule's CSV as on the diagram.

    Parameters
    ----------
    splice
        The splice.

    Returns
    -------
    str
        The id.

    Examples
    --------
    >>> splice_id(Splice("F1", 1, "F2", 1, tray=2, slot=5))
    'splice-2-5'
    """
    return f"splice-{splice.tray}-{splice.slot}"


def schedule_csv(plan: SplicePlan) -> str:
    """A splice plan's schedule as CSV text: a header row, then a row for each splice
    (``schedule``).

    Parameters
    ----------
    plan
        The splice plan.

    Returns
    -------
    str
        CSV text, one line a row.
    """
    order = sorted(plan.splices, key=lambda s: (s.tray, s.slot))
    ids = [splice_id(s) for s in order]
    return csv_text(SCHEDULE_HEADER, schedule(plan), ids)


# --- diagram -----------------------------------------------------------------------------------
#
# Drawn to the Splice.me proposal for a splice diagram standard ("TIA-599", splice.me/blog):
# a centered title block on top (4.1); cable faces upright in two columns, A on the left and B
# on the right (4.2, 4.3); nothing but splices between the columns (4.4), so trays and slots are
# written on the A face instead of drawn in the middle; each splice leaves and meets a face
# level and bends at most twice (4.5); one pitch for the title block, the fibers and the gaps
# between cables (4.6); and color names in black and white, with splices colored by where
# they go, never by the fiber color code (4.7).

PITCH = 4.0  # mm: title block, header, fiber rows and the gaps between cables, all the same
_TUBE_W, _FIBER_W, _TRAY_COL_W = 16.0, 25.0, 12.0
_LEAD = 6.0  # level run where a splice leaves or meets a face
SPAN = 80.0  # room between the columns
# Cable faces hold their data in black and white (4.7): neutral grays only, no tints.
_FACE_INK, _FACE_GRAY, _FACE_FILL = "#000000", "#555555", "#ebebeb"
SPLICE_COLORS = ("#1f4e79", "#9c2f2f", "#2f6b3a", "#6b3f8f", "#8a5a00", "#2f6f73", "#5a5a5a")


def _group_text(item: Item, tube: int) -> str:
    """The tube column: a cable's tube and its color, or a splitter's inputs and outputs."""
    if isinstance(item, Splitter):
        return "IN" if tube == 1 else f"{item.ratio} OUT"
    color, stripe = color_of(tube)
    return f"T{tube} {color}{'/' + stripe if stripe else ''}"


def _face(cables: list[Item], used: set[tuple[str, int]], all_fibers: bool, top: float):
    """Rows of one column: (cable, strand, y) for each fiber shown, each cable's header y, and
    the y below the column."""
    y = top
    rows_, heads = [], []
    for cable in cables:
        heads.append((cable, y))
        y += PITCH
        for f in range(1, cable.fibers + 1):
            if all_fibers or (cable.name, f) in used:
                rows_.append((cable, strand(cable, f), y))
                y += PITCH
        y += PITCH  # the gap between cables, one pitch like everything else
    return rows_, heads, y - PITCH


def splice_diagram(plan: SplicePlan, all_fibers: bool = False, *, id_prefix: str = "") -> Drawing:
    """The plan as a splice diagram sheet, in mm. Only spliced fibers are listed unless
    ``all_fibers``; spare fibers are then listed on their face with no splice. Splitters are
    drawn in their column like cables (rule 4.4), their inputs and outputs in place of tubes.
    ``id_prefix`` goes before each splice's ``Meta`` id, to keep ids apart on a bedsheet.

    Parameters
    ----------
    plan
        The splice plan.
    all_fibers
        Whether to list spare fibers too.
    id_prefix
        A prefix for each splice's ``Meta`` id.

    Returns
    -------
    Drawing
        The splice diagram.
    """
    used_a = {(s.a_cable, s.a_fiber) for s in plan.splices}
    used_b = {(s.b_cable, s.b_fiber) for s in plan.splices}
    both = {c.name for c in plan.a} & {c.name for c in plan.b}
    used = used_a | used_b
    top = PITCH * 2  # under the title block and one gap
    # an item on both faces (a splitter fed from one side and feeding the other) lists on each
    # face only what is spliced from it
    a_used = {u for u in used if u[0] not in both} | used_a
    b_used = {u for u in used if u[0] not in both} | used_b
    a_rows, a_heads, a_end = _face(plan.a, a_used, all_fibers, top)
    b_rows, b_heads, b_end = _face(plan.b, b_used, all_fibers, top)
    a_y = {(c.name, st.fiber): y for c, st, y in a_rows}
    b_y = {(c.name, st.fiber): y for c, st, y in b_rows}

    face_a = _TUBE_W + _FIBER_W + _TRAY_COL_W
    face_b = _TUBE_W + _FIBER_W
    xa = face_a  # inner edge of the A column
    xb = xa + SPAN  # inner edge of the B column
    width = xb + face_b
    height = max(a_end, b_end)
    trays = sorted({s.tray for s in plan.splices})
    styles = {
        "title": Style(layer="frame", color=_FACE_INK),
        "face": Style(layer="cabling", fill="#ffffff", stroke=_FACE_INK, width=0.3),
        "header": Style(layer="cabling", fill=_FACE_FILL, stroke=_FACE_INK, width=0.3),
        "label": Style(layer="cabling/labels", color=_FACE_INK),
        "spare": Style(layer="cabling/labels", color=_FACE_GRAY),
        "tube": Style(layer="cabling", fill="#ffffff", stroke=_FACE_INK, width=0.3),
    }
    # Color by where a splice goes: one color for each pair of cables or equipment joined.
    targets = list(dict.fromkeys((s.a_cable, s.b_cable) for s in sorted(plan.splices, key=_order)))
    for i in range(len(targets)):
        styles[f"splice-{i}"] = Style(stroke=SPLICE_COLORS[i % len(SPLICE_COLORS)], width=0.45,
                                      layer="cabling/splices")  # fmt: skip
    title = plan.name or "Splice diagram"
    count = f"{len(plan.splices)} splices in {len(trays)} tray{'' if len(trays) == 1 else 's'}"
    d = Drawing(view=(-4, -4, width + 8, height + 8), units="mm", stroke=0.3, font=2.4,
                title=title, desc=f"{count}.", styles=styles,
                layers=standard_layers())  # fmt: skip

    # 4.1: the title block, centered on top, one pitch high.
    d.add(Rect(0, 0, width, PITCH, style="header", layer="frame"))
    d.add(Text(width / 2, PITCH / 2, truncate(f"{title} · {count}", 2.6, width - 4), 2.6,
               style="title"))  # fmt: skip

    tray_of = {(s.a_cable, s.a_fiber): s for s in plan.splices}

    def face(rows_, heads, x0, w, mirror):
        """One column: a header per cable, then a row per fiber with its tube and color in
        black and white (4.7)."""
        for cable, hy in heads:
            d.add(Rect(x0, hy, w, PITCH, style="header"))
            d.add(Text(x0 + (w - 1.5 if mirror else 1.5), hy + PITCH / 2,
                       truncate(cable.heading, 2.6, w - 3), 2.6,
                       anchor="end" if mirror else "start", style="label"))  # fmt: skip
            if not mirror:
                d.add(Text(x0 + w - 1.5, hy + PITCH / 2, "tray·slot", 2.0, anchor="end",
                           style="spare"))  # fmt: skip
        tubes: dict[tuple[str, int], list[float]] = {}
        items = {}
        for cable, st, y in rows_:
            tubes.setdefault((cable.name, st.tube), []).append(y)
            items[cable.name] = cable
        tube_x = x0 + w - _TUBE_W if mirror else x0
        for (name, tube), ys in tubes.items():
            text = _group_text(items[name], tube)
            d.add(Rect(tube_x, ys[0], _TUBE_W, ys[-1] + PITCH - ys[0], style="tube",
                       title=f"{name} {text}"))  # fmt: skip
            d.add(Text(tube_x + _TUBE_W / 2, (ys[0] + ys[-1] + PITCH) / 2,
                       truncate(text, 2.2, _TUBE_W - 2), 2.2, style="label"))  # fmt: skip
        fiber_x = x0 + _TUBE_W if not mirror else x0
        for cable, st, y in rows_:
            spliced = (cable.name, st.fiber) in used
            d.add(Rect(fiber_x, y, _FIBER_W + (0 if mirror else _TRAY_COL_W), PITCH, style="face"))
            label = st.label if spliced else f"{st.label} · spare"
            d.add(Text(fiber_x + (_FIBER_W - 1.5 if mirror else 1.5), y + PITCH / 2,
                       truncate(label, 2.2, _FIBER_W - 3), 2.2,
                       anchor="end" if mirror else "start",
                       style="label" if spliced else "spare"))  # fmt: skip
            s = tray_of.get((cable.name, st.fiber)) if not mirror else None
            if s is not None:
                d.add(Text(x0 + face_a - 1.5, y + PITCH / 2, f"{s.tray}·{s.slot:02d}", 2.2,
                           anchor="end", style="label"))  # fmt: skip

    face(a_rows, a_heads, 0.0, face_a, False)
    face(b_rows, b_heads, xb, face_b, True)

    # 4.4 and 4.5: only splices between the columns, level at both faces, two bends at most.
    for s in sorted(plan.splices, key=_order):
        a = strand(plan.cable(s.a_cable), s.a_fiber)
        b = strand(plan.cable(s.b_cable), s.b_fiber)
        ya = a_y[s.a_cable, s.a_fiber] + PITCH / 2
        yb = b_y[s.b_cable, s.b_fiber] + PITCH / 2
        bend = () if ya == yb else ((xa + _LEAD, ya), (xb - _LEAD, yb))
        pts = ((xa, ya), *bend, (xb, yb))
        tip = f"Tray {s.tray} slot {s.slot}: {s.a_cable} {a.label} ↔ {s.b_cable} {b.label}"
        ends = {"a": f"{s.a_cable}:{s.a_fiber}", "b": f"{s.b_cable}:{s.b_fiber}"}
        meta = Meta.of(id=f"{id_prefix}{splice_id(s)}", kind="splice", tray=s.tray,
                       slot=s.slot, **ends)  # fmt: skip
        line = Polyline(pts, style=f"splice-{targets.index((s.a_cable, s.b_cable))}")
        d.add(Group((line,), title=tip, meta=meta))
    return d


# Portrait page sizes, mm (rule 5.1).
PAGES = {"A4": (210.0, 297.0), "Letter": (215.9, 279.4)}


def bedsheet(sheets: list[SplicePlan | Drawing], columns: int | None = None, *, page: str = "A4",
             margin: float = 10.0, gap: float = 10.0, title: str = "") -> Drawing:  # fmt: skip
    """Every sheet of a network on one drawing (rules 5.1 to 5.4): each sheet on a portrait
    page (``A4`` or ``Letter``, or larger where a sheet doesn't fit, the same for every cell),
    pages on a grid read left to right and top to bottom from the top-left, so the network's
    central unit goes first, with ``gap`` between pages for room to breathe. Plans are drawn
    with ``splice_diagram`` and their splice ids prefixed with the sheet number.

    Parameters
    ----------
    sheets
        The plans or drawings, in order.
    columns
        The pages in each row; None for a square-ish grid.
    page
        The page size, ``A4`` or ``Letter``.
    margin
        The margin around each page, in mm.
    gap
        The space between pages, in mm.
    title
        The title.

    Returns
    -------
    Drawing
        The bedsheet.
    """
    if not sheets:
        raise SpliceError("A bedsheet needs at least one sheet.")
    drawings = [splice_diagram(x, id_prefix=f"{i}-") if isinstance(x, SplicePlan) else x
                for i, x in enumerate(sheets, 1)]  # fmt: skip
    pw, ph = PAGES[page]
    cw = max(pw, *(d.view[2] + 2 * margin for d in drawings))
    ch = max(ph, *(d.view[3] + 2 * margin for d in drawings))
    cols = columns or math.ceil(math.sqrt(len(drawings)))
    rows_ = math.ceil(len(drawings) / cols)
    top = PITCH * 3 if title else 0.0
    width, height = cols * cw + (cols - 1) * gap, top + rows_ * ch + (rows_ - 1) * gap
    styles: dict[str, Style] = {
        "page": Style(layer="frame", fill="#ffffff", stroke=_FACE_GRAY, width=0.35),
        "header": Style(layer="frame", fill=_FACE_FILL, stroke=_FACE_INK, width=0.3),
        "title": Style(layer="frame", color=_FACE_INK),
    }
    for d in drawings:
        styles.update(d.styles)
    out = Drawing(view=(-margin, -margin, width + 2 * margin, height + 2 * margin), units="mm",
                  stroke=0.3, font=2.4, title=title or "Bedsheet",
                  desc=f"{len(drawings)} sheets.", styles=styles,
                  layers=standard_layers())  # fmt: skip
    if title:
        out.add(Rect(0, 0, width, PITCH * 2, style="header"))
        out.add(Text(width / 2, PITCH, truncate(title, 4.0, width - 4), 4.0, style="title"))
    for i, d in enumerate(drawings):
        x = (i % cols) * (cw + gap)
        y = top + (i // cols) * (ch + gap)
        vx, vy, vw, _vh = d.view
        out.add(Rect(x, y, cw, ch, style="page", title=d.title))
        # Center the sheet across its page and keep it at the top.
        dx, dy = x + (cw - vw) / 2 - vx, y + margin - vy
        out.add(Group(tuple(d.items), transform=Transform.translate(dx, dy), title=d.title,
                      meta=Meta.of(id=f"sheet-{i + 1}", kind="sheet")))  # fmt: skip
    return out


def _order(s: Splice) -> tuple[int, int]:
    return s.tray, s.slot


__all__ = ["SpliceError",
    "PAGES", "SCHEDULE_HEADER", "SPLICE_KINDS", "FiberCable", "Splice", "SpliceKind", "SplicePlan",
    "Splitter", "Strand",
    "bedsheet", "check", "color_of", "color_sources", "colors", "jacket", "schedule",
    "schedule_csv", "splice_diagram", "strand",
]  # fmt: skip
