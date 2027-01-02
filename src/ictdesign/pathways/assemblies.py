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
  support's hold-down clips;
  a stand's post and slab anchors; a J-hook's fastener and a waterfall's bolts;
* for a trapeze, its strut and hanger rods by cut length, anchors, nuts and washers, from its
  frame (``pathways.trapezes``). ``share=True`` hangs pathways that line up from one trapeze, and
  ``hung=`` takes trapezes already chosen, such as those ``trapezes.fit_trapezes`` puts on the
  lightest rods and clamps that hold the load. The usual parts are on 3/8 in rods, unchecked.

A wire basket turns in the field: a bend, tee or cross is cut from a straight section and closed
with bolted clamps, more of them the wider the tray. ``field_turns`` lists the carriers made
that way (basket by default); for any other, a turn is a prefabricated fitting, and basket's is
its radius kit. Every count is a typical value and needs validation.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
>>> lay.pathways.append(Pathway("Ladder", ((500, 500), (5500, 500), (5500, 3500)),
...                             product="generic:ladder-12x4", elevation_mm=2400))
>>> for qty, unit, slug, _, level in bom(lay):
...     print(qty, unit, slug, level)
3 each generic:ladder-12x4-straight element
1 each generic:ladder-12x4-bend-90 element
3 each generic:splice-plate-kit accessory
2.794 m generic:strut-41x41-12ga-slotted accessory
6.913 m generic:rod-3-8 accessory
10 each generic:hold-down-clip accessory
24 each generic:splice-bolt hardware
10 each generic:beam-clamp-3-8 hardware
20 each generic:hex-nut-3-8 hardware
20 each generic:square-washer-3-8 hardware

``assembly_type(component)`` gives one piece's type, and ``parts.assembly.explode`` its parts,
each keyed under the piece (``fitting:Ladder:v1/splice-kit:1``):

>>> from ictdesign.parts.assembly import explode
>>> bend = next(o for o in occurrences(lay) if o.key == "fitting:Ladder:v1")
>>> [o.key for o in explode(bend)]  # doctest: +NORMALIZE_WHITESPACE
['fitting:Ladder:v1', 'fitting:Ladder:v1/bend:1', 'fitting:Ladder:v1/splice-kit:1',
 'fitting:Ladder:v1/splice-kit:2', 'fitting:Ladder:v1/bolt:1']

A conduit is made of 10 ft lengths, elbows by radius and the parts ``pathways.conduit_parts``
puts on them: couplings, a strap at each support, and at each end a box connector (or locknuts
or a terminal adapter) and a bushing. Its two ends and its pull boxes (``pathways.drops``) are
occurrences of their own, ``conduit-end:<pathway>:start`` and ``pull-box:<tag>``:

>>> from ictdesign.pathways.drops import PullBox
>>> lay = Layout(Floor("TR", rect(0, 0, 9000, 6000), ceiling_mm=3000))
>>> lay.pathways.append(Pathway("C-1", ((500, 500), (8500, 500), (8500, 5500)),
...                             product="conduit:emt-53", elevation_mm=2600))
>>> lay.pathway_items.append(PullBox("PB-1", 4000, 500, "C-1"))
>>> for q, unit, slug, _, level in bom(lay):
...     if "conduit" in slug or "box" in slug:
...         print(q, slug)
5 conduit:emt-53-straight
1 conduit:emt-53-elbow-90-r15in
1 generic:pull-box-16in
5 conduit:emt-53-coupling
7 conduit:emt-53-conduit-clamp
4 conduit:emt-53-box-connector
4 conduit:emt-53-bushing
"""

from __future__ import annotations

import math
import re
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import replace
from functools import cache
from typing import TYPE_CHECKING, cast

from .. import data
from .._frozen import read_only
from ..parts.assembly import AssemblyType, Line, Occurrence, PartType, Placement
from ..parts.assembly import bom as _bom
from ..precision import EPS
from ..supports.frames import anchor_part
from ..supports.strut import anchor_for
from ..units import in_to_mm
from .components import (
    ALONG,
    BEND_SEGMENTS,
    BRIDGE,
    END_PIECES,
    OPEN_TRAYS,
    SNAP_MM,
    Component,
    ComponentError,
    accessories,
    carrier_of,
    components,
    fitting_kinds,
    segment_count,
    stock_length,
)
from .jhooks import open_supports
from .racking import from_slab
from .trapezes import trapeze_of, trapezes
from .tray_supports import lines as support_lines
from .tray_supports import support, supports

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing
    from ..draw.sheets import Table
    from ..spaces.floor import Layout
    from .joints import Joint
    from .trapezes import Trapeze

__all__ = ["FIELD_TURNS", "TURNS", "part_types", "assembly_lines", "assembly_type",
           "occurrences", "at_building_joints", "bom", "bom_table", "bom_drawing"]  # fmt: skip

FIELD_TURNS = ("basket",)  # carriers whose turns are cut and bent in the field by default
TURNS = ("bend", "tee", "cross")  # the fittings a field-made turn replaces
_USUAL_WIDTH_MM = in_to_mm(12.0)  # the tray width assembly_lines counts for when not given
_SECTION = re.compile(r":s(\d+)$")


@cache
@read_only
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


def assembly_lines(on: str, carrier: str, width_mm: float = _USUAL_WIDTH_MM,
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
    return re.sub(r"-\d+(\.\d+)?(x\d+)*$", "", what) or "part"


def _angle(c: Component) -> int:
    if c.angle_deg is not None:
        return round(c.angle_deg)
    return 90


_OPPOSITE = 0.9998  # two arms this near to opposite go straight through, to a degree


def _piece(c: Component) -> PartType:
    """The piece itself, sized by its product."""
    if c.spools:
        return _sized(c, "slack-section", "Slack section")
    if c.kind in ("segment", "riser"):
        return _sized(c, "straight", "Straight section")
    if c.kind in END_PIECES or (c.kind == "waterfall" and c.fitted):
        slug = c.fitted[0] if c.fitted else c.kind
        return _sized(c, slug, accessories()[slug]["label"], "accessory")
    if c.kind in ("jhook", "waterfall"):
        other = open_supports().get(c.product.slug)
        label = fitting_kinds().get(c.kind, {}).get("label", other.name if other else "J-hook")
        return _sized(c, "" if c.kind == "jhook" else "waterfall", label)
    label = fitting_kinds().get(c.kind, {}).get("label", c.kind.replace("-", " ").capitalize())
    if c.carrier == "raceway" and c.kind in ("tee", "cross", "reducer"):
        return _duct_piece(c, label)
    if c.carrier == "conduit" and c.kind in ("bend", *_VERTICAL_BENDS) and c.radius_mm:
        return _elbow(c)
    if c.kind in ("bend", *_VERTICAL_BENDS):
        a = _angle(c)
        return _sized(c, f"{c.kind}-{a}", f"{label} {a}°")
    if c.carrier in OPEN_TRAYS and c.kind in ("tee", "cross", "reducer"):
        return _tray_fitting(c, label)
    if c.carrier == "conduit" and c.kind in ("tee", "cross"):  # conduits branch in a box
        return _sized(c, f"junction-box-{_arms(c)}", f"Junction box for {_arms(c)} conduits")
    return _sized(c, c.kind, label)


def _tray_fitting(c: Component, label: str) -> PartType:
    """An open tray's tee, wye, cross or reducer, named as it is ordered: by the widths it joins
    where they differ, and by the hand of one that isn't the same both ways."""
    widths = c.arm_widths_mm or (c.width_mm,) * len(c.arms)
    what, hand = c.kind, ""
    if c.branch_hand:
        what, hand = f"wye-{round(c.branch_deg or 0)}-{c.branch_hand}", f", {c.branch_hand} hand"
        label = f"Horizontal wye {round(c.branch_deg or 0)}°"
    elif c.arm_offsets_mm:
        side = "right" if c.arm_offsets_mm[0] > 0 else "left"
        what, label = f"reducer-{side}", f"{side.capitalize()}-hand reducer"
    if len({round(w) for w in widths}) < 2:
        return _sized(c, what, label + hand)
    if c.kind == "tee":  # the run first, then the branch
        run = [w for u, w in zip(c.arms, widths, strict=True) if any(
            u[0] * v[0] + u[1] * v[1] < -_OPPOSITE for v in c.arms)]  # fmt: skip
        sizes = [*sorted(run, reverse=True), *(list(Counter(widths) - Counter(run)))]
    else:
        sizes = sorted(widths, reverse=True)
    if c.kind != "reducer" and not c.branch_hand:
        label = f"Reducing {label[0].lower()}{label[1:]}"
    mm = [str(round(w)) for w in sizes]
    return _sized(c, f"{what}-{'x'.join(mm)}", f"{label}{hand}, {' x '.join(mm)} mm")


def _duct_piece(c: Component, label: str) -> PartType:
    """A fiber raceway's tee, cross or adapter, by the smaller size it takes."""
    from .raceway_parts import piece

    what = piece(c)
    if "cut-in-tee" in c.fitted:
        small = what.removeprefix("cut-in-tee-").replace("x", " x ")
        return _sized(c, what, f"Cut-in tee with a {small} in branch")
    small, _, side = what.partition("-")[2].partition("-")
    small = small.replace("x", " x ")
    if c.kind == "reducer":
        to = {"": "Adapter to", "dual": "Adapter to two"}.get(
            side, f"{side.capitalize()} adapter to"
        )
        return _sized(c, what, f"{to} {small} in" if small else "Adapter")
    return _sized(c, what, f"{label} with a {small} in branch" if small else label)


def _end_elbow(c: Component) -> list[Line]:
    """The down elbow at a raceway's end and the flare under it."""
    label = fitting_kinds()["vertical-outside-bend"]["label"]
    flare = accessories()["trumpet-flare"]["label"]
    return [Line(_sized(c, "vertical-outside-bend-90", f"{label} 90°")),
            Line(_sized(c, "trumpet-flare", flare, "accessory"))]  # fmt: skip


def _elbow(c: Component) -> PartType:
    """A conduit's elbow by its angle and its radius to the centerline, in inches."""
    from .conduit import FLEXIBLE
    from .conduit_parts import elbows

    radius_mm = (c.radius_mm or 0.0) + c.product.outer_mm / 2
    radius_in = f"{round(radius_mm / in_to_mm(1.0), 2):g}"
    listed = next((e for e in elbows(c.product.conduit, c.product.size)
                   if abs(e.radius_mm - radius_mm) < 0.1), None)  # fmt: skip
    a, prod = _angle(c), c.product
    if prod.conduit in FLEXIBLE:
        return PartType(f"{prod.name}-bend-{a}-r{radius_in}in",
                        f"Bend {a}°, {radius_in} in radius, by hand, {prod.name}", "bend",
                        source=prod.source)  # fmt: skip
    made = "" if listed else ", bent in the field or made to order"
    return PartType(f"{prod.name}-elbow-{a}-r{radius_in}in",
                    f"Elbow {a}°, {radius_in} in radius{made}, {prod.name}", "elbow",
                    source=listed.source if listed else prod.source)  # fmt: skip


_VERTICAL_BENDS = ("vertical-outside-bend", "vertical-inside-bend")


def _arms(c: Component) -> int:
    if c.carrier == "raceway" and c.kind == "reducer" and ":reducer" in c.key:
        return 1  # the piece before it counts the joint they share
    return len(c.arms) or fitting_kinds().get(c.kind, {}).get("arms", 2)


def _tube_lines(c: Component) -> tuple[list[Line], str]:
    """The tubes from a raceway's exit to its rack, with the adapter they fit into, and their length
    for the slug of its assembly."""
    from .raceways import tube_fit, tube_length_ft

    fit = tube_fit(c.fitted[0], c.product.width_mm, c.product.depth_mm) if c.tubes else None
    if fit is None:
        return [], ""
    ft = max(tube_length_ft(sum(map(math.dist, t, t[1:]))) for t in c.tubes)
    source = data.load("raceways")["tube"]["source"]
    opening, n = fit.slug.replace("x", " x "), len(c.tubes)
    to = "a 2 in tube" if n == 1 else f"2 in tubes, {n} of them"
    return [Line(PartType(f"generic:raceway-{fit.slug}-tube-adapter-{n}",
                          f"Adapter from a {opening} in opening to {to}", "tube-adapter",
                          "accessory", source=fit.source)),
            Line(PartType(f"generic:raceway-tube-2in-{ft}ft", f"Flexible tube, 2 in, {ft} ft long",
                          "tube", "accessory", source=source), n)], f"-tube-{ft}ft"  # fmt: skip


def assembly_type(c: Component, field_turns: Sequence[str] = FIELD_TURNS, *,
                  framed: bool = True) -> AssemblyType:  # fmt: skip
    """One component as an assembly type: the piece and what ``data/tray_assemblies.toml``
    puts on it. A turn (bend, tee or cross) on a carrier in ``field_turns`` is a straight
    section cut and bent in the field; on basket otherwise, a radius kit. A trapeze has its
    strut, rods and anchors (``pathways.trapezes``), left out with ``framed=False`` for one that
    shares another's."""
    carrier = c.carrier
    lines: list[Line] = []
    kind = c.kind
    sized = _conduit_lines(c) if carrier == "conduit" else []
    if kind == "segment":
        lines.append(Line(_piece(c)))
        m = _SECTION.search(c.key)
        if m and int(m.group(1)) > 1:
            lines += _lines("section-joint", c) + sized
        joint = len(lines) > 1
        slug = f"{_piece(c).slug}-assembly{'-joint' if joint else ''}"
        name = f"Straight section{' and joint' if joint else ''}"
        return AssemblyType(slug, name, "segment", tuple(lines),
                            ifc_class="IfcCableCarrierSegment")  # fmt: skip
    if kind == "support" and c.mount.startswith("racking:"):
        # The racking itself is counted once, as an occurrence of its own.
        lines = _lines("trapeze", c) + sized
        what = f"{carrier}-{c.product.slug}" if sized else carrier
        return AssemblyType(f"generic:racking-place-{what}-{_q(c.width_mm)}mm", "Place on racking",
                            "support", tuple(lines) or (Line(_piece(c)),),
                            ifc_class="IfcElementAssembly",
                            ifc_predefined="SUPPORTINGASSEMBLY")  # fmt: skip
    if kind == "support" and c.mount in {s.slug for s in supports()}:
        lines = support_lines(c) + sized
        if c.carrier != "raceway":  # its bracket holds it with no clamps
            lines += _lines("trapeze", c)
        drop_mm = abs(c.points[0][2] - c.points[1][2])
        what = f"{carrier}-{c.product.slug}" if sized else carrier
        size = f"{_q(c.width_mm)}{f'x{_q(drop_mm)}' if drop_mm else ''}mm"
        return AssemblyType(f"generic:{c.mount}-place-{what}-{size}", support(c.mount).name,
                            "support", tuple(lines), ifc_class="IfcElementAssembly",
                            ifc_predefined="SUPPORTINGASSEMBLY")  # fmt: skip
    if kind == "support":
        on = "stand" if c.mount == "stand" else "trapeze"
        drop_m = abs(c.points[0][2] - c.points[1][2]) / 1000 if len(c.points) > 1 else 0.0
        if on == "trapeze" and framed and drop_m:
            lines += trapeze_of([c]).frame.parts()
        lines += _lines(on, c) + sized
        name = "Floor stand" if on == "stand" else "Trapeze support"
        if on == "trapeze" and not framed:
            on, name = "trapeze-place", "Place on a shared trapeze"
        what = f"{carrier}-{c.product.slug}" if sized else carrier
        size = f"{_q(c.width_mm)}x{_q(drop_m * 1000)}mm"
        return AssemblyType(f"generic:{on}-{what}-{size}", name, "support",
                            tuple(lines) or (Line(_piece(c)),), ifc_class="IfcElementAssembly",
                            ifc_predefined="SUPPORTINGASSEMBLY")  # fmt: skip
    if kind == "riser-support":
        return AssemblyType(f"generic:wall-support-{carrier}-{_q(c.width_mm)}mm", "Wall support",
                            "support", tuple(_lines("riser-support", c)) + tuple(sized),
                            ifc_class="IfcElementAssembly",
                            ifc_predefined="SUPPORTINGASSEMBLY")  # fmt: skip
    if kind in ("jhook", "waterfall"):
        lines = [Line(_piece(c))]
        lines += _lines(kind, c)
        if c.fitted and c.fitted[0] == "end-elbow":
            lines = _end_elbow(c)
        section = accessories()[c.fitted[0]].get("junctions", 0) if c.fitted else 0
        if section:  # a downspout is a section of its own, joined at each end
            lines += _lines("fitting-arm", c, section)
        tubes, long = _tube_lines(c)
        return AssemblyType(f"{_piece(c).slug}{long}-assembly", _piece(c).name, kind,
                            tuple(lines + tubes))  # fmt: skip
    if kind in END_PIECES:
        lines = [Line(_piece(c))]
        if kind == "end-elbow":
            lines = _end_elbow(c) + _lines("fitting-arm", c)
        return AssemblyType(f"{_piece(c).slug}-assembly", _piece(c).name, kind, tuple(lines),
                            level="accessory")  # fmt: skip
    if "hinged-splice" in c.fitted:
        return AssemblyType(f"generic:hinged-turn-{c.product.slug}-{_angle(c)}",
                            f"Hinged turn {_angle(c)}°", "connector",
                            tuple(_lines("hinged-turn", c)), ifc_class="IfcCableCarrierFitting",
                            ifc_predefined="CONNECTOR")  # fmt: skip
    if kind == "connector":
        lines = _lines("connector", c) + sized
        if not lines:
            lines = [Line(_piece(c))]
        what = f"{carrier}-{c.product.slug}" if sized else carrier
        return AssemblyType(f"generic:connector-{what}", "Splice connector", "connector",
                            tuple(lines), ifc_class="IfcCableCarrierFitting",
                            ifc_predefined="CONNECTOR")  # fmt: skip
    if "cut-in-tee" in c.fitted:  # the run goes on through it, and only its branch is joined
        return AssemblyType(f"{_piece(c).slug}-assembly", _piece(c).name, "tee",
                            (Line(_piece(c)), Line(_sized(c, "straight", "Straight section")),
                             *_lines("fitting-arm", c)))  # fmt: skip
    arms = _arms(c)
    method = ""
    if kind in TURNS and carrier in field_turns:
        method = "field"
        straight = _sized(c, "straight", "Straight section")
        lines = [Line(straight, role=kind)] + _lines("field-turn", c)
    elif kind in TURNS and assembly_lines("prefab-turn", carrier):
        method = "prefab"
        lines = _lines("prefab-turn", c)
    elif BEND_SEGMENTS in c.fitted:
        method, n = "segments", segment_count(c)
        label = accessories()[BEND_SEGMENTS]["label"]
        segment = f"{BEND_SEGMENTS}-{_degrees(c, n)}"
        lines = [Line(_sized(c, segment, f"{label} {_degrees(c, n)}°"), n)]
        if n > 1:
            lines += _lines("segment-joint", c, n - 1)
    else:
        lines = [Line(_piece(c))]
    lines += sized
    if kind != "riser":
        lines += _lines("fitting-arm", c, arms)
    piece = _piece(c)
    slug = f"{piece.slug}-{method}" if method else f"{piece.slug}-assembly"
    if kind == "riser" and sized:
        slug += f"-{_riser_joints(c)}-joint"
    made = {"field": ", made in the field", "segments": ", made of segments"}.get(method, "")
    name = f"{piece.name}{made}"
    ifc = "IfcCableCarrierSegment" if kind == "riser" else "IfcCableCarrierFitting"
    return AssemblyType(slug, name, _kind(piece.kind), tuple(lines), ifc_class=ifc)


def _degrees(c: Component, n: int) -> str:
    """The angle each of a vertical bend's ``n`` segments turns, as it is ordered."""
    return f"{(90.0 if c.angle_deg is None else c.angle_deg) / n:g}"


def _riser_joints(c: Component) -> int:
    """How many joints a riser of conduit has: one where each stick ends and the next begins."""
    stock, _ = stock_length(c.carrier, c.product)
    return max(0, math.ceil(c.length_mm / stock - EPS) - 1) if stock else 0


def _conduit_lines(c: Component) -> list[Line]:
    """The sized parts one piece of a conduit takes, from ``conduit_parts.part_lines``: an end
    on each arm of the box where three or four runs meet."""
    from .conduit_parts import part_lines

    on = {"segment": "section-joint", "support": "support", "connector": "connector",
          "bend": "elbow", "tee": "end", "cross": "end", "riser": "section-joint",
          "riser-support": "support",
          **dict.fromkeys(_VERTICAL_BENDS, "elbow")}.get(c.kind)  # fmt: skip
    times = _arms(c) if on == "end" else 1
    if c.kind == "riser":  # a coupling where one stick of conduit ends and the next begins
        times = _riser_joints(c)
    return [Line(p, n * times) for p, n in part_lines(on, c.product)] if on and times else []


def _conduit_ends(layout: Layout, parts: Sequence[Component]) -> list[Occurrence]:
    """What ``parts`` do not show of the layout's conduit pathways that they hold: each end that
    meets no other run, and each pull box with an end on either side."""
    from .conduit_parts import conduit_bodies, part_lines
    from .drops import PullBox, box_side_mm

    drawn = {c.pathway for c in parts if c.carrier == "conduit" and c.kind == "segment"}
    joints = [c for c in parts if c.carrier == "conduit" and c.kind in ("connector", *TURNS)]
    climbs = [c for c in parts if c.carrier == "conduit" and c.kind in _VERTICAL_BENDS]
    out: list[Occurrence] = []
    for w in layout.pathways:
        if w.name not in drawn:
            continue
        prod = carrier_of(w)[1]
        end = part_lines("end", prod)
        if not end:
            continue
        for which, (x, y), (x1, y1) in (("start", w.points[0], w.points[1]),
                                        ("end", w.points[-1], w.points[-2])):  # fmt: skip
            if any(w.name in (c.pathways or (c.pathway,))
                   and math.dist(c.points[0][:2], (x, y)) <= SNAP_MM for c in joints):  # fmt: skip
                continue
            far = w.points[-1] if which == "start" else w.points[0]
            if any(c.pathway == w.name and math.dist(c.points[0][:2], (x, y))
                   < math.dist(c.points[0][:2], far) for c in climbs):  # fmt: skip
                continue  # it climbs from here to another level
            out.append(Occurrence(
                f"conduit-end:{w.name}:{which}",
                AssemblyType(f"{prod.name}-end", f"Conduit end, {prod.name}", "conduit-end",
                             tuple(Line(p, n) for p, n in end), level="accessory"),
                Placement(_q(x), _q(y), _q(w.elevation_mm),
                          _q(math.degrees(math.atan2(y1 - y, x - x1)) % 360) % 360)))  # fmt: skip
        for box in layout.pathway_items:
            if not isinstance(box, PullBox) or box.pathway != w.name:
                continue
            side_in = f"{round(box_side_mm(layout, box) / in_to_mm(1.0), 1):g}"
            piece = PartType(f"generic:pull-box-{side_in}in",
                             f"Pull box, {side_in} x {side_in} in", "pull-box",
                             source=_box_source())  # fmt: skip
            if box.body:
                body = PartType(f"{prod.name}-body-{box.body.lower()}",
                                f"Conduit body {box.body}, {prod.name}", "conduit-body",
                                source=conduit_bodies()["source"])  # fmt: skip
                out.append(Occurrence(
                    f"pull-box:{box.tag}",
                    AssemblyType(f"{body.slug}-assembly", body.name, "conduit-body",
                                 (Line(body),)),
                    Placement(_q(box.x_mm), _q(box.y_mm), _q(w.elevation_mm))))  # fmt: skip
                continue
            branched = any(_branches_in(c, box) for c in parts)  # its ends are the branch's
            ends = () if branched else tuple(Line(p, n * 2) for p, n in end)
            out.append(Occurrence(
                f"pull-box:{box.tag}",
                AssemblyType(f"{piece.slug}-{prod.slug}{'-branched' if branched else ''}",
                             piece.name, "pull-box", (Line(piece), *ends)),
                Placement(_q(box.x_mm), _q(box.y_mm), _q(w.elevation_mm))))  # fmt: skip
    return out


def _box_source() -> str:
    return data.by_slug("conduit_fittings", "box_size")["screw-cover"]["source"]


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


def _is_body(layout: Layout, c: Component) -> bool:
    """Whether a conduit body takes the place of this bend, so that no elbow is bought."""
    from .drops import PullBox

    return c.carrier == "conduit" and c.kind == "bend" and any(
        isinstance(b, PullBox) and b.body and b.pathway in (c.pathways or (c.pathway,))
        and math.dist((b.x_mm, b.y_mm), c.points[0][:2]) <= SNAP_MM
        for b in layout.pathway_items)  # fmt: skip


def _along(c: Component) -> list[Line]:
    """What is fitted along a piece (``Component.fitted``): by the meter on a straight length or a
    riser, and one made for each fitting."""
    out = []
    straight = c.kind in ("segment", "riser")
    for slug in c.fitted:
        row = accessories()[slug]
        if slug == BRIDGE:
            out.append(Line(_bridge(c)))
        if row["on"] not in ALONG:
            continue
        what = f"{slug}-straight" if straight else f"{slug}-{c.kind}"
        if c.carrier == "raceway" and c.kind in ("tee", "cross", "reducer"):
            what = f"{slug}-{_duct_piece(c, '').slug.rpartition(c.product.slug + '-')[2]}"
        turn = f"-{_angle(c)}" if c.kind == "bend" or c.vertical else ""
        piece = _piece(c).name
        label = f"{row['label']}, " + (c.product.name if straight else piece[0].lower() + piece[1:])
        name = c.product.slug or c.carrier
        part = PartType(f"generic:{name}-{what}{turn}", label, slug, "accessory",
                        "m" if straight else "each", source=row["source"])  # fmt: skip
        pairs = 2 if row["on"] == "sides" else 1
        out.append(Line(part, _q(c.length_mm / 1000 * pairs) if straight else pairs))
    return out


def _junction_widths(c: Component) -> tuple[float, float]:
    """The widths of the two trays that meet at a tee or cross, the first arm's line first."""
    widths = c.arm_widths_mm or (c.width_mm,) * len(c.arms)
    x, y = c.arms[0]
    along: list[float] = []
    across: list[float] = []
    for (u, v), w in zip(c.arms, widths, strict=True):
        (along if abs(u * x + v * y) > math.sqrt(0.5) else across).append(w)
    return max(along), max(across or along)


def _bridge(c: Component) -> PartType:
    """The crossover bridge on a junction: a maker's kit for its two widths, if there is one."""
    from .bridge_kits import kits_for

    row = accessories()[BRIDGE]
    one, other = _junction_widths(c)
    kit = next(iter(kits_for(one, other)), None) if c.kind == "cross" else None
    if kit:
        return PartType(kit.slug, f"{row['label']}, {kit.maker} {kit.part}", BRIDGE, "accessory",
                        source=kit.source)  # fmt: skip
    wide = "x".join(str(round(w)) for w in sorted((one, other), reverse=True))
    return PartType(f"generic:{BRIDGE}-{c.kind}-{wide}", f"{row['label']}, {c.kind}, trays "
                    f"{wide.replace('x', ' and ')} mm wide, made to order", BRIDGE, "accessory",
                    source=row["source"])  # fmt: skip


def _with_fitted(t: AssemblyType, c: Component) -> AssemblyType:
    if not c.fitted:
        return t
    size = f"-{_q(c.length_mm)}mm" if c.kind in ("segment", "riser") else ""
    if BRIDGE in c.fitted:
        one, other = _junction_widths(c)
        size = f"-{round(one)}x{round(other)}mm"
    return replace(t, slug=f"{t.slug}-{'-'.join(c.fitted)}{size}", lines=(*t.lines, *_along(c)))


def occurrences(layout: Layout, parts: Sequence[Component] | None = None, *,
                field_turns: Sequence[str] = FIELD_TURNS,
                share: bool = False, bonding: bool = False,
                hung: Iterable[Trapeze] | None = None) -> list[Occurrence]:  # fmt: skip
    """One occurrence for each component of the layout (or of ``parts``), in their order,
    keyed by the component's key; then the ends and pull boxes of the conduit pathways among
    them. With ``share``, pathways that line up hang from shared trapezes
    (``pathways.trapezes``), each an occurrence of its own keyed ``trapeze:`` and the first
    support it stands for. ``hung`` gives the trapezes to count in place of those, and has to
    hold the same supports as the layout. With ``bonding``, the expansion splices and bonding
    jumpers of ``pathways.joints`` are counted too, the jumpers of each joint an occurrence
    keyed ``joint:``."""
    parts = components(layout) if parts is None else parts
    if hung is not None:
        hung = _all_held(layout, parts, hung)
    elif share:
        hung = trapezes(layout, parts, share=True)
    out = [Occurrence(c.key, _with_fitted(assembly_type(c, field_turns, framed=hung is None), c),
                      _placement(c)) for c in parts if not _is_body(layout, c)]  # fmt: skip
    out = _in_boxes(layout, parts, out)
    out += [Occurrence(t.frame.name, cast("AssemblyType", t.frame), t.at) for t in hung or ()]
    out += [
        Occurrence(f"racking:{r.name}", cast("AssemblyType", from_slab(layout, r)[0]))
        for r in layout.racking
    ]  # its posts reach through a raised floor
    if bonding:
        out = _bonding(layout, out)
    out = _anchored(layout, out)
    return out + _conduit_ends(layout, parts) + _sleeves(layout)


def _all_held(layout: Layout, parts: Sequence[Component],
              hung: Iterable[Trapeze]) -> list[Trapeze]:  # fmt: skip
    """``hung``, when it holds each hung support of ``parts`` once and nothing else."""
    hung = list(hung)
    need = Counter(h.key for t in trapezes(layout, parts) for h in t.holds)
    have = Counter(h.key for t in hung for h in t.holds)
    if need != have:
        missing, extra = need - have, have - need
        if missing:
            said = f"leave out {missing.total()}, such as {next(iter(missing))}"
        else:
            said = f"hold {next(iter(extra))} twice, or it is not a support to hang"
        raise ComponentError(f"The trapezes given {said}: take them from this layout, as it is.")
    return hung


def _sleeves(layout: Layout) -> list[Occurrence]:
    """The sleeves and firestop devices that name their product (``pathways.sleeves``)."""
    from .drops import Sleeve
    from .sleeves import assembly

    return [Occurrence(f"sleeve:{s.tag}", assembly(s),
                       Placement(_q(s.x_mm), _q(s.y_mm), _q(s.elevation_mm or 0.0),
                                 _q(s.facing_deg) % 360))
            for s in layout.pathway_items if isinstance(s, Sleeve) and s.product]  # fmt: skip


def _anchored(layout: Layout, out: list[Occurrence]) -> list[Occurrence]:
    """``out`` with the beam clamps of a support that no trapeze was given for made inserts, where
    the layout says that concrete or a deck is over it."""
    above = layout.floor.structure.above
    if above in ("", "steel"):
        return out
    insert, clamp = anchor_for(above), "generic:beam-clamp-"

    def swap(line: Line) -> Line:
        if not line.part.slug.startswith(clamp):
            return line
        return replace(line, part=anchor_part(insert, line.part.slug.removeprefix(clamp)))

    return [replace(o, type=replace(o.type, slug=f"{o.type.slug}-{insert}",
                                    lines=tuple(map(swap, o.type.lines))))
            if isinstance(o.type, AssemblyType) and ":support:" in o.key
            and any(line.part.slug.startswith(clamp) for line in o.type.lines)
            else o for o in out]  # fmt: skip


def _in_boxes(layout: Layout, parts: Sequence[Component],
              out: list[Occurrence]) -> list[Occurrence]:  # fmt: skip
    """``out`` with only the conduits' ends left of a branch made in one of the layout's pull
    boxes, which are counted by themselves."""
    at = {c.key for c in parts for b in layout.pathway_items if _branches_in(c, b)}
    return [replace(o, type=replace(o.type, slug=f"{o.type.slug}-in-pull-box",
                                    name="Conduit ends in a pull box", lines=o.type.lines[1:]))
            if o.key in at and isinstance(o.type, AssemblyType) and len(o.type.lines) > 1
            else o for o in out]  # fmt: skip


def _branches_in(c: Component, box: object) -> bool:
    from .drops import PullBox

    return (c.carrier == "conduit" and c.kind in ("tee", "cross") and isinstance(box, PullBox)
            and not box.body and box.pathway in (c.pathways or (c.pathway,))
            and math.dist((box.x_mm, box.y_mm), c.points[0][:2]) <= SNAP_MM)  # fmt: skip


def _bonding(layout: Layout, out: list[Occurrence]) -> list[Occurrence]:
    """``out`` with each splice that ``pathways.joints`` finds must slide made an expansion splice,
    and then the jumpers each joint takes."""
    from .joints import joints

    found = joints(layout)
    return _sliding(layout, out, found)


def at_building_joints(layout: Layout, out: list[Occurrence]) -> list[Occurrence]:
    """The parts of a layout with what its trays take where they go over the building's expansion
    joints: an expansion splice in place of a rigid one, or one more where the tray is cut, and the
    jumpers across it.

    Parameters
    ----------
    layout
        The layout.
    out
        Its parts, from ``occurrences``.

    Returns
    -------
    list[Occurrence]
        Them with those splices and jumpers; as they are when the building has no joint.
    """
    from .joints import BUILDING, joints

    if not layout.floor.joints:
        return out
    return _sliding(layout, out, [j for j in joints(layout) if j.kind == BUILDING])


def _guided(layout: Layout, out: list[Occurrence], found: Sequence[Joint]) -> list[Occurrence]:
    """Parts with a guide in place of each hold-down clip where a tray has to slide, which is at
    every support between two expansion splices but the middle one."""
    from .joints import _held

    guide = part_types()["generic:expansion-guide"]
    slides = {key for key, how in _held(layout, found).items() if how == "guide"}

    def moved(o: Occurrence) -> Occurrence:
        if o.key not in slides or not isinstance(o.type, AssemblyType):
            return o
        lines = tuple(Line(guide, line.quantity) if line.part.kind == "hold-down" else line
                      for line in o.type.lines)  # fmt: skip
        return replace(o, type=replace(o.type, slug=f"{o.type.slug}-guide", lines=lines))

    return [moved(o) for o in out]


def _sliding(layout: Layout, out: list[Occurrence],
             found: Sequence[Joint]) -> list[Occurrence]:  # fmt: skip
    """Parts with the expansion splices, guides and jumpers of some joints."""
    known, kit = part_types(), part_types()["generic:expansion-splice-kit"]
    slides = {j.refs[-1]: Line(kit) for j in found
              if j.kind == "expansion" or (j.kind == "building" and not j.cut)}  # fmt: skip
    out = [replace(o, type=replace(o.type, slug=f"{o.type.slug}-expansion", lines=tuple(
               slides[o.key] if line.part.kind == "splice-kit" else line for line in o.type.lines)))
           if o.key in slides and isinstance(o.type, AssemblyType) else o for o in out]  # fmt: skip
    out = _guided(layout, out, found)
    for joint in found:
        x, y, z = joint.at
        if joint.cut:
            t = AssemblyType("generic:expansion-splice", "Expansion splice", "splice",
                             (Line(kit),), level="accessory")  # fmt: skip
            out.append(Occurrence(f"{joint.key}:splice", t, Placement(_q(x), _q(y), _q(z))))
        if joint.jumpers:
            t = AssemblyType(f"generic:jumpers-{joint.jumpers}", "Bonding jumpers", "jumper",
                             (Line(known["generic:bonding-jumper"], joint.jumpers),),
                             level="accessory")  # fmt: skip
            out.append(Occurrence(joint.key, t, Placement(_q(x), _q(y), _q(z))))
    return out


def bom(layout: Layout, parts: Sequence[Component] | None = None, *,
        field_turns: Sequence[str] = FIELD_TURNS,
        levels: Iterable[str] = ("element", "accessory", "hardware"),
        share: bool = False, bonding: bool = False,
        hung: Iterable[Trapeze] | None = None) -> list[tuple]:  # fmt: skip
    """The layout's pathway bill of materials, as ``parts.assembly.bom`` gives it: (quantity,
    unit, part, name, level) lines, elements first; with ``share``, on shared
    trapezes, or on those of ``hung``, and with ``bonding``, with the jumpers and expansion
    splices its joints take.

    >>> from ictdesign.pathways.trapezes import fit_trapezes
    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
    >>> for name, z in (("Data", 2600), ("Power", 2300)):
    ...     lay.pathways.append(Pathway(name, ((500, 500), (5500, 500)),
    ...                                 product="generic:ladder-24x4", elevation_mm=z))
    >>> held = [t for t, _ in fit_trapezes(lay, share=True)]
    >>> [(n, slug) for n, _, slug, *_ in bom(lay, hung=held) if "clamp" in slug]
    [(4, 'generic:beam-clamp-3-8'), (2, 'generic:beam-clamp-1-2')]
    """
    return _bom(occurrences(layout, parts, field_turns=field_turns, share=share,
                            bonding=bonding, hung=hung), tuple(levels))  # fmt: skip


_LEVEL_HEADINGS = {"element": "Pathway pieces", "accessory": "Accessories",
                   "hardware": "Hardware"}  # fmt: skip


def bom_table(layout: Layout, parts: Sequence[Component] | None = None, *,
              field_turns: Sequence[str] = FIELD_TURNS, title: str = "Pathway bill of materials",
              size: float = 2.0, share: bool = False,
              hung: Iterable[Trapeze] | None = None) -> Table:  # fmt: skip
    """The bill of materials as a schedule (``draw.sheets.Table``) for a sheet: the pieces,
    then the accessories, then the hardware, each under a heading, with a note that the counts
    are typical and need validation. ``share`` and ``hung`` are those of ``bom``. ``Table.csv``
    writes it for a spreadsheet.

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
    for q, unit, slug, name, lv in bom(layout, parts, field_turns=field_turns, share=share,
                                     hung=hung):  # fmt: skip
        if lv != level:
            level = lv
            rows.append(Heading(_LEVEL_HEADINGS[lv]))
        rows.append((f"{round(q, 2):g}", unit, slug, name))
    cols = [Column("Qty", 14, "end"), Column("Unit", 12), Column("Part", 62), Column("Name", 82)]
    notes = ["Counts are typical of makers' catalogs and installation guides "
             "(data/tray_assemblies.toml): confirm them against the product bought "
             "(needs validation, pending)."]  # fmt: skip
    return Table(title, cols, rows, size, notes)


def bom_drawing(layout: Layout, parts: Sequence[Component] | None = None, *,
                field_turns: Sequence[str] = FIELD_TURNS,
                title: str = "Pathway bill of materials", share: bool = False,
                hung: Iterable[Trapeze] | None = None) -> Drawing:  # fmt: skip
    """``bom_table`` drawn on its own, to place on a sheet or show in a page."""
    from ..draw import Drawing

    t = bom_table(layout, parts, field_turns=field_turns, title=title, share=share, hung=hung)
    return Drawing(view=(0, 0, t.width, t.height()), units="mm", stroke=0.25, font=2.0,
                   title=title).add(*t.draw(0, 0))  # fmt: skip
