"""What a layout's pathways are made of: every straight section, fitting, support, J-hook and
waterfall of ``pathways.components`` as an assembly of its parts, for one bill of materials.

``occurrences(layout)`` gives one ``parts.assembly.Occurrence`` for each component, under the
component's own key, placed at its first point and turned along its first arm. Its type is an
``AssemblyType`` made of:

* the piece itself, sized by the pathway's product: a straight section
  (``generic:ladder-12x4-straight``), a fitting by kind and angle
  (``generic:ladder-12x4-bend-90``, ``generic:basket-12x4-vertical-inside-bend-90``), a riser
  (a straight section stood upright), a J-hook or a waterfall;
* the accessories and hardware ``data/tray_assemblies.toml`` puts on it: splice kits where the
  second and later sections of a run meet the one before, and on each arm of a fitting; a
  trapeze's strut, hanger rods (by the length of the drop), anchors, nuts and hold-down clips;
  a stand's post and slab anchors; a J-hook's fastener and a waterfall's bolts.

A wire basket turns in the field: a bend, tee or cross is cut from a straight section and closed
with bolted clamps, more of them the wider the tray. ``field_turns`` lists the carriers made
that way (basket by default); for any other, a turn is a prefabricated fitting, and basket's is
its radius kit. Every count is a typical value and needs validation.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
>>> lay.pathways.append(Pathway("Ladder", ((500, 500), (5500, 500), (5500, 3500)),
...                             product="generic:ladder-12x4", elevation_mm=2400))
>>> for row in bom(lay):
...     print(row)
(3, 'each', 'generic:ladder-12x4-straight', 'Straight section, generic:ladder-12x4', 'element')
(1, 'each', 'generic:ladder-12x4-bend-90', 'Horizontal bend 90°, generic:ladder-12x4', 'element')
(3, 'each', 'generic:splice-plate-kit', 'Splice plate kit (two plates)', 'accessory')
(5, 'each', 'generic:strut-41', 'Strut channel, 41 mm (1 5/8 in), trapeze bar', 'accessory')
(6, 'm', 'generic:threaded-rod-m10', 'Threaded rod, M10 (3/8 in)', 'accessory')
(10, 'each', 'generic:hold-down-clip', 'Hold-down clip (tray to support)', 'accessory')
(24, 'each', 'generic:splice-bolt', 'Splice bolt, nut and washer', 'hardware')
(10, 'each', 'generic:beam-clamp', 'Beam clamp or ceiling anchor for a hanger rod', 'hardware')
(20, 'each', 'generic:rod-nut-washer', 'Hex nut and washer for a hanger rod', 'hardware')

``assembly_type(component)`` gives one piece's type, and ``parts.assembly.explode`` its parts,
each keyed under the piece (``fitting:Ladder:v1/splice-kit:1``):

>>> from ictdesign.parts.assembly import explode
>>> bend = next(o for o in occurrences(lay) if o.key == "fitting:Ladder:v1")
>>> [o.key for o in explode(bend)]  # doctest: +NORMALIZE_WHITESPACE
['fitting:Ladder:v1', 'fitting:Ladder:v1/bend:1', 'fitting:Ladder:v1/splice-kit:1',
 'fitting:Ladder:v1/splice-kit:2', 'fitting:Ladder:v1/bolt:1']

Conduit comes in phase 4 of #519: its pieces are listed with their sized part only.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..parts.assembly import AssemblyType, Line, Occurrence, PartType, Placement
from ..parts.assembly import bom as _bom
from ..precision import EPS
from ..units import in_to_mm
from .components import Component, components, fitting_kinds

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing
    from ..draw.sheets import Table
    from ..spaces.floor import Layout

__all__ = ["FIELD_TURNS", "TURNS", "part_types", "assembly_lines", "assembly_type",
           "occurrences", "bom", "bom_table", "bom_drawing"]  # fmt: skip

FIELD_TURNS = ("basket",)  # carriers whose turns are cut and bent in the field by default
TURNS = ("bend", "tee", "cross")  # the fittings a field-made turn replaces
USUAL_WIDTH_MM = in_to_mm(12.0)  # the tray width assembly_lines counts for when not given
_SECTION = re.compile(r":s(\d+)$")


@cache
def part_types() -> dict[str, PartType]:
    """The unsized parts of ``data/tray_assemblies.toml`` (splice kits, rods, clips, anchors),
    by slug (``generic:splice-plate-kit``)."""
    return {f"generic:{r['slug']}": PartType(f"generic:{r['slug']}", r["name"], r["kind"],
                                            r["level"], r["unit"], source=r["source"])
            for r in data.rows("tray_assemblies", "part")}  # fmt: skip


@cache
def _carriers() -> dict[str, tuple[str, ...]]:
    return {f"generic:{r['slug']}": tuple(r["carriers"])
            for r in data.rows("tray_assemblies", "part")}  # fmt: skip


def assembly_lines(on: str, carrier: str, width_mm: float = USUAL_WIDTH_MM,
                   turn: str = "bend") -> list[tuple[PartType, float]]:  # fmt: skip
    """The (part, quantity) lines ``data/tray_assemblies.toml`` puts on each piece of one sort
    (``section-joint``, ``fitting-arm``, ``trapeze``…) for a carrier, in file order. Some counts
    grow with the tray's width, or differ between a bend, a tee and a cross.

    >>> [(p.slug, n) for p, n in assembly_lines("section-joint", "basket")]
    [('generic:basket-splice-kit', 4)]
    >>> [n for _, n in assembly_lines("section-joint", "basket", width_mm=152.4)]
    [3]
    >>> [n for _, n in assembly_lines("field-turn", "basket", turn="cross")]
    [8]

    Parameters
    ----------
    on
        The sort of piece, as the data file lists them.
    carrier
        The tray's carrier.
    width_mm
        The tray's width; 12 in when not given.
    turn
        For a turn, its fitting kind: ``bend``, ``tee`` or ``cross``.

    Returns
    -------
    list[tuple[PartType, float]]
        Each part and how many of it one piece takes.
    """
    out = []
    for r in data.rows("tray_assemblies", "line"):
        slug = f"generic:{r['part']}"
        if r["on"] != on or carrier not in _carriers()[slug] or turn not in r.get("turns", TURNS):
            continue
        out.append((part_types()[slug], _quantity(r, width_mm)))
    return out


def _quantity(row: dict, width_mm: float) -> float:
    """A line's count for a tray of ``width_mm``: its ``quantity``, or the one of ``quantities``
    for the first of ``widths_in`` at least as wide (the last, for a wider tray)."""
    if "quantities" not in row:
        return row["quantity"]
    for w, n in zip(row["widths_in"], row["quantities"], strict=True):
        if width_mm <= in_to_mm(w) + EPS:
            return n
    return row["quantities"][-1]


def _lines(on: str, c: Component, times: float = 1) -> list[Line]:
    turn = c.kind if c.kind in TURNS else "bend"
    return [Line(p, _q(n * times)) for p, n in assembly_lines(on, c.carrier, c.width_mm, turn)]


def _q(v: float) -> float:
    r = round(v, 3)
    return int(r) if r == int(r) else r


def _sized(c: Component, what: str, label: str, level: str = "element") -> PartType:
    prod = c.product
    return PartType(f"{prod.catalog}:{prod.slug}-{what}" if what else prod.name,
                    f"{label}, {prod.name}", _kind(what or c.kind), level,  # type: ignore[arg-type]
                    source=prod.source)  # fmt: skip


def _kind(what: str) -> str:
    return re.sub(r"-\d+$", "", what) or "part"


def _angle(c: Component) -> int:
    if c.angle_deg is not None:
        return round(c.angle_deg)
    return 90


def _piece(c: Component) -> PartType:
    """The piece itself, sized by its product."""
    if c.kind in ("segment", "riser"):
        return _sized(c, "straight", "Straight section")
    if c.kind in ("jhook", "waterfall"):
        label = fitting_kinds().get(c.kind, {}).get("label", "J-hook")
        return _sized(c, "" if c.kind == "jhook" else "waterfall", label)
    label = fitting_kinds().get(c.kind, {}).get("label", c.kind.replace("-", " ").capitalize())
    if c.kind in ("bend", *VERTICAL_BENDS):
        a = _angle(c)
        return _sized(c, f"{c.kind}-{a}", f"{label} {a}°")
    return _sized(c, c.kind, label)


VERTICAL_BENDS = ("vertical-outside-bend", "vertical-inside-bend")


def _arms(c: Component) -> int:
    return len(c.arms) or fitting_kinds().get(c.kind, {}).get("arms", 2)


def assembly_type(c: Component, field_turns: Sequence[str] = FIELD_TURNS) -> AssemblyType:
    """One component as an assembly type: the piece and what ``data/tray_assemblies.toml``
    puts on it. A turn (bend, tee or cross) on a carrier in ``field_turns`` is a straight
    section cut and bent in the field; on basket otherwise, a radius kit."""
    carrier = c.carrier
    lines: list[Line] = []
    kind = c.kind
    if kind == "segment":
        lines.append(Line(_piece(c)))
        m = _SECTION.search(c.key)
        if m and int(m.group(1)) > 1:
            lines += _lines("section-joint", c)
        joint = len(lines) > 1
        slug = f"{_piece(c).slug}-assembly{'-joint' if joint else ''}"
        name = f"Straight section{' and joint' if joint else ''}"
        return AssemblyType(slug, name, "segment", tuple(lines),
                            ifc_class="IfcCableCarrierSegment")  # fmt: skip
    if kind == "support":
        on = "stand" if c.mount == "stand" else "trapeze"
        drop_m = abs(c.points[0][2] - c.points[1][2]) / 1000 if len(c.points) > 1 else 0.0
        for p, n in assembly_lines(on, carrier):
            q = n * drop_m if p.unit == "m" else n
            if q > 0:
                lines.append(Line(p, _q(q)))
        name = "Floor stand" if on == "stand" else "Trapeze support"
        return AssemblyType(f"generic:{on}-{carrier}-{_q(drop_m * 1000)}mm", name, "support",
                            tuple(lines) or (Line(_piece(c)),), ifc_class="IfcElementAssembly",
                            ifc_predefined="SUPPORTINGASSEMBLY")  # fmt: skip
    if kind in ("jhook", "waterfall"):
        lines = [Line(_piece(c))]
        lines += _lines(kind, c)
        return AssemblyType(f"{_piece(c).slug}-assembly", _piece(c).name, kind, tuple(lines))
    if kind == "connector":
        lines = _lines("connector", c)
        if not lines:
            lines = [Line(_piece(c))]
        return AssemblyType(f"generic:connector-{carrier}", "Splice connector", "connector",
                            tuple(lines), ifc_class="IfcCableCarrierFitting",
                            ifc_predefined="CONNECTOR")  # fmt: skip
    arms = _arms(c)
    method = ""
    if kind in TURNS and carrier in field_turns:
        method = "field"
        straight = _sized(c, "straight", "Straight section")
        lines = [Line(straight, role=kind)] + _lines("field-turn", c)
    elif kind in TURNS and assembly_lines("prefab-turn", carrier):
        method = "prefab"
        lines = _lines("prefab-turn", c)
    else:
        lines = [Line(_piece(c))]
    if kind != "riser":
        lines += _lines("fitting-arm", c, arms)
    piece = _piece(c)
    slug = f"{piece.slug}-{method}" if method else f"{piece.slug}-assembly"
    name = f"{piece.name}{', made in the field' if method == 'field' else ''}"
    ifc = "IfcCableCarrierSegment" if kind == "riser" else "IfcCableCarrierFitting"
    return AssemblyType(slug, name, _kind(piece.kind), tuple(lines), ifc_class=ifc)


def _placement(c: Component) -> Placement:
    x, y, z = c.points[0]
    if c.kind in ("segment", "riser") and len(c.points) > 1:
        (x1, y1, _) = c.points[1]
        dx, dy = x1 - x, y1 - y
    elif c.arms:
        dx, dy = c.arms[0]
    else:
        dx, dy = 1.0, 0.0
    if math.hypot(dx, dy) == 0:  # a riser goes straight up: keep east
        dx, dy = 1.0, 0.0
    turn = math.degrees(math.atan2(-dy, dx)) % 360  # plan y runs south
    return Placement(_q(x), _q(y), _q(z), _q(turn) % 360)


def occurrences(layout: Layout, parts: Sequence[Component] | None = None, *,
                field_turns: Sequence[str] = FIELD_TURNS) -> list[Occurrence]:  # fmt: skip
    """One occurrence for each component of the layout (or of ``parts``), in their order,
    keyed by the component's key."""
    parts = components(layout) if parts is None else parts
    return [Occurrence(c.key, assembly_type(c, field_turns), _placement(c)) for c in parts]


def bom(layout: Layout, parts: Sequence[Component] | None = None, *,
        field_turns: Sequence[str] = FIELD_TURNS,
        levels: Iterable[str] = ("element", "accessory", "hardware")) -> list[tuple]:  # fmt: skip
    """The layout's pathway bill of materials, as ``parts.assembly.bom`` gives it: (quantity,
    unit, part, name, level) lines, elements first."""
    return _bom(occurrences(layout, parts, field_turns=field_turns), tuple(levels))


_LEVEL_HEADINGS = {"element": "Pathway pieces", "accessory": "Accessories",
                   "hardware": "Hardware"}  # fmt: skip


def bom_table(layout: Layout, parts: Sequence[Component] | None = None, *,
              field_turns: Sequence[str] = FIELD_TURNS, title: str = "Pathway bill of materials",
              size: float = 2.0) -> Table:  # fmt: skip
    """The bill of materials as a schedule (``draw.sheets.Table``) for a sheet: the pieces,
    then the accessories, then the hardware, each under a heading, with a note that the counts
    are typical and need validation. ``Table.csv`` writes it for a spreadsheet.

    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
    >>> lay.pathways.append(Pathway("Basket", ((500, 500), (5500, 500), (5500, 3500)),
    ...                             product="generic:basket-12x4", elevation_mm=2400))
    >>> print(bom_table(lay).csv().splitlines()[1])
    Pathway pieces,4,each,generic:basket-12x4-straight,"Straight section, generic:basket-12x4"
    """
    from ..draw.sheets import Column, Heading, Table

    rows: list = []
    level = ""
    for q, unit, slug, name, lv in bom(layout, parts, field_turns=field_turns):
        if lv != level:
            level = lv
            rows.append(Heading(_LEVEL_HEADINGS[lv]))
        rows.append((f"{q:g}", unit, slug, name))
    cols = [Column("Qty", 14, "end"), Column("Unit", 12), Column("Part", 62), Column("Name", 82)]
    notes = ["Counts are typical of makers' catalogs and installation guides "
             "(data/tray_assemblies.toml): confirm them against the product bought "
             "(needs validation, pending)."]  # fmt: skip
    return Table(title, cols, rows, size, notes)


def bom_drawing(layout: Layout, parts: Sequence[Component] | None = None, *,
                field_turns: Sequence[str] = FIELD_TURNS,
                title: str = "Pathway bill of materials") -> Drawing:  # fmt: skip
    """``bom_table`` drawn on its own, to place on a sheet or show in a page."""
    from ..draw import Drawing

    t = bom_table(layout, parts, field_turns=field_turns, title=title)
    return Drawing(view=(0, 0, t.width, t.height()), units="mm", stroke=0.25, font=2.0,
                   title=title).add(*t.draw(0, 0))  # fmt: skip
