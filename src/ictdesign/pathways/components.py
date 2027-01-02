"""The pieces a contractor installs for a layout's pathways: straight segments, fittings,
supports, J-hooks and waterfalls, worked out from each pathway's centerline.

A ``spaces.floor.Pathway`` is a centerline with a width, depth and elevation. Give it a
``carrier`` (``ladder``, ``ventilated``, ``solid``, ``basket``, ``channel``, ``runway`` for
ladder rack, ``wireway``, ``raceway`` for fiber raceway, ``conduit`` or ``jhook``) or a
``product`` from a catalog (``generic:ladder-12x4``, from ``data/pathway_components.toml``;
conduit as ``conduit:emt-27``, a type of ``pathways.conduit`` and its metric designator).
``components(layout)`` then gives, in a fixed order:

* ``segment``: a straight section, the run between two fittings cut into stock lengths
  (``section_length``: 12 ft for ladder, 3 m for basket) with the last one shorter, ending
  where each fitting's sweep begins, so the pieces meet;
* fittings where runs meet: ``bend`` (two runs at an angle), ``tee`` (three), ``cross``
  (four), ``connector`` (two runs in line, ``reducer`` when their widths differ), at a turn of
  one pathway or where pathways at the same elevation meet or cross. Bends, tees and crosses
  sweep round at an inside radius (``sweep_radius``), as Revit draws them: the pathway's own,
  else its product's or carrier's usual one; cable runway's junctions are square. A turn
  between runs of different widths is a ``bend`` at the narrower width and a ``reducer`` on the
  wider run (``fitting:...:reducer``), as NEMA VE 1 makes no reducing elbow, so each fitting's
  rails meet its runs. ``check_widths`` finds the reducers no one asked for,
  ``check_fittings`` the runs too short for the sweeps at their ends, and ``check_ends`` the
  trays that stop just short of another and so don't join it;
* a change of level where a pathway ends over (or under) another of the same service and kind
  at another elevation: a ``vertical-outside-bend`` at the upper level turning down, a
  ``riser`` (a vertical straight section), and a ``vertical-inside-bend`` at the lower level,
  or a ``vertical-tee`` where the riser meets the other pathway part way along its run. They
  sweep round the same inside radius; ``vertical_outline`` gives their side view. Two pathways
  that run on in line may change level as an offset: two 60, 45 or 30 degree bends and a
  sloping ``riser`` between them, centered on the point where the pathways meet. That is at
  ``Pathway.climb_deg`` where one of them asks for an angle (``pathways.moves`` places a tray
  past an obstacle that way), and otherwise only where the levels are too close for two 90
  degree bends, at the steepest angle that fits;
  Every fitting kind is a row of ``data/tray_fittings.toml`` (``fitting_kinds``);
* ``support`` under each segment, at most one support span apart (a trapeze hung from the
  ceiling over the floor, a stand on the slab under a raised floor), and ``riser-support``
  behind or beside a riser that stands by a wall, fixed to it. Trapezes stand clear of a
  waterfall, and of a pathway that passes over theirs at an angle;
* ``jhook`` along a J-hook pathway, at its spacing and at each turn, instead of segments;
* ``waterfall`` on an open tray's edge over each rack that drops out of it, one a rack
  (``spaces.routes.drops``), on the edge toward the rack front, where its cables are
  patched. A tray that passes over another above a rack, with no fitting, has its own beside
  the lower one, where the rack isn't covered by it. ``check_waterfalls`` finds a row's tray
  whose waterfall lips miss the cabinet faces.

Each component has a stable ``key`` (``spaces.keys``): ``pathway:Ladder A:2`` for the second
run, ``fitting:Ladder A:v1`` for the turn at its second point, ``fitting:Ladder A:r1+Ladder
B:v0`` where Ladder B starts on Ladder A's first run. Points are plan coordinates (x east, y
south) and a height ``z`` above the finished floor at the carrier's underside, the center of
its width; ``spaces.frame.world`` puts them in a 3D model.

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3000))
>>> lay.pathways.append(Pathway("Runway", ((500, 500), (5500, 500), (5500, 3500)),
...                             product="generic:runway-12", elevation_mm=2400))
>>> parts = components(lay)
>>> [(c.kind, c.key, round(c.length_mm)) for c in parts if c.kind != "support"]
[('segment', 'pathway:Runway:1:s1', 3048), ('segment', 'pathway:Runway:1:s2', 1800), \
('segment', 'pathway:Runway:2', 2848), ('bend', 'fitting:Runway:v1', 0)]
>>> parts[0].width_mm, sum(c.kind == "support" for c in parts)
(304.8, 7)

Runway's junctions are square and its straight runs come in 10 ft sections. A ladder tray
sweeps its turn round a 12 in inside radius, and its first run of 4.5 m comes in a 12 ft
section and a shorter one:

>>> lay.pathways[0] = Pathway("Ladder", ((500, 500), (5500, 500), (5500, 3500)),
...                           product="generic:ladder-12x4", elevation_mm=2400)
>>> parts = components(lay)
>>> [(c.key, round(c.length_mm)) for c in parts if c.kind == "segment"]
[('pathway:Ladder:1:s1', 3658), ('pathway:Ladder:1:s2', 885), ('pathway:Ladder:2', 2543)]
>>> bend = parts[-1]
>>> bend.kind, bend.radius_mm, bend.reach_mm
('bend', 304.8, 457.2)

``fill(component, lines)`` gives a segment's fill and load through ``pathways.tray`` or
``pathways.conduit``, for the cables routed through it.
"""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field, replace
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING, Literal

from .. import data
from .._frozen import read_only
from ..errors import ICTDesignError
from ..precision import PARALLEL, at_least, close, coincident, fmt, round_up
from ..spaces.building_joints import sure_joints
from ..supports.frames import INSET_MM, OVERHANG_MM
from ..units import ft_to_m, in_to_mm

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from collections.abc import Sequence

    from ..cabling.cables import CableLine
    from ..spaces.floor import Layout, Pathway, PlacedRack
    from ..spaces.racks import VerticalManager
    from .conduit import ConduitFillResult
    from .raceway_parts import Junction, RacewayPart
    from .routing import CablePlan
    from .tray import LoadInput, TrayFillResult

__all__ = ["CARRIERS", "MATERIALS", "OPEN_TRAYS", "DROPS_OUT", "Product", "Component",
           "ComponentError", "Material", "along", "products", "product", "carrier_of",
           "components", "fill", "material_of", "material_key", "fitting_radius",
           "sweep_radius", "section_length", "rods",
           "check_supports", "check_ends", "check_fittings", "accessories", "flare_mm",
           "check_power_trays", "check_waterfalls", "check_widths", "runs", "fitting_outline",
           "SupportLoad", "support_loads",
           "SNAP_MM",
           "BEND_MULTIPLIER", "VERTICAL_KINDS", "fitting_kinds", "vertical_outline",
           "support_rules", "tray_load", "centerline", "ROD_CLEARANCE_MM", "WATERFALL_LIP_MM",
           "FRONT_TOLERANCE_MM", "joins"]  # fmt: skip

Point3 = tuple[float, float, float]

CARRIERS = ("ladder", "ventilated", "solid", "basket", "channel", "runway", "wireway",
            "raceway", "conduit", "jhook")  # fmt: skip
OPEN_TRAYS = ("ladder", "ventilated", "solid", "basket", "channel", "runway")
DROPS_OUT = (*OPEN_TRAYS, "raceway")  # cables leave these over a rack, by a waterfall or an exit
_TRAY_FILL = {"ladder": "ladder", "ventilated": "ladder", "runway": "ladder", "channel": "ladder",
              "basket": "basket", "solid": "solid",
              "raceway": "raceway"}  # fmt: skip  # pathways.tray types
_CONDUIT_SPAN_M = 3.0  # a conduit with no product: as EMT and RMC, NEC 358.30(A) and 344.30(B)
_CONDUIT_WALL_MM = 1.5  # a nominal wall for a conduit with no product, for drawing only
_THREADED = {f"{k}-threaded": k for k in ("rmc", "imc")}  # straight runs, threaded couplings
SNAP_MM = 1.0  # points this close are the same point, heights this close the same level
_EPS = SNAP_MM
BEND_MULTIPLIER = 1.0  # a sweep's centerline radius as a multiple of the tray's width
BEND_MULTIPLIER_SOURCE = ("A sweep's centerline radius of 1 x the tray's width, as a cable tray "
                          "type's bend radius multiplier in Revit draws it by default; used "
                          "only when neither the pathway, its product nor data/bend_radius.toml "
                          "gives a radius (needs validation, pending)")  # fmt: skip


class ComponentError(ICTDesignError):
    """A pathway product or carrier that the catalogs do not have."""


@dataclass(frozen=True, slots=True)
class Product:
    """A pathway product: its catalog and slug (``generic:ladder-12x4``), carrier, inside
    width and depth, the support span it is installed at, and its source. For conduit,
    ``conduit`` and ``size`` name a ``pathways.conduit`` type and metric designator."""

    catalog: str
    slug: str
    carrier: str
    width_mm: float
    depth_mm: float
    span_m: float
    source: str
    conduit: str = ""
    size: int = 0
    spacing_m: float | None = None  # J-hooks: the distance between hooks
    material: str = ""  # a key of MATERIALS; "" for the carrier's usual one
    radius_mm: float | None = None  # its fittings' inside radius; None for the carrier's usual
    section_m: float | None = None  # the stock length its straight sections come in
    kg_per_m: float | None = None  # all it weighs, where nothing is laid in it: a busway
    ventilated: bool = False  # a channel whose bottom has openings

    @property
    def name(self) -> str:
        return f"{self.catalog}:{self.slug}"

    @property
    def outer_mm(self) -> float:
        """The width it takes in the room: a conduit's outside diameter, from
        ``data/conduit_dimensions.toml`` (or, for one with no product, its inside plus a
        nominal wall), else its width."""
        if self.carrier != "conduit":
            return self.width_mm
        if self.conduit:
            return _conduit_od_mm(self.conduit, self.size)[0]
        return self.width_mm + 2 * _CONDUIT_WALL_MM


@dataclass(frozen=True, slots=True)
class Material:
    """What a carrier is made of and how it is finished: a ``label`` for notes and legends,
    and the ``color`` a plan draws it in (not a standard color: only to tell them apart)."""

    label: str
    color: str


MATERIALS = {
    "pregalvanized-steel": Material("Pre-galvanized steel", "#a9b0b8"),
    "hot-dip-galvanized-steel": Material("Hot-dip galvanized steel", "#7f8790"),
    "electro-zinc-steel": Material("Electro-zinc plated steel wire", "#b9bdc4"),
    "aluminum": Material("Aluminum", "#cfd6de"),
    "stainless-steel": Material("Stainless steel", "#9aa4ae"),
    "fiberglass": Material("Fiberglass (FRP)", "#d8a83a"),
    "painted-steel": Material("Painted steel", "#5d6670"),
    "black-steel": Material("Black powder-coated steel", "#3a3f45"),
    "yellow-plastic": Material("Yellow plastic (ABS or PVC)", "#f2c230"),
    "black-plastic": Material("Black plastic (ABS or PVC)", "#2f3338"),
    "pvc": Material("PVC", "#8d949b"),
}
# The finish a carrier is usually bought in, when neither the pathway nor its product names one:
# aluminum, or black for basket and runway (the design convention ``tray-finish``).
_USUAL_MATERIAL = {"ladder": "aluminum", "ventilated": "aluminum", "solid": "aluminum",
                  "channel": "aluminum", "basket": "black-steel", "runway": "black-steel",
                  "wireway": "painted-steel", "raceway": "yellow-plastic"}  # fmt: skip


def material_of(prod: Product) -> Material:
    """A product's material: its own, else the usual one for its carrier (aluminum or black for
    tray, pre-galvanized steel for the rest)."""
    return MATERIALS[material_key(prod)]


def material_key(prod: Product) -> str:
    """The key in ``MATERIALS`` of what a product is made of."""
    if prod.conduit.startswith("pvc") or prod.conduit == "ent":
        return "pvc"
    return prod.material or _USUAL_MATERIAL.get(prod.carrier, "pregalvanized-steel")


@cache
def _fitting_rows() -> dict[str, dict]:
    return {c: r for r in data.rows("bend_radius", "fitting") for c in r["carriers"]}


def fitting_radius(carrier: str, prod: Product | None = None) -> tuple[float | None, str]:
    """The inside radius in mm of a carrier's bends and tees, or of a waterfall
    (``"waterfall"``), with its source: the product's own, else the usual one in
    ``data/bend_radius.toml`` (0 for a square junction, as on cable runway), else None when
    nothing is known (wire basket, bent in the field)."""
    if prod is not None and prod.radius_mm is not None:
        return prod.radius_mm, f"the product {prod.name}"
    row = _fitting_rows().get(carrier)
    if row is None:
        return None, ""
    if row.get("square"):
        return 0.0, row["source"]
    radius = data.value(row, "radius", data.LENGTH_MM)
    return (None if radius is None else _r(radius)), row["source"]


def sweep_radius(w: Pathway, carrier: str | None = None, prod: Product | None = None,
                 at: tuple[float, float] | None = None) -> tuple[float, str]:  # fmt: skip
    """The inside radius in mm that a pathway's bends, tees and crosses sweep round, with its
    source: the pathway's own ``bend_radius_mm`` (set it from the cables' bend rules with
    ``pathways.routing.fit_bends``), else ``fitting_radius`` for its product or carrier, else
    a centerline radius of ``BEND_MULTIPLIER`` times its width, as Revit draws a cable tray.
    A conduit bends at the radius of its elbow (``conduit_parts.elbow``), wide enough for telecom
    cables; one with no product, and J-hooks, have no swept fittings: 0. A pathway with
    ``corner_radii_mm`` has one for each turn: the one ``at`` that point, or the tightest when no
    point is given. At a point where it doesn't turn, such as a change of level, those don't count.

    >>> from ictdesign.spaces.floor import Pathway
    >>> sweep_radius(Pathway("A", ((0, 0), (1000, 0)), 304.8))[0]
    304.8
    >>> sweep_radius(Pathway("B", ((0, 0), (1000, 0)), 304.8, carrier="basket"))[0]
    152.4
    >>> sweep_radius(Pathway("C", ((0, 0), (1000, 0)), 304.8, bend_radius_mm=600))
    (600, 'the pathway C')
    >>> round(sweep_radius(Pathway("D", ((0, 0), (1000, 0)), product="conduit:emt-103"))[0])
    1162
    """
    if carrier is None or prod is None:
        carrier, prod = carrier_of(w)
    if carrier == "jhook" or (carrier == "conduit" and not prod.conduit):
        return 0.0, ""
    if w.corner_radii_mm:
        turns = zip(w.points[1:-1], w.corner_radii_mm, strict=True)
        here = [r for p, r in turns if at is not None and math.dist(p, at) <= SNAP_MM]
        if here or at is None:
            return min(here or w.corner_radii_mm), f"the pathway {w.name}"
    if w.bend_radius_mm is not None:
        return w.bend_radius_mm, f"the pathway {w.name}"
    if carrier == "conduit":
        from .conduit_parts import elbow

        e = elbow(prod, w.service)
        return e.radius_mm - prod.outer_mm / 2, e.source
    radius, source = fitting_radius(carrier, prod)
    if radius is not None:
        return radius, source
    return (BEND_MULTIPLIER - 0.5) * prod.outer_mm, BEND_MULTIPLIER_SOURCE


@cache
@read_only
def accessories() -> dict[str, dict]:
    """What can be fitted to a tray (``Pathway.fitted``), by slug, from
    ``data/tray_accessories.toml``: its ``label``, where it goes (``on``) and the carriers it is
    made for, each with a ``source``.

    >>> sorted(accessories())  # doctest: +NORMALIZE_WHITESPACE
    ['bend-segments', 'blind-end', 'bottom-drop-out', 'box-connector', 'cover', 'cover-flanged',
     'cover-ventilated', 'crossover-bridge', 'cut-in-tee', 'divider', 'downspout', 'end-elbow',
     'hinged-splice', 'island-tee', 'side-downspout-12', 'side-downspout-24', 'side-exit-12',
     'side-exit-2', 'side-exit-2-low', 'side-exit-4', 'side-panels', 'solid-bottom',
     'trumpet-flare']
    """
    return data.by_slug("tray_accessories", "accessory")


def _exit(w: Pathway, carrier: str, prod: Product) -> tuple[str, ...]:
    """The exit cords leave a fiber raceway by: the one fitted to it, else the smallest made for
    its size (``pathways.raceways.usual_exit``)."""
    if carrier != "raceway":
        return ()
    from .raceways import usual_exit

    return next(((a,) for a in w.fitted if accessories()[a]["on"] == "drops"),
                (usual_exit(prod.width_mm, prod.depth_mm),))  # fmt: skip


FLARES = ("trumpet-flare", "end-elbow")  # what cords leave a raceway's end over
BOX_CONNECTOR = "box-connector"  # what an end against a cabinet takes
END_PIECES = ("blind-end", *FLARES, BOX_CONNECTOR)
BOX_RIM_MM = 25.0  # how far a box connector's frame stands out past the tray, for drawing


def _end_piece(w: Pathway) -> str:
    """What is fitted to the ends of ``w`` that cords leave over: a flare, or an elbow down."""
    return next((a for a in w.fitted if a in FLARES), "")


def _exit_width_mm(fitted: tuple[str, ...], usual_mm: float, prod: Product) -> float:
    if not fitted:
        return usual_mm
    from .raceways import opening_mm

    return _r(opening_mm(fitted[0], prod.width_mm, prod.depth_mm)[0])


BRIDGE = "crossover-bridge"


def _with_bridge(c: Component) -> Component:
    """A level tee or cross with a crossover bridge on it, in place of any cover."""
    if c.kind not in ("tee", "cross") or c.carrier not in accessories()[BRIDGE]["carriers"]:
        return c
    others = (a for a in c.fitted if accessories()[a]["on"] != "top")
    return replace(c, fitted=(*others, BRIDGE))


ALONG = ("top", "bottom", "sides", "middle")  # where an accessory runs along the whole tray
COVER_FLANGED = "cover-flanged"
BEND_SEGMENTS = "bend-segments"


def segment_count(c: Component) -> int:
    """How many straight segments a vertical bend made of them takes: as few as turn no more than
    ``segment_deg`` each (``data/tray_accessories.toml``)."""
    each = accessories()[BEND_SEGMENTS]["segment_deg"]
    return max(1, math.ceil((90.0 if c.angle_deg is None else c.angle_deg) / each - _EPS / each))


def _fitted(w: Pathway, carrier: str) -> tuple[str, ...]:
    """What is fitted to a pathway, with its divider."""
    known = accessories()
    for slug in w.fitted:
        if slug not in known:
            raise ComponentError(f"{w.name}: “{slug}” is not an accessory; use some of "
                                 f"{', '.join(known)}.")  # fmt: skip
        if carrier not in known[slug]["carriers"]:
            raise ComponentError(f"{w.name}: {known[slug]['label'].lower()} is not made for "
                                 f"{carrier}.")  # fmt: skip
    return w.fitted + (("divider",) if w.divider and "divider" not in w.fitted else ())


@cache
@read_only
def fitting_kinds() -> dict[str, dict]:
    """Every kind of fitting and accessory a pathway is cut into, by its slug (the ``kind`` of
    a ``Component``), from ``data/tray_fittings.toml``: its ``label``, the ``plane`` it turns
    in, how many ``arms`` it joins, the angles makers offer, its IFC predefined type and the
    carriers it applies to, each with a ``source``.

    >>> fitting_kinds()["vertical-outside-bend"]["label"]
    'Vertical outside bend'
    """
    return data.by_slug("tray_fittings", "kind")


def _section_rows() -> dict[str, dict]:
    return {c: r for r in data.rows("tray_sections", "section") for c in r["carriers"]}


def section_length(w: Pathway, carrier: str | None = None,
                   prod: Product | None = None) -> tuple[float | None, str]:  # fmt: skip
    """The stock length in mm a pathway's straight runs are cut into, with its source: the
    pathway's own ``section_mm``, else its product's, else the usual one for its carrier in
    ``data/tray_sections.toml``; None (one piece between fittings) for J-hooks, for flexible
    conduit, which comes in coils, and for a conduit with no product.

    >>> from ictdesign.spaces.floor import Pathway
    >>> section_length(Pathway("A", ((0, 0), (1000, 0)), 304.8))[0]
    3657.6
    """
    if carrier is None or prod is None:
        carrier, prod = carrier_of(w)
    if carrier == "jhook" or (carrier == "conduit" and not prod.conduit):
        return None, ""
    if w.section_mm is not None:
        return w.section_mm, f"the pathway {w.name}"
    return stock_length(carrier, prod)


def stock_length(carrier: str, prod: Product) -> tuple[float | None, str]:
    """The length in mm a product's straight sections come in, with its source, or else the
    usual one for its carrier; None for flexible conduit."""
    if prod.section_m is not None:
        return prod.section_m * 1000, f"the product {prod.name}"
    if prod.conduit:
        from .conduit import FLEXIBLE

        if prod.conduit in FLEXIBLE:
            return None, ""
    row = _section_rows().get(carrier)
    if row is None:
        return None, ""
    length = data.value(row, "length", data.LENGTH_MM)
    return (None if length is None else _r(length)), row["source"]


@cache
@read_only
def products() -> dict[str, Product]:
    """Every product of every catalog in ``data/pathway_components.toml``, by name.

    >>> print(" ".join(products()))  # doctest: +NORMALIZE_WHITESPACE
    generic:ladder-6x4 generic:ladder-12x4 generic:ladder-18x4 generic:ladder-24x4
    generic:ladder-30x4 generic:ladder-36x6 generic:ventilated-12x4 generic:ventilated-24x4
    generic:solid-12x4 generic:solid-24x4 generic:channel-4x2
    generic:channel-4x2-ventilated generic:basket-12x4 generic:basket-18x4
    generic:basket-24x4 generic:runway-12 generic:runway-18
    generic:runway-24 generic:wireway-4x4 generic:wireway-6x6 generic:wireway-8x8
    generic:jhook-3-4 generic:jhook-1 generic:jhook-1-5-16 generic:raceway-2x2
    generic:raceway-6x2 generic:raceway-4x4 generic:raceway-6x4 generic:raceway-12x4
    generic:raceway-24x4 generic:jhook-2 generic:jhook-3 generic:jhook-4 generic:u-hook-8
    generic:u-hook-12 generic:double-jhook-7 generic:sling-6x4 generic:sling-6x4-pedestal
    generic:loop-2 generic:loop-2-1-2 generic:loop-5 generic:bridle-ring-1-1-4
    generic:bridle-ring-2
    """
    out: dict[str, Product] = {}
    for catalog, table in data.load("pathway_components").items():
        for i, r in enumerate(table.get("products", []), 1):
            if not str(r.get("source", "")).strip():
                raise data.DataError(f"pathway_components.toml: {catalog} row {i} has no source.")
            if r["carrier"] not in CARRIERS:
                raise data.DataError(f"pathway_components.toml: {r['slug']}: unknown carrier.")
            spacing = r.get("spacing_ft")
            if r.get("material", "") and r["material"] not in MATERIALS:
                raise data.DataError(f"pathway_components.toml: {r['slug']}: unknown material.")
            p = Product(catalog, r["slug"], r["carrier"], round(in_to_mm(r["width_in"]), 3),
                        round(in_to_mm(r["depth_in"]), 3), round(ft_to_m(r["span_ft"]), 4),
                        r["source"],
                        spacing_m=round(ft_to_m(spacing), 4) if spacing else None,
                        material=r.get("material", ""),
                        radius_mm=data.value(r, "radius", data.LENGTH_MM),
                        section_m=(round(ft_to_m(r["section_ft"]), 4) if r.get("section_ft")
                                   else None),
                        ventilated=r.get("ventilated", False))  # fmt: skip
            out[p.name] = p
    return out


def _by_size(table: str, kind: str, size: int, *fields: str) -> tuple[str, float, str]:
    """The value of the first of ``fields`` that ``data/conduit_dimensions.toml`` gives in
    ``table`` for a conduit type and metric designator: (field, value, source)."""
    for row in data.rows("conduit_dimensions", table):
        if kind in row["types"] and size in row["metric"]:
            name = next(f for f in fields if f in row)
            return name, row[name][row["metric"].index(size)], row["source"]
    raise data.DataError(f"conduit_dimensions.toml: no [[{table}]] row for {kind} {size}.")


@cache
def _conduit_od_mm(kind: str, size: int) -> tuple[float, str]:
    _, od_in, source = _by_size("outside", kind, size, "od_in")
    return round(in_to_mm(od_in), 3), source


@cache
def _conduit_span_m(kind: str, size: int) -> tuple[float, str]:
    unit, span, source = _by_size("support", kind, size, "spans_m", "spans_ft")
    return (round(ft_to_m(span), 4) if unit == "spans_ft" else float(span)), source


def _conduit(slug: str) -> Product:
    from .conduit import CONDUIT_TYPES

    spec, _, size = slug.rpartition("-")
    kind = _THREADED.get(spec, spec)
    ct = CONDUIT_TYPES.get(kind)
    if ct is None or not size.isdigit() or int(size) not in ct.areas_mm2:
        raise ComponentError(f"“conduit:{slug}” is not a conduit type and metric designator "
                             f"such as conduit:emt-27.")  # fmt: skip
    span_m, span_source = _conduit_span_m(spec, int(size))
    bore = math.sqrt(4 * ct.areas_mm2[int(size)] / math.pi)
    return Product("conduit", slug, "conduit", round(bore, 1), round(bore, 1), span_m,
                   f"{ct.label}, NEC Chapter 9 Table 4 inside area ({ct.reference}); outside "
                   f"diameter: {_conduit_od_mm(kind, int(size))[1]}; support spacing: "
                   f"{span_source}", kind, int(size))  # fmt: skip


def _busway(slug: str) -> Product:
    track = data.by_slug("busway", "busway")
    if slug not in track:
        raise ComponentError(f"“busway:{slug}” is not in data/busway.toml; there are: "
                             f"{', '.join(track)}.")  # fmt: skip
    row, held = track[slug], data.by_slug("busway", "support")["track"]
    kg_per_m = round(data.required(row, "weight", data.WEIGHT_KG_PER_M), 2)
    return Product("busway", slug, "wireway",
                   round(data.required(row, "width", data.LENGTH_MM), 1),
                   round(data.required(row, "height", data.LENGTH_MM), 1),
                   round(in_to_mm(held["span_in"]) / 1000, 4),
                   f"{row['source']}; supports: {held['source']}",
                   section_m=round(ft_to_m(held["section_ft"]), 4),
                   kg_per_m=kg_per_m)  # fmt: skip


def _service(table: str, slug: str) -> Product:
    """A pipe or a DC busbar of ``data/row_services.toml``, with all it weighs."""
    from .services import RowService, ServiceError, run_of

    kind = "dc-busbar" if table == "busbar" else "coolant-supply"
    try:
        r = run_of(slug, RowService(kind, 0, 0, slug), ((0, 0), (1, 0)))
    except ServiceError as e:
        raise ComponentError(str(e)) from None
    row = data.by_slug("row_services", table)[slug]
    return Product(table, slug, "wireway", r.width_mm, r.height_mm,
                   round(ft_to_m(row["span_ft"]), 4), row["source"],
                   kg_per_m=r.kg_per_m)  # fmt: skip


def product(name: str) -> Product:
    """A product by its name: ``generic:ladder-12x4``, ``conduit:emt-27`` for conduit,
    ``busway:track-1000a`` for a busway of ``data/busway.toml``, or ``pipe:dn100`` and
    ``busbar:dc-busbar`` for what else runs over a row (``pathways.services``).

    A conduit's bore comes from its type's NEC Table 4 area, and its outside diameter and the
    distance between its supports from ``data/conduit_dimensions.toml``. PVC needs supports
    closer together than metal. ``conduit:rmc-threaded-53`` is rigid conduit (and
    ``imc-threaded`` intermediate) with threaded couplings, whose straight runs may go farther
    between supports.

    >>> for name in ("conduit:emt-103", "conduit:pvc80-103", "conduit:rmc-threaded-103"):
    ...     p = product(name)
    ...     print(p.slug, p.width_mm, p.outer_mm, p.span_m)
    emt-103 110.1 114.3 3.0
    pvc80-103 96.2 114.3 2.1336
    rmc-threaded-103 102.9 114.3 6.096

    A busway is a closed housing, a ``wireway`` for its carrier, that knows its own weight:

    >>> p = product("busway:track-1000a")
    >>> p.carrier, p.width_mm, p.depth_mm, p.kg_per_m, p.span_m
    ('wireway', 103.9, 231.9, 27.71, 1.524)

    Parameters
    ----------
    name
        The product's name.

    Returns
    -------
    Product
        The product.
    """
    catalog, _, slug = name.partition(":")
    if catalog == "conduit":
        return _conduit(slug)
    if catalog == "busway":
        return _busway(slug)
    if catalog in ("pipe", "busbar"):
        return _service(catalog, slug)
    found = products().get(name)
    if found is None:
        known = ", ".join(sorted(products()))
        raise ComponentError(f"“{name}” is not a pathway product; the catalogs have {known}.")
    return found


def _generic(w: Pathway, carrier: str) -> Product:
    """A product for a pathway with a carrier but no product: its own width and depth."""
    span = {
        "basket": 1.524,
        "runway": 1.524,
        "wireway": 1.524,
        "raceway": 1.524,
        "jhook": 1.2192,
        "conduit": _CONDUIT_SPAN_M,
        "channel": 2.4384,
    }.get(carrier, ft_to_m(12.0))
    spacing = span if carrier == "jhook" else None
    return Product("pathway", w.name, carrier, w.width_mm, w.depth_mm, span,
                   "the pathway's own width and depth; spans as the generic catalog's",
                   spacing_m=spacing)  # fmt: skip


def carrier_of(w: Pathway) -> tuple[str, Product]:
    """A pathway's carrier and product: its ``product``'s, else its ``carrier`` at its own size
    (``ladder`` when it names neither).

    Parameters
    ----------
    w
        The pathway.

    Returns
    -------
    tuple[str, Product]
        (carrier, product).
    """
    if w.product:
        p = product(w.product)
        if w.carrier and w.carrier != p.carrier:
            raise ComponentError(f"{w.name}: carrier {w.carrier} differs from its product's "
                                 f"({p.carrier}).")  # fmt: skip
        return p.carrier, _finished(w, p)
    carrier = w.carrier or "ladder"
    if carrier not in CARRIERS:
        raise ComponentError(f"{w.name}: “{carrier}” is not a carrier; use one of "
                             f"{', '.join(CARRIERS)}.")  # fmt: skip
    return carrier, _finished(w, _generic(w, carrier))


def _finished(w: Pathway, prod: Product) -> Product:
    """The product in the finish the pathway asks for."""
    if not w.finish:
        return prod
    if w.finish not in MATERIALS:
        raise ComponentError(f"{w.name}: “{w.finish}” is not a finish; use one of "
                             f"{', '.join(MATERIALS)}.")  # fmt: skip
    return replace(prod, material=w.finish)


@dataclass(frozen=True, slots=True)
class Component:
    """One installed piece of a pathway. ``points`` are (x, y, z) in plan coordinates with z
    above the finished floor: a segment's two ends on its centerline at the underside, a
    fitting's or support's center, a support's top and bottom. ``arms`` are the plan
    directions of the runs that meet at a fitting; ``angle_deg`` is a bend's turn. A fitting
    sweeps round at ``radius_mm`` on the inside and reaches ``reach_mm`` from its center along
    each arm, where the runs' segments start. A vertical fitting's ``vertical`` is the way its
    vertical arm goes (``up`` or ``down``), sloping on past its center where ``angle_deg`` is
    less than 90 (``slope``); a riser's points are its two ends on its centerline."""

    key: str
    kind: str  # segment, a fitting kind (data/tray_fittings.toml), riser, support, jhook
    pathway: str
    carrier: str
    product: Product
    points: tuple[Point3, ...]
    width_mm: float
    depth_mm: float
    service: str = "telecom"
    arms: tuple[tuple[float, float], ...] = ()
    angle_deg: float | None = None
    mount: str = ""  # supports: trapeze or stand; waterfall: the rack it serves
    pathways: tuple[str, ...] = field(default=())  # every pathway a fitting joins
    radius_mm: float | None = None  # a fitting's inside radius (0 for square); None otherwise
    reach_mm: float = 0.0  # a fitting's length from its center to the end of each arm
    arm_widths_mm: tuple[float, ...] = ()  # a fitting's width at each arm's mouth, as arms
    # its depth there too, where a raceway's size changes
    arm_depths_mm: tuple[float, ...] = field(default=(), kw_only=True)
    arm_reaches_mm: tuple[float, ...] = field(
        default=(), kw_only=True
    )  # each arm's own reach, where they differ
    # how far each arm's mouth lies off the centerline, along (-y, x) of the first arm, for an
    # adapter that keeps one side in line or takes two raceways side by side
    arm_offsets_mm: tuple[float, ...] = field(default=(), kw_only=True)
    vertical: str = ""  # a vertical fitting's vertical arm: up or down
    fitted: tuple[str, ...] = ()  # what is fitted to it (``accessories``): a cover, a divider
    spools: tuple[Point3, ...] = ()  # a raceway's slack section: the foot of each spool in it
    tubes: tuple[tuple[Point3, ...], ...] = ()  # a raceway's exit: each tube from it to its rack

    @property
    def length_mm(self) -> float:
        """A segment's or riser's length; 0 for other pieces."""
        if self.kind not in ("segment", "riser"):
            return 0.0
        (x0, y0, z0), (x1, y1, z1) = self.points[:2]
        return math.hypot(x1 - x0, y1 - y0, z1 - z0)

    @property
    def branch_deg(self) -> float | None:
        """The angle a level tee's branch makes with the run that goes straight through it, from the
        nearer of its two ways: 90, or 45 for a wye. None for any other piece."""
        found = self._branch()
        return None if found is None else round(found[0], 3)

    @property
    def branch_hand(self) -> str:
        """The side a wye's branch leaves on, ``left`` or ``right``, looking along its run the way
        the branch goes on; empty for any other piece."""
        found = self._branch()
        return "" if found is None or abs(found[0] - 90) < 1 else found[1]

    def _branch(self) -> tuple[float, str] | None:
        if self.kind != "tee" or len(self.arms) != 3:
            return None
        for i, (bx, by) in enumerate(self.arms):
            (ux, uy), (vx, vy) = (a for j, a in enumerate(self.arms) if j != i)
            if ux * vx + uy * vy > math.cos(math.radians(179)):
                continue
            along = ux * bx + uy * by
            fx, fy = (ux, uy) if along >= 0 else (vx, vy)
            side = fx * by - fy * bx  # plan y runs south, so more than 0 is to the right
            return math.degrees(math.acos(min(1.0, abs(along)))), "right" if side > 0 else "left"
        return None

    def reach_along(self, arm: tuple[float, float]) -> float:
        """How far the fitting reaches along one of its arms: ``reach_mm`` unless that arm has its
        own, as a raceway tee's with a smaller branch do."""
        return next((mm for u, mm in zip(self.arms, self.arm_reaches_mm, strict=False)
                     if coincident(u, arm)), self.reach_mm)  # fmt: skip

    def mouths(self) -> tuple[tuple[float, float], ...]:
        """Where each arm ends in plan, in the order of ``arms``."""
        (x, y), (ux, uy) = self.points[0][:2], self.arms[0]
        offs = self.arm_offsets_mm or (0.0,) * len(self.arms)
        return tuple((x + vx * r - uy * off, y + vy * r + ux * off)
                     for (vx, vy), r, off in zip(self.arms, map(self.reach_along, self.arms), offs,
                                                 strict=True))  # fmt: skip

    @property
    def sloped(self) -> bool:
        """Whether this is part of an offset: a vertical bend of less than 90 degrees, or the
        sloping riser between two of them."""
        return ((bool(self.vertical) or self.kind == "riser") and self.angle_deg is not None
                and not close(self.angle_deg, 90.0))  # fmt: skip

    @property
    def slope(self) -> Point3:
        """The way a vertical fitting's vertical arm points, as a unit vector (x, y, z): straight
        up or down for a 90 degree bend or a tee, sloping on past the fitting for a 30, 45 or
        60 degree bend. (0, 0, 0) for other pieces."""
        if not self.vertical:
            return (0.0, 0.0, 0.0)
        z = 1.0 if self.vertical == "up" else -1.0
        if not self.sloped:
            return (0.0, 0.0, z)
        ux, uy = self.arms[0]
        turn = math.radians(self.angle_deg or 0.0)
        return (-ux * math.cos(turn), -uy * math.cos(turn), z * math.sin(turn))

    @property
    def mouth(self) -> Point3:
        """Where a vertical fitting's vertical arm ends, on its centerline, and its riser
        begins; the fitting's own point for other pieces."""
        x, y, z = self.points[0]
        if not self.vertical:
            return (x, y, z)
        dx, dy, dz = self.slope
        return _pt(x + dx * self.reach_mm, y + dy * self.reach_mm,
                   z + self.depth_mm / 2 + dz * self.reach_mm)  # fmt: skip


# --- geometry ---------------------------------------------------------------------------------


def _unit(a, b) -> tuple[float, float]:
    d = math.hypot(b[0] - a[0], b[1] - a[1])
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d) if d else (0.0, 0.0)


def along(
    a: tuple[float, float], b: tuple[float, float], p: tuple[float, float], *, bounded: bool = True
) -> float | None:
    """How far, in mm, plan point ``p`` lies along the straight run ``a`` to ``b``.

    None when ``p`` is off the run (more than ``SNAP_MM`` from its line, or, when ``bounded``,
    past either end).

    Parameters
    ----------
    a
        The run's start.
    b
        The run's end.
    p
        The point.

    Returns
    -------
    float | None
        The distance, in mm, or None.

    Examples
    --------
    >>> along((0, 0), (1000, 0), (250, 0))
    250.0
    >>> along((0, 0), (1000, 0), (250, 40)) is None
    True
    """
    ux, uy = _unit(a, b)
    t = (p[0] - a[0]) * ux + (p[1] - a[1]) * uy
    off = abs(-(p[0] - a[0]) * uy + (p[1] - a[1]) * ux)
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if off > _EPS or (bounded and not -_EPS <= t <= length + _EPS):
        return None
    return t


def _foot(p, a, b) -> tuple[float, float]:
    """The point of the segment from ``a`` to ``b`` nearest ``p``."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n2 = dx * dx + dy * dy
    t = 0.0 if not n2 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n2))
    return a[0] + t * dx, a[1] + t * dy


def _crossing(a, b, c, d):
    """Where runs a→b and c→d cross, strictly inside both, else None."""
    r = (b[0] - a[0], b[1] - a[1])
    s = (d[0] - c[0], d[1] - c[1])
    den = r[0] * s[1] - r[1] * s[0]
    if abs(den) < 1e-9:
        return None
    t = ((c[0] - a[0]) * s[1] - (c[1] - a[1]) * s[0]) / den
    u = ((c[0] - a[0]) * r[1] - (c[1] - a[1]) * r[0]) / den
    la, lc = math.hypot(*r), math.hypot(*s)
    if _EPS < t * la < la - _EPS and _EPS < u * lc < lc - _EPS:
        return a[0] + t * r[0], a[1] + t * r[1]
    return None


def _r(v: float) -> float:
    return round(v, 3) + 0.0


def _pt(x: float, y: float, z: float) -> Point3:
    return _r(x), _r(y), _r(z)


# --- the network of runs ------------------------------------------------------------------------


@dataclass
class _Node:
    point: tuple[float, float]
    z: float
    service: str
    names: list[str] = field(default_factory=list)  # "Ladder A:v1", "Ladder B:r2"
    arms: list[tuple[float, float]] = field(default_factory=list)
    widths: list[float] = field(default_factory=list)
    depths: list[float] = field(default_factory=list)
    pathways: list[str] = field(default_factory=list)
    carriers: list[tuple[str, Product]] = field(default_factory=list)
    arm_pathways: list[str] = field(default_factory=list)  # the pathway of each arm, as arms
    cut_in: bool = False  # a tee whose branch is cut into the side of a run that goes through

    def pathways_of(self) -> list[str]:
        return self.arm_pathways

    def add(self, name: str, arm, w: Pathway, cp: tuple[str, Product]) -> None:
        if name not in self.names:
            self.names.append(name)
        self.arm_pathways.append(w.name)
        self.arms.append(arm)
        self.widths.append(cp[1].outer_mm)
        self.depths.append(cp[1].depth_mm)
        if w.name not in self.pathways:
            self.pathways.append(w.name)
        self.carriers.append(cp)

    @property
    def half(self) -> float:
        return max(self.widths) / 2

    def raceways(self) -> tuple[list[tuple[float, float]], Junction] | None:
        """Where only fiber raceways of sizes makers sell meet: the arms, and the fitting and
        adapters that are made for them (``pathways.raceway_parts``). None anywhere else."""
        if any(carrier != "raceway" for carrier, _ in self.carriers):
            return None
        from .raceway_parts import junction, size_slug

        arms = _distinct(self.arms)
        largest = [max((p for a, (_, p) in zip(self.arms, self.carriers, strict=True)
                        if coincident(a, u)), key=lambda p: p.width_mm * p.depth_mm)
                   for u in arms]  # fmt: skip
        sizes = [size_slug(p.width_mm, p.depth_mm) for p in largest]
        found = junction(self.kind()[0], arms, sizes, cut_in=self.cut_in) if all(sizes) else None
        return None if found is None else (arms, found)

    def reduced(self) -> bool:
        """A bend whose two runs differ in width: NEMA VE 1 makes no reducing elbow, so it is
        a bend at the narrower width and a straight reducer on the wider run."""
        return self.kind()[0] == "bend" and len({round(w, 1) for w in self.widths}) > 1

    def kind(self) -> tuple[str, float | None]:
        arms = _distinct(self.arms)
        if len(arms) >= 4:
            return "cross", None
        if len(arms) == 3:
            return "tee", None
        if len(arms) == 2:
            (ax, ay), (bx, by) = arms
            turn = 180 - math.degrees(math.acos(max(-1.0, min(1.0, ax * bx + ay * by))))
            if turn < 1:
                widths = {round(w, 1) for w in self.widths}
                return ("reducer" if len(widths) > 1 else "connector"), None
            return "bend", round(turn, 3)
        return "", None


def _distinct(arms):
    out = []
    for a in arms:
        if not any(abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) < 1e-6 for b in out):
            out.append(a)
    return out


def joins(service: str) -> str:
    """The service a pathway's fittings join it by: its own, except that a ``shared`` pathway
    (telecom beside power, as ``routing.rules`` reads it) joins telecom pathways, as a tray
    with a divider is joined to the telecom trays it meets."""
    return "telecom" if service == "shared" else service


def _nodes(layout: Layout, carriers) -> dict[tuple, _Node]:
    """Every point where runs meet: turns, ends that touch, tees and crossings."""
    nodes: dict[tuple, _Node] = {}
    ways = [w for w in layout.pathways if carriers[w.name][0] != "jhook"]

    def node(p, w: Pathway) -> _Node:
        k = (round(p[0]), round(p[1]), round(w.elevation_mm), joins(w.service))
        for key, n in nodes.items():
            if (key[3] == joins(w.service) and abs(key[2] - w.elevation_mm) <= _EPS
                    and math.hypot(n.point[0] - p[0], n.point[1] - p[1]) <= _EPS):  # fmt: skip
                return n
        nodes[k] = _Node((float(p[0]), float(p[1])), w.elevation_mm, joins(w.service))
        return nodes[k]

    for w in ways:  # turns of a pathway
        pts = w.points
        for i in range(1, len(pts) - 1):
            n = node(pts[i], w)
            n.add(f"{w.name}:v{i}", _unit(pts[i], pts[i - 1]), w, carriers[w.name])
            n.add(f"{w.name}:v{i}", _unit(pts[i], pts[i + 1]), w, carriers[w.name])
    for w in ways:  # ends that meet another pathway's run or end at the same level
        for v, end, nxt in ((0, w.points[0], w.points[1]), (len(w.points) - 1, w.points[-1],
                                                             w.points[-2])):  # fmt: skip
            for o in ways:
                if (
                    o is w
                    or joins(o.service) != joins(w.service)
                    or abs(o.elevation_mm - w.elevation_mm) > _EPS
                ):
                    continue
                for r, (a, b) in enumerate(pairwise(o.points), 1):
                    t = along(a, b, end)
                    if t is None:
                        continue
                    n = node(end, w)
                    n.add(f"{w.name}:v{v}", _unit(end, nxt), w, carriers[w.name])
                    length = math.hypot(b[0] - a[0], b[1] - a[1])
                    if t > _EPS:
                        n.add(_run_name(o, r, a, b, t), _unit(end, a), o, carriers[o.name])
                    if t < length - _EPS:
                        n.add(_run_name(o, r, a, b, t), _unit(end, b), o, carriers[o.name])
                    break
    for i, w in enumerate(ways):  # crossings at the same level
        for o in ways[i + 1 :]:
            if joins(o.service) != joins(w.service) or abs(o.elevation_mm - w.elevation_mm) > _EPS:
                continue
            for r, (a, b) in enumerate(pairwise(w.points), 1):
                for s, (c, d) in enumerate(pairwise(o.points), 1):
                    x = _crossing(a, b, c, d)
                    if x is None:
                        continue
                    n = node(x, w)
                    for name, way, (p, q) in ((f"{w.name}:r{r}", w, (a, b)),
                                              (f"{o.name}:r{s}", o, (c, d))):  # fmt: skip
                        n.add(name, _unit(x, p), way, carriers[way.name])
                        n.add(name, _unit(x, q), way, carriers[way.name])
    return {k: n for k, n in nodes.items() if n.kind()[0]}


VERTICAL_KINDS = ("vertical-outside-bend", "vertical-inside-bend", "vertical-tee")
_NO_VERTICAL = ("jhook",)


@dataclass
class _Link:
    """Where a pathway's end lies over or under another pathway of the same service and kind
    at another elevation, so a riser joins them: ``ends`` is the pathway whose end it is,
    ``other`` the other one, ``arms`` each one's plan directions away from the point."""

    base: str
    point: tuple[float, float]
    ends: Pathway
    other: Pathway
    arms: dict[str, tuple[tuple[float, float], ...]]

    @property
    def in_line(self) -> bool:
        """Whether both pathways end here and run straight on from one to the other."""
        a, b = self.arms[self.ends.name], self.arms[self.other.name]
        return len(a) == len(b) == 1 and _same_way(a[0], (-b[0][0], -b[0][1]))

    @property
    def asked_deg(self) -> float | None:
        """The slope asked for between the levels: the gentler of the two pathways', and None
        where neither asks for one or they are not in line."""
        asked = [w.climb_deg for w in (self.ends, self.other) if w.climb_deg is not None]
        return min(asked) if asked and self.in_line else None


def _links(layout: Layout, carriers) -> list[_Link]:
    """Every vertical link: a pathway's end over or under another pathway's run or end, the
    nearest one in elevation, that no pathway at its own level meets there. A conduit joins only
    another conduit, end to end."""
    ways = [w for w in layout.pathways if carriers[w.name][0] not in _NO_VERTICAL
            and (carriers[w.name][0] != "conduit" or carriers[w.name][1].conduit)]  # fmt: skip
    out: dict[str, _Link] = {}
    for w in ways:
        for v, end, prev in ((0, w.points[0], w.points[1]),
                             (len(w.points) - 1, w.points[-1], w.points[-2])):  # fmt: skip
            if v == 0 and w.foot_mm is not None:
                continue  # it comes down there by itself
            best = None
            for o in ways:
                dz = abs(o.elevation_mm - w.elevation_mm)
                if o is w or joins(o.service) != joins(w.service) or o.kind != w.kind or dz <= _EPS:
                    continue
                pipe = carriers[w.name][0] == "conduit"
                if pipe != (carriers[o.name][0] == "conduit"):
                    continue
                found = None
                for r, (a, b) in enumerate(pairwise(o.points), 1):
                    t = along(a, b, end)
                    if t is None:
                        continue
                    length = math.hypot(b[0] - a[0], b[1] - a[1])
                    first, last = r == 1 and t <= _EPS, r == len(o.points) - 1 and (
                        t >= length - _EPS)  # fmt: skip
                    if not (first or last) and (t <= _EPS or t >= length - _EPS):
                        found = None  # a turn of the other pathway: not joined here
                        break
                    arms = [] if t <= _EPS else [_unit(end, a)]
                    if t < length - _EPS:
                        arms.append(_unit(end, b))
                    found = (_run_name(o, r, a, b, t), tuple(arms))
                    break
                if pipe and found and len(found[1]) > 1:
                    continue  # past the middle of another conduit, which has no tee
                if found and any(_same_way(_unit(end, prev), arm) for arm in found[1]):
                    continue  # it runs on over or under this one: stacked tray tiers
                if found and (best is None or dz < best[0]):
                    best = (dz, o, found)
            if best is None or _meets_level(layout, carriers, w, end):
                continue
            _, o, (o_name, o_arms) = best
            base = "+".join(sorted((f"{w.name}:v{v}", o_name)))
            if base not in out:
                out[base] = _Link(base, (float(end[0]), float(end[1])), w, o,
                                  {w.name: (_unit(end, prev),), o.name: o_arms})  # fmt: skip
    return [out[k] for k in sorted(out)]


def _meets_level(layout: Layout, carriers, w: Pathway, end) -> bool:
    """Whether another pathway at ``w``'s own level meets ``w``'s end (a horizontal fitting)."""
    for o in layout.pathways:
        if (o is w or carriers[o.name][0] == "jhook" or joins(o.service) != joins(w.service)
                or abs(o.elevation_mm - w.elevation_mm) > _EPS):  # fmt: skip
            continue
        if any(along(a, b, end) is not None for a, b in pairwise(o.points)):
            return True
    return False


def _same_way(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[0] * b[1] - a[1] * b[0]) <= PARALLEL and a[0] * b[0] + a[1] * b[1] > 0


def _falls_past(w: Pathway, o: Pathway, p) -> bool:
    """Whether tray ``w`` is stacked over ``o`` at ``p``: above it on the same centerline, and
    as wide or wider, so cables over ``w``'s edge fall clear of ``o``."""
    if (w.service != o.service or w.elevation_mm <= o.elevation_mm + _EPS
            or w.width_mm < o.width_mm - _EPS):  # fmt: skip
        return False
    ways = [
        [_unit(a, b) for a, b in pairwise(t.points) if along(a, b, p) is not None] for t in (w, o)
    ]
    return any(abs(ax * by - ay * bx) <= PARALLEL for ax, ay in ways[0] for bx, by in ways[1])


def _passes_over(w: Pathway, o: Pathway) -> bool:
    """Whether tray ``w`` crosses over tray ``o`` at an angle with no fitting between them: it is
    clear above it, and neither ends on the other."""
    return w.service == o.service and _clear_over(w, o)


def _clear_over(w: Pathway, o: Pathway) -> bool:
    """Whether ``w`` is clear above ``o``, of any service, and neither ends on the other."""
    if w.elevation_mm < o.elevation_mm + o.depth_mm - _EPS:
        return False
    for one, other in ((w, o), (o, w)):
        for end in (one.points[0], one.points[-1]):
            if any(along(a, b, end) is not None for a, b in pairwise(other.points)):
                return False
    return True


def _beside_lower(
    w: Pathway, box: tuple[float, float, float, float], lower: Sequence[Pathway], p
) -> tuple[tuple[float, float], float] | None:
    """Where cables leave tray ``w`` for the rack with plan box ``box`` past the trays ``lower``
    that it passes over there: the middle of the widest stretch of ``w`` over the rack with none
    of them under it, and how wide that is. None when it is under ``LEAST_WATERFALL_MM``, or
    when one of them runs along ``w``."""
    a, b = next((s for s in pairwise(w.points) if along(*s, p) is not None), w.points[:2])
    ux, uy = _unit(a, b)

    def span(x0, y0, x1, y1) -> tuple[float, float]:
        ts = [(x - p[0]) * ux + (y - p[1]) * uy for x in (x0, x1) for y in (y0, y1)]
        return min(ts), max(ts)

    lo, hi = span(*box)
    lo, hi = max(lo, span(*a, *a)[0]), min(hi, span(*b, *b)[0])
    taken = []
    for o in lower:
        for (c, d), at in zip(pairwise(o.points), o.boxes(), strict=True):
            if at[0] < box[2] and box[0] < at[2] and at[1] < box[3] and box[1] < at[3]:
                vx, vy = _unit(c, d)
                if abs(ux * vy - uy * vx) <= PARALLEL:
                    return None
                taken.append(span(*at))
    clear, at_mm = [], lo
    for t0, t1 in [*sorted(taken), (hi, hi)]:
        clear.append((min(t0, hi) - at_mm, at_mm))
        at_mm = max(at_mm, t1)
    wide, start = max(clear)
    if wide < LEAST_WATERFALL_MM - _EPS:
        return None
    t = start + wide / 2
    return (p[0] + ux * t, p[1] + uy * t), wide


@dataclass(frozen=True, slots=True)
class _LinkFit:
    """How a link changes level: its bends' inside radius, their turn, how far each reaches
    along its arms, and how far each one's center lies from the link's point along its own
    level run (0 for 90 degree bends, which stand over one another)."""

    radius: float
    angle: float
    reach: float
    shift: float
    needs: float  # the least change of level the two bends take

    @property
    def cut(self) -> float:
        """How far the change of level takes from each pathway's run."""
        return self.shift + self.reach


def _link_fit(link: _Link, radius: float, depth: float, raceway: str = "") -> _LinkFit:
    """The bends for ``link``: at the slope one of its pathways asks for, or 90 degrees where
    they fit, else, for two pathways that run on in line, the steepest offset both bends are made
    in that fits the change of level. The elbows of a ``raceway`` of a size go on straight past
    their curves."""
    from .raceway_parts import leg_mm

    def leg(angle: float) -> float:
        return leg_mm("vertical", raceway, angle) if raceway else 0.0

    rise = abs(link.ends.elevation_mm - link.other.elevation_mm)
    rc = radius + depth / 2  # the bends' centerline radius
    upright = _LinkFit(radius, 90.0, rc + leg(90), 0.0, 2 * (rc + leg(90)))

    def offset(angle: float) -> _LinkFit:
        turn = math.radians(angle)
        return _LinkFit(radius, float(angle), rc * math.tan(turn / 2) + leg(angle),
                        rise / math.tan(turn) / 2,
                        2 * (rc * (1 - math.cos(turn)) + leg(angle) * math.sin(turn)))  # fmt: skip

    asked = link.asked_deg
    if asked is not None:
        return offset(asked) if asked < 90 else upright
    if at_least(rise, upright.needs) or not link.in_line:
        return upright
    rows = fitting_kinds()
    angles = set(rows["vertical-outside-bend"]["angles_deg"]) & set(
        rows["vertical-inside-bend"]["angles_deg"])  # fmt: skip
    best = upright
    for angle in sorted((x for x in angles if 0 < x < 90), reverse=True):
        best = offset(angle)
        if at_least(rise, best.needs):
            break
    return best


def _vertical(link: _Link, carriers, fit: _LinkFit) -> tuple[list[Component], tuple | None]:
    """A link's riser and its two vertical fittings, and the riser's shortfall (key, pathway,
    height, the height the bends take) when the levels are too close for the bends."""
    w, o = link.ends, link.other
    hi, lo = (w, o) if w.elevation_mm > o.elevation_mm else (o, w)
    carrier, prod = carriers[w.name]
    shared = _riser_size(link, carriers)
    prod = shared or prod
    d = prod.depth_mm
    names = tuple(sorted((w.name, o.name)))
    x, y = link.point
    out: list[Component] = []
    rise = hi.elevation_mm - lo.elevation_mm
    bends: list[Component] = []
    sized: list[Component] = []
    for level, where, (bend, way) in ((hi, "top", ("vertical-outside-bend", "down")),
                                      (lo, "bottom", ("vertical-inside-bend", "up"))):  # fmt: skip
        arms = link.arms[level.name]
        c, own = carriers[level.name]
        p = shared or own
        kind = bend if len(arms) == 1 else "vertical-tee"
        ux, uy = arms[0] if fit.shift else (0.0, 0.0)
        at = _pt(x + ux * fit.shift, y + uy * fit.shift, level.elevation_mm)
        bends.append(Component(f"fitting:{link.base}:{where}", kind, level.name, c, p, (at,),
                               p.outer_mm, d, w.service, arms, fit.angle, pathways=names,
                               radius_mm=_r(fit.radius), reach_mm=_r(fit.reach),
                               arm_widths_mm=(p.outer_mm,) * len(arms),
                               vertical=way))  # fmt: skip
        if shared is not None:
            u, far = arms[0], fit.cut
            sized.extend(_adapters(bends[-1].key, _chain(shared, own),
                                   (x + u[0] * far, y + u[1] * far, level.elevation_mm), u, own,
                                   (level.name,), w.service))  # fmt: skip
    if rise - fit.needs > _EPS:
        out.append(Component(f"riser:{link.base}", "riser", w.name, carrier, prod,
                             (bends[1].mouth, bends[0].mouth), prod.outer_mm, d, w.service,
                             arms=(link.arms[hi.name][0],), angle_deg=fit.angle,
                             pathways=names))  # fmt: skip
    short = None
    if fit.needs - rise > _EPS:
        short = (f"riser:{link.base}", w.name, rise, fit.needs)
    return out + bends + sized, short


def _rises(w: Pathway, carriers) -> bool:
    """Whether a pathway comes up from a foot at its start, on a carrier that can."""
    return w.foot_mm is not None and carriers[w.name][0] not in _NO_VERTICAL


def _foot_parts(w: Pathway, carriers, radius: float) -> tuple[list[Component], tuple | None]:
    """The bend a pathway comes up into at its start and the riser under it, down to its foot,
    with the riser's shortfall when the foot is too near its level."""
    assert w.foot_mm is not None
    carrier, prod = carriers[w.name]
    (x, y), arm = w.points[0], _unit(w.points[0], w.points[1])
    reach, base = radius + prod.depth_mm / 2, f"{w.name}:foot"
    bend = Component(f"fitting:{base}:top", "vertical-outside-bend", w.name, carrier, prod,
                     (_pt(x, y, w.elevation_mm),), prod.outer_mm, prod.depth_mm, w.service,
                     (arm,), 90.0, pathways=(w.name,), radius_mm=_r(radius), reach_mm=_r(reach),
                     arm_widths_mm=(prod.outer_mm,), vertical="down")  # fmt: skip
    mouth = bend.mouth
    if mouth is None or mouth[2] - w.foot_mm <= _EPS:
        return [bend], (f"riser:{base}", w.name, w.elevation_mm - w.foot_mm, reach)
    riser = Component(f"riser:{base}", "riser", w.name, carrier, prod,
                      (_pt(x, y, w.foot_mm), mouth), prod.outer_mm, prod.depth_mm, w.service,
                      arms=(arm,), angle_deg=90.0, pathways=(w.name,))  # fmt: skip
    return [riser, bend], None


def _run_name(o: Pathway, r: int, a, b, t: float) -> str:
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if t <= _EPS:
        return f"{o.name}:v{r - 1}"
    if t >= length - _EPS:
        return f"{o.name}:v{r}"
    return f"{o.name}:r{r}"


# --- the pieces ---------------------------------------------------------------------------------


def support_rules() -> dict[str, dict]:
    """The support placement rules of ``data/support_rules.toml``, by slug: ``span``,
    ``fitting``, ``free-end``, ``splice``, ``conduit-end`` and ``flexible-end``,
    each with the carriers it applies to, its distance (``within_in``) or share of a span
    (``fraction_of_span``) and a ``source``.

    >>> support_rules()["free-end"]["within_in"]
    24
    """
    return _support_rules()


@cache
def _support_rules() -> dict[str, dict]:
    return data.by_slug("support_rules", "rule")


def _end_rule(carrier: str, prod: Product, fitting: bool) -> dict:
    """How far from a run's end its end support may be (``within_in``): within 2 ft of a fitting
    or a free end of tray, 3 ft of a conduit's ends, 1 ft of a flexible metal conduit's."""
    slug = "fitting" if fitting else "free-end"
    if carrier == "conduit":
        slug = "flexible-end" if prod.conduit == "fmc" else "conduit-end"
    return _support_rules()[slug]


def _end_reach(carrier: str, prod: Product, fitting: bool) -> float:
    """The distance of ``_end_rule``, in mm."""
    return in_to_mm(_end_rule(carrier, prod, fitting)["within_in"])


def _near_splices(
    at: list[float], section: float, length: float, span: float, reach: tuple[float, float]
) -> list[float]:
    """Support positions along a run adjusted so each splice (every ``section`` from its
    start) has one within a quarter span of it."""
    quarter = span * _support_rules()["splice"]["fraction_of_span"]
    at = sorted(at)
    k = 1
    while k * section < length - _EPS:
        pos = k * section
        k += 1
        if not at or min(abs(pos - q) for q in at) <= quarter + _EPS:
            continue
        for i in sorted(range(len(at)), key=lambda j: abs(at[j] - pos)):  # nearest first
            moved = sorted([*at[:i], pos, *at[i + 1 :]])
            if (all(q - p <= span + _EPS for p, q in pairwise(moved))
                    and moved[0] <= reach[0] and moved[-1] >= length - reach[1]):  # fmt: skip
                at = moved
                break
        else:
            at = sorted([*at, pos])
    return _off_splices(at, section, length, span, reach)


SPLICE_CLEAR_MM = 125.0  # from a splice to a support: half its plates, and the strut's half width


def _off_splices(at: list[float], section: float, length: float, span: float,
                 reach: tuple[float, float]) -> list[float]:  # fmt: skip
    """The same number of supports or fewer, moved so that as few as can be stand on a splice, where
    the strut would be in the way of its plates: all of them evenly from one end, in step with the
    sections, or only the ones that do, by the least that clears it."""
    splices = [k * section for k in range(1, math.ceil((length - _EPS) / section))]

    def on(places: list[float]) -> int:
        return sum(any(abs(p - s) < SPLICE_CLEAR_MM - _EPS for s in splices) for p in places)

    def holds(places: list[float]) -> bool:
        quarter = span * _support_rules()["splice"]["fraction_of_span"]
        return (all(q - p <= span + _EPS for p, q in pairwise(places))
                and places[0] <= reach[0] + _EPS and places[-1] >= length - reach[1] - _EPS
                and all(min(abs(p - s) for p in places) <= quarter + _EPS
                        for s in splices))  # fmt: skip

    if not splices or not on(at):
        return at
    tries = []
    moved = list(at)
    for i, p in enumerate(at):
        near = min(splices, key=lambda s: abs(s - p))
        if abs(near - p) < SPLICE_CLEAR_MM - _EPS:
            ways = sorted(
                (near - SPLICE_CLEAR_MM, near + SPLICE_CLEAR_MM), key=lambda q: abs(q - p)
            )
            for q in ways:
                if holds([*moved[:i], q, *moved[i + 1 :]]):
                    moved[i] = q
                    break
    tries.append(moved)
    step = section / math.ceil((section - _EPS) / span)
    first, last = at[0], at[-1]
    even = [first + i * step for i in range(math.ceil((last - first - _EPS) / step))]
    tries.append([*even, last])
    fit = [t for t in tries if len(t) <= len(at) and holds(t)]
    return min([at, *fit], key=on)


def _supports(seg: Component, w: Pathway, layout: Layout, carrier: str, prod: Product,
              top_z: float, ends: tuple[bool, bool] = (False, False),
              section: float | None = None) -> list[Component]:  # fmt: skip
    """Supports under a straight run, by ``support_rules``: one near each end, halfway into
    the reach the rule gives (2 ft of a fitting, which ``ends`` marks, or of a free end of
    tray; 3 ft of a conduit's end), and the rest spread evenly between at most a span apart.
    A run short enough for one support within reach of both ends gets one, not two. Where
    the run comes in ``section`` lengths, each splice gets a support within a quarter span
    of it: the nearest one moved up to it where the spans either side allow, else one more. None
    stands on a splice where the spans leave room to move it."""
    (x0, y0, z), (x1, y1, _) = seg.points
    length = seg.length_mm
    span = min(prod.span_m * 1000, w.support_mm or math.inf)
    reach0, reach1 = (_end_reach(carrier, prod, e) for e in ends)
    lo = min(reach0 / 2, length / 2)
    hi = max(length - reach1 / 2, length / 2)
    if hi - lo <= _EPS or (length / 2 <= min(reach0, reach1) and hi - lo < min(reach0, reach1)):
        at = [length / 2]  # one support within reach of both ends: no double hanger
    else:
        gaps = max(1, math.ceil((hi - lo) / span - _EPS / span))
        at = [lo + (hi - lo) * i / gaps for i in range(gaps + 1)]
    if section and carrier in _support_rules()["splice"]["carriers"]:
        at = _near_splices(at, section, length, span, (reach0, reach1))
    mount = "trapeze" if w.kind == "overhead" else "stand"
    out = []
    held = _on_racking(layout, seg)
    if held:  # a racking's beams hold it, and trapezes where they don't reach or are too far apart
        lo, hi = min(held), max(held)
        between = [
            p + (q - p) * i / n
            for p, q in pairwise(sorted(held))
            for n in [math.ceil((q - p) / span - _EPS / span)]
            for i in range(1, n)
        ]
        at = sorted([*held, *between, *(t for t in at if lo - t > reach0 or t - hi > reach1)])
    if layout.floor.joints:
        at = _beside_joints(at, seg, layout, frozenset(held or ()))
    for i, t in enumerate(at):
        f = t / length if length else 0.5
        x, y = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
        by = f"racking:{held[t]}" if t in held else mount
        arm = _held_by(layout, w, carrier, seg, (x, y), top_z) if by == "trapeze" else None
        if t in held:
            pts = (_pt(x, y, z), _pt(x, y, z))
        elif arm:
            by, pts = arm
        elif mount == "trapeze":
            pts = (_pt(x, y, _hung_from(layout, (x, y), z, top_z)), _pt(x, y, z))
        else:
            slab = -(layout.floor.structure.raised_floor_mm or abs(z) + seg.depth_mm)
            pts = (_pt(x, y, z), _pt(x, y, min(slab, z)))
        out.append(Component(f"{seg.key}:support:{i + 1}", "support", w.name, carrier, prod,
                             pts, seg.width_mm, seg.depth_mm, w.service,
                             arms=(_unit((x0, y0), (x1, y1)),), mount=by))  # fmt: skip
    return out


def _beside_joints(at: list[float], seg: Component, layout: Layout,
                   held: frozenset[float]) -> list[float]:  # fmt: skip
    """The places of a run's supports with none on an expansion joint of the building, where it
    would be fixed to both sides, and one on each side of it, near enough to hold the expansion
    splice there."""
    (x0, y0, _), (x1, y1, _) = seg.points
    for joint in sure_joints(layout):
        if (p := joint.crossed((x0, y0), (x1, y1))) is None:
            continue
        t, half = math.dist(p, (x0, y0)), joint.wide_mm / 2
        near = in_to_mm(_support_rules()["fitting"]["within_in"])
        clear = half + SPLICE_CLEAR_MM
        at = [q for q in at if q in held or abs(q - t) >= clear - _EPS]
        for side in (-1, 1):
            if any(clear - _EPS <= (q - t) * side <= near + _EPS for q in at):
                continue
            if 0 <= (q := t + side * max(clear, near / 2)) <= seg.length_mm:
                at.append(q)
    return sorted(at)


def _held_by(layout: Layout, w: Pathway, carrier: str, seg: Component, at: tuple[float, float],
             top_z: float) -> tuple[str, tuple[Point3, Point3]] | None:  # fmt: skip
    """The support a pathway's ``held_by`` names, at a place on it, and its two points: a wall arm's
    from the tray to the wall, a plate's, clips' or base's from the tray to the ladder rack, cabinet
    or roof under it, any other's from the ceiling to the tray. None where it is not made for the
    tray, or has no wall in reach or nothing right under it, and a trapeze stands in
    (``pathways.tray_supports.check`` says so)."""
    if not w.held_by:
        return None
    from .tray_supports import cabinet_under, runway_under, size_for, support, wall_beside

    kind, z = support(w.held_by), seg.points[0][2]
    if carrier not in kind.carriers:
        return None
    if kind.mount != "wall":
        size = size_for(kind, seg.width_mm)
        if kind.mount in ("trapeze", "post") or size is None:
            return None
        if (
            kind.mount == "c" and top_z - z < size.high_mm - _EPS
        ):  # no room for it under the ceiling
            return None
        if kind.mount == "runway":
            under = runway_under(layout, w, at)
            if under is None or abs(under[1] - size.high_mm) > _RUNWAY_FIT_MM:
                return None
            return kind.slug, (_pt(*at, z), _pt(*at, z - under[1]))
        if kind.mount == "cabinet":
            top = cabinet_under(layout, at, z)
            if top is None or top[1] > size.high_mm + _EPS:
                return None
            return kind.slug, (_pt(*at, z), _pt(*at, z - top[1]))
        if kind.mount == "roof":  # the layout's floor is the roof
            if abs(z - size.high_mm) > _RUNWAY_FIT_MM:
                return None
            return kind.slug, (_pt(*at, z), _pt(*at, 0.0))
        return kind.slug, (_pt(*at, top_z), _pt(*at, z))
    (x0, y0, _), (x1, y1, _) = seg.points
    found = wall_beside(layout, at, _unit((x0, y0), (x1, y1)))
    if found is None:
        return None
    (nx, ny), far = found
    if size_for(kind, seg.width_mm, max(0.0, far - seg.width_mm / 2)) is None:
        return None
    return kind.slug, (_pt(*at, z), _pt(at[0] + nx * far, at[1] + ny * far, z))


def wall_by(layout: Layout, c: Component) -> tuple[tuple[float, float], float] | None:
    """The wall a riser stands by: the way to it in plan and how far it is from the riser's
    center, when an edge of the floor or of a room, or a wall drawn as a ``wall`` keepout as
    tall as the riser, is within reach of it behind or beside the
    tray (``support_rules``' ``riser-wall``); None for a riser that stands free."""
    reach = in_to_mm(_support_rules()["riser-wall"]["within_in"])
    p, (ux, uy) = c.points[0][:2], c.arms[0]
    best = None
    low, high = sorted((c.points[0][2], c.points[1][2]))
    walls = [k.outline for k in layout.floor.keepouts if k.kind == "wall"
             and k.z_min_mm <= low and (k.z_max_mm is None or k.z_max_mm >= high)]  # fmt: skip
    for outline in (layout.floor.outline, *(s.outline for s in layout.spaces), *walls):
        for a, b in pairwise((*outline, outline[0])):
            if a == b:
                continue
            foot = _foot(p, a, b)
            gap = math.dist(p, foot)
            if _EPS < gap <= reach and (best is None or gap < best[1] - _EPS):
                to = _unit(p, foot)
                if min(abs(to[0] * ux + to[1] * uy), abs(to[0] * uy - to[1] * ux)) <= PARALLEL:
                    best = to, gap
    return best


def _wall_supports(layout: Layout, c: Component) -> list[Component]:
    """Struts across a riser that stands by a wall, fixed to it: one near each end and the rest
    at most the tray's span apart, clear of any slab the riser passes."""
    found = wall_by(layout, c)
    if found is None:
        return []
    (wx, wy), gap = found
    (x, y, z0), (_, _, z1) = c.points
    near = in_to_mm(_support_rules()["fitting"]["within_in"]) / 2
    span, length = c.product.span_m * 1000, z1 - z0
    lo, hi = z0 + min(near, length / 2), z1 - min(near, length / 2)
    n = max(1, math.ceil((hi - lo) / span - _EPS / span)) if hi - lo > near else 0
    at = [lo + (hi - lo) * i / n for i in range(n + 1)] if n else [(lo + hi) / 2]
    slabs = [(k.z_min_mm, k.z_max_mm) for k in layout.floor.keepouts
             if k.kind == "slab" and k.z_max_mm is not None]  # fmt: skip
    keep = near / 2  # a strut's distance from a slab's face, to leave room for the firestop
    placed = []
    for z in at:
        for low, high in slabs:
            if low - keep < z < high + keep:
                z = low - keep if z - low < high - z else high + keep
        placed.append(z)
    return [Component(f"{c.key}:support:{i}", "riser-support", c.pathway, c.carrier, c.product,
                      (_pt(x, y, z), _pt(x + wx * gap, y + wy * gap, z)), c.width_mm, c.depth_mm,
                      c.service, arms=c.arms, mount="wall", pathways=c.pathways)
            for i, z in enumerate(placed, 1)]  # fmt: skip


def _on_racking(layout: Layout, seg: Component) -> dict[float, str]:
    """How far along a run each racking beam under it is, with the racking's name."""
    (x0, y0, z), (x1, y1, _) = seg.points
    out: dict[float, str] = {}
    for r in layout.racking:
        if r.level_under(z) is None:
            continue
        for v in r.crossed((x0, y0), (x1, y1), seg.width_mm):
            out.setdefault(_r(abs(v - (x0 if y0 == y1 else y0))), r.name)
    return out


def _riser_supports(layout: Layout, riser: Component, w: Pathway) -> list[Component]:
    """The struts up a riser: fixed to the wall it stands by, or else, for an overhead riser
    taller than the ``riser`` rule allows between the supports that hold the bends at its ends,
    across its back and hung on rods from the ceiling, evenly spaced. One under a raised floor
    needs none of its own."""
    if riser.angle_deg == 90 and (fixed := _wall_supports(layout, riser)):
        return fixed
    if w.kind != "overhead":
        return []
    most = riser.product.span_m * 1000 * _support_rules()["riser"]["fraction_of_span"]
    gaps = max(1, math.ceil(riser.length_mm / most - _EPS / most))
    (x0, y0, z0), (x1, y1, z1) = riser.points
    ux, uy = riser.arms[0]  # its back is on the side the upper run goes
    back = riser.depth_mm / 2
    out = []
    for i in range(1, gaps):
        f = i / gaps
        x, y = x0 + (x1 - x0) * f + ux * back, y0 + (y1 - y0) * f + uy * back
        z = z0 + (z1 - z0) * f
        out.append(Component(f"{riser.key}:support:{i}", "support", riser.pathway, riser.carrier,
                             riser.product, (_pt(x, y, _ceiling(layout, (x, y), z)), _pt(x, y, z)),
                             riser.width_mm,
                             riser.depth_mm, riser.service, arms=(riser.arms[0],),
                             mount="trapeze"))  # fmt: skip
    return out


def _jhooks(layout: Layout, w: Pathway, prod: Product, top_z: float) -> list[Component]:
    spacing = (prod.spacing_m or prod.span_m) * 1000
    out: list[Component] = []
    pts = w.points
    for r, (a, b) in enumerate(pairwise(pts), 1):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, round_up(length / spacing))
        first = 0 if r == 1 else 1
        for i in range(first, n + 1):
            f = i / n
            x, y = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
            out.append(Component(f"{w.name and 'pathway:' + w.name}:hook:{len(out) + 1}",
                                 "jhook", w.name, "jhook", prod,
                                 (_pt(x, y, w.elevation_mm),
                                  _pt(x, y, _hung_from(layout, (x, y), w.elevation_mm, top_z))),
                                 prod.width_mm,
                                 prod.depth_mm, w.service, arms=(_unit(a, b),)))  # fmt: skip
    return out


def _one_hook_each(layout: Layout, parts: list[Component]) -> list[Component]:
    """The parts with one J-hook where the runs of two J-hook pathways meet end to end, not one
    for each. Where one run is higher, by no more than the way to the next hook, the shorter run
    keeps its hook, or the upper one of two alike: the cable climbs or drops to it from the
    hook before."""
    ends = {(w.name, p) for w in layout.pathways for p in (w.points[0], w.points[-1])}
    kept: dict[str, Component] = {}
    last: dict[tuple, str] = {}
    left = Counter(c.pathway for c in parts if c.kind == "jhook")
    for c in parts:
        kept[c.key] = c
        x, y, z = c.points[0]
        if c.kind != "jhook" or not any(n == c.pathway and math.dist(p, (x, y)) <= SNAP_MM
                                        for n, p in ends):  # fmt: skip
            continue
        spot = (round(x), round(y), c.product.name, c.service)
        other = kept.get(last.get(spot, ""))
        if other is None or other.pathway == c.pathway:
            last[spot] = c.key
            continue
        if abs(z - other.points[0][2]) > (c.product.spacing_m or c.product.span_m) * 1000:
            continue
        # The shorter run keeps it: it is the one that gets over or under something.
        drop, keep = sorted((c, other), key=lambda h: (-left[h.pathway], h.points[0][2]))
        if left[drop.pathway] > 1:
            left[drop.pathway] -= 1
            del kept[drop.key]
            last[spot] = keep.key
    return list(kept.values())


def _hung_from(layout: Layout, p, z: float, top_z: float) -> float:
    """What a support at ``z`` hangs from under a ceiling at ``top_z``: a beam, where it is right
    under one."""
    from ..geometry.plan import inside

    beams = [k.z_min_mm for k in layout.floor.keepouts
             if k.kind == "beam" and k.z_min_mm > z and inside(p, k.outline)]  # fmt: skip
    return min([top_z, *beams])


def _ceiling(layout: Layout, p, z: float = 0.0) -> float:
    """What a support over ``p`` hangs from: the ceiling, or for a tray at ``z`` above a slab of
    the building over it (a ``slab`` keepout), the next slab up."""
    from ..geometry.plan import inside

    under = [k.z_min_mm for k in layout.floor.keepouts
             if k.kind == "slab" and k.z_min_mm > z and inside(p, k.outline)]  # fmt: skip
    over = [k for k in layout.floor.keepouts
            if k.kind == "slab" and k.z_min_mm >= 0 and k.z_max_mm is not None
            and k.z_max_mm <= z and inside(p, k.outline)]  # fmt: skip
    if over:  # on a floor above: its next slab, or as high over it as this floor's ceiling
        top = max(k.z_max_mm for k in over if k.z_max_mm is not None)
        return min(under, default=top + layout.floor.ceiling_mm)
    for s in layout.spaces:
        if s.ceiling_mm and s.holds((p[0] - 1, p[1] - 1, p[0] + 1, p[1] + 1)):
            return s.ceiling_mm
    return layout.floor.ceiling_mm


# A reducer's length along the run, in widths of the wider run, as the in-line reducers here are
# drawn (half a width each side of the joint); design default, needs validation, pending.
_REDUCER_LENGTH_WIDTHS = 1.0
_WIDER_MM = 0.05  # a run this much wider than a bend's narrower width is the reducer's


def _reach(kind: str, angle: float | None, radius: float, half: float) -> float:
    """How far a fitting reaches along each arm from its center: a bend to where its sweep
    meets the straight runs, a tee or cross past its swept inside corners. A splice takes no
    length: its plates are on the outside of the two runs."""
    if kind == "connector":
        return 0.0
    if kind == "bend" and angle is not None:
        return (radius + half) * math.tan(math.radians(angle) / 2)
    if kind in ("tee", "cross"):
        return radius + half
    return half


def _skewed_reach(n: _Node, radius: float) -> float:
    """How far a tee or cross whose arms aren't square reaches: past the sweep in the corner
    between each two arms beside each other, which starts further out the sharper the corner. 0
    for a square one."""
    arms = sorted(_distinct(n.arms), key=lambda u: math.atan2(u[1], u[0]))
    half = {u: max(w for a, w in zip(n.arms, n.widths, strict=True) if coincident(a, u)) / 2
            for u in arms}  # fmt: skip
    far = 0.0
    for u, v in zip(arms, (*arms[1:], arms[0]), strict=True):
        gap = (math.atan2(v[1], v[0]) - math.atan2(u[1], u[0])) % (2 * math.pi)
        if gap > math.pi - _SKEW_RAD or abs(gap - math.pi / 2) < _SKEW_RAD:
            continue
        sweep = radius / math.tan(gap / 2)
        for one, other in ((u, v), (v, u)):
            corner = (half[other] + half[one] * math.cos(gap)) / math.sin(gap)
            far = max(far, corner + sweep)
    return far


_SKEW_RAD = math.radians(0.5)  # nearer to square than this is square


def _duct_reaches(kind: str, angle: float | None, radius: float,
                  arms: list[tuple[float, float]], made: Junction) -> list[float]:  # fmt: skip
    """How far a raceway fitting reaches along each arm: past its curve by the leg makers' parts
    have. The straight run through a tee or cross goes past its branch, which may be smaller. Where
    two runs meet in line, half the adapters between them."""
    from .raceway_parts import leg_mm

    if kind not in ("bend", "tee", "cross"):
        return [_chain_mm(made.chains[0]) / 2] * len(arms)
    out = []
    for u in arms:
        beside = [m for v, m in zip(arms, made.mouths, strict=True)
                  if kind == "bend" or abs(u[0] * v[0] + u[1] * v[1]) < 1 - PARALLEL]  # fmt: skip
        half = in_to_mm(max(int(m.partition("x")[0]) for m in beside)) / 2
        out.append(_reach(kind, angle, radius, half) + leg_mm(kind, made.body, angle))
    return out


def _chain_mm(chain: Sequence[str]) -> float:
    from .raceway_parts import adapter_length_mm

    return sum(adapter_length_mm(a, b) for a, b in pairwise(chain))


def _chain(a: Product, b: Product) -> tuple[str, ...]:
    """The sizes the adapters between two raceways go through, from ``a`` to ``b``."""
    from .raceway_parts import adapters, size_slug

    return adapters(*(size_slug(p.width_mm, p.depth_mm) for p in (a, b))) or ()


def _sized_as(size: str, usual: Product) -> Product:
    """The raceway product of a size, in ``usual``'s finish."""
    found = product(f"generic:raceway-{size}")
    return usual if found.name == usual.name else replace(found, material=usual.material)


def _adapters(key: str, chain: Sequence[str], start: Point3, u: tuple[float, float],
              usual: Product, names: tuple[str, ...], service: str, first: int = 1
              ) -> list[Component]:  # fmt: skip
    """The adapters of a chain, one after the other from ``start`` along ``u``. Each one's first
    arm points on along ``u``."""
    from .raceway_parts import adapter_length_mm

    out = []
    x, y, z = start
    for i, (a, b) in enumerate(pairwise(chain), first):
        length = adapter_length_mm(a, b)
        near, far = _sized_as(a, usual), _sized_as(b, usual)
        big = max(near, far, key=lambda p: p.width_mm * p.depth_mm)
        out.append(Component(f"{key}:reducer{i if i > 1 else ''}", "reducer", names[0], "raceway",
                             big, (_pt(x + u[0] * length / 2, y + u[1] * length / 2, z),),
                             max(near.outer_mm, far.outer_mm), max(near.depth_mm, far.depth_mm),
                             service, (u, (-u[0], -u[1])), pathways=names,
                             reach_mm=_r(length / 2),
                             arm_widths_mm=(_r(far.outer_mm), _r(near.outer_mm)),
                             arm_depths_mm=(_r(far.depth_mm), _r(near.depth_mm))))  # fmt: skip
        x, y = x + u[0] * length, y + u[1] * length
    return out


def _duct_fitting(n: _Node, key: str, radius: float,
                  made: tuple[list[tuple[float, float]], Junction]) -> list[Component]:  # fmt: skip
    """What is made where raceways meet: the fitting, then the adapters on each of its arms. Where
    two runs meet in line it is the adapters between them, centered on the point."""
    kind, angle = n.kind()
    arms, fits = made
    (x, y), names = n.point, tuple(sorted(n.pathways))
    usual = max((p for _, p in n.carriers), key=lambda p: p.width_mm * p.depth_mm)
    if kind not in ("bend", "tee", "cross"):
        chain = fits.chains[0]
        if not chain:
            p = _sized_as(fits.body, usual)
            return [Component(key, "connector", n.pathways[0], "raceway", p, (_pt(x, y, n.z),),
                              p.outer_mm, p.depth_mm, n.service, tuple(arms), pathways=names,
                              arm_widths_mm=(_r(p.outer_mm),) * len(arms))]  # fmt: skip
        u, half = arms[1], _chain_mm(chain) / 2
        line = _adapters(key, chain, (x - u[0] * half, y - u[1] * half, n.z), u, usual, names,
                         n.service)  # fmt: skip
        return [replace(line[0], key=key), *line[1:]]
    body = _sized_as(fits.body, usual)
    reaches = _duct_reaches(kind, angle, radius, arms, fits)
    alike = max(reaches) - min(reaches) <= _EPS
    out = [Component(key, kind, n.pathways[0], "raceway", body, (_pt(x, y, n.z),), body.outer_mm,
                     body.depth_mm, n.service, tuple(arms), angle, pathways=names,
                     radius_mm=_r(radius), reach_mm=_r(max(reaches)),
                     arm_reaches_mm=() if alike else tuple(_r(v) for v in reaches),
                     arm_widths_mm=tuple(_r(_sized_as(m, usual).outer_mm) for m in fits.mouths),
                     arm_depths_mm=tuple(_r(_sized_as(m, usual).depth_mm)
                                         for m in fits.mouths))]  # fmt: skip
    for u, chain, reach in zip(arms, fits.chains, reaches, strict=True):
        own = tuple(dict.fromkeys(name for name, a in zip(n.pathways_of(), n.arms, strict=True)
                                  if coincident(a, u)))  # fmt: skip
        at = (x + u[0] * reach, y + u[1] * reach, n.z)
        out += _adapters(key, chain, at, u, usual, own, n.service, len(out))
    return out


def _ends_at(c: Component) -> list[tuple[float, float]]:
    """Where the runs an offset adapter joins end in the layout: level with its own point."""
    (x, y), (ux, uy) = c.points[0][:2], c.arms[0]
    return [(_r(x - uy * off), _r(y + ux * off)) for off in c.arm_offsets_mm]


def flare_mm(width_mm: float, depth_mm: float) -> tuple[float, float]:
    """How far a trumpet flare on a raceway of a size goes on past its end, and how far it opens out
    past each side, in mm.

    >>> flare_mm(152.4, 101.6), flare_mm(304.8, 101.6)
    ((51.0, 55.0), (63.5, 54.5))
    """
    from .raceway_parts import size_slug

    row, size = accessories()["trumpet-flare"], size_slug(width_mm, depth_mm)
    long, out = next((r[1:] for r in row["flares_mm"] if r[0] == size), row["flare_mm"])
    return float(long), float(out)


_OFFSET_MM = 10.0  # how far off its place a raceway's end may be for an offset adapter to take it


def _offset_part(big: Product, small: Product, off: float) -> RacewayPart | None:
    """The adapter made for a raceway whose center is ``off`` mm to the right of a wider one's: a
    left or right one where one side of both is in line, a dual one where it is as far out as one of
    that adapter's narrow ends."""
    from .raceway_parts import part, size_slug

    a, b = (size_slug(p.width_mm, p.depth_mm) for p in (big, small))
    dual = part(f"{a}-reducer-{b}-dual")
    if dual is not None and dual.apart_mm and abs(abs(off) - dual.apart_mm / 2) <= _OFFSET_MM:
        return dual
    if abs(abs(off) - (big.width_mm - small.width_mm) / 2) <= _OFFSET_MM:
        return part(f"{a}-reducer-{b}-{'right' if off > 0 else 'left'}")
    return None


def _offset_adapters(layout: Layout, carriers) -> list[Component]:
    """The adapters between raceways that go on past each other's ends off the centerline: one that
    keeps a side in line (``left`` or ``right``, as seen from the wider raceway), or one from a wide
    raceway to two beside each other, as far apart as it is made for (``dual``)."""
    from .raceway_parts import adapter_length_mm, size_slug

    ways = [w for w in layout.pathways if carriers[w.name][0] == "raceway"]
    ends = [(w, v, end, _unit(before, end)) for w in ways
            for v, end, before in ((0, w.points[0], w.points[1]),
                                   (len(w.points) - 1, w.points[-1], w.points[-2]))]  # fmt: skip
    out = []
    for w, v, (x, y), (ux, uy) in ends:
        big = carriers[w.name][1]
        beside = []
        for o, i, (px, py), (vx, vy) in ends:
            p = carriers[o.name][1]
            off = -(px - x) * uy + (py - y) * ux
            if (o is w or joins(o.service) != joins(w.service) or ux * vx + uy * vy > PARALLEL - 1
                    or abs(o.elevation_mm - w.elevation_mm) > _EPS or p.width_mm >= big.width_mm
                    or abs((px - x) * ux + (py - y) * uy) > _EPS):  # fmt: skip
                continue
            found = _offset_part(big, p, off)
            if found is None:
                continue
            beside.append((off, f"{o.name}:v{i}", o, p, found))
        beside.sort(key=lambda b: b[:2])
        if (not beside or len({b[3].slug for b in beside}) > 1 or len({b[4] for b in beside}) > 1
                or len(beside) != (2 if beside[0][4].apart_mm else 1)):  # fmt: skip
            continue
        small, found = beside[0][3:]
        length = found.length_mm or adapter_length_mm(
            *(size_slug(p.width_mm, p.depth_mm) for p in (big, small)))  # fmt: skip
        names = tuple(sorted({w.name, *(b[2].name for b in beside)}))
        arms = (*((ux, uy) for _ in beside), (-ux + 0.0, -uy + 0.0))
        out.append(Component(
            "fitting:" + "+".join(sorted((f"{w.name}:v{v}", *(b[1] for b in beside)))),
            "reducer", w.name, "raceway", big, (_pt(x, y, w.elevation_mm),), big.outer_mm,
            max(big.depth_mm, small.depth_mm), w.service, arms, pathways=names,
            reach_mm=_r(length / 2),
            arm_widths_mm=(*(_r(small.outer_mm) for _ in beside), _r(big.outer_mm)),
            arm_depths_mm=(*(_r(small.depth_mm) for _ in beside), _r(big.depth_mm)),
            arm_offsets_mm=(*(_r(off) for off, *_ in beside), 0.0)))  # fmt: skip
    return out


_TAPER = math.tan(math.radians(30))  # how long a hand reducer's taper is for each mm it narrows
_REDUCER_ENDS_MM = 203.2  # its two straight ends, 8 in together


def _hand_reducers(layout: Layout, carriers) -> list[Component]:
    """The reducers between two open trays in line along one side: each where a narrower tray ends
    against a wider one's end, off its centerline by half of what it narrows. As long as one maker's
    are: Eaton, B-Line series catalog, p. 249, whose tables follow 8 in and a taper of 30 degrees
    (needs validation, pending)."""
    ends = [(w, v, end, _unit(before, end)) for w in layout.pathways
            if carriers[w.name][0] in OPEN_TRAYS
            for v, end, before in ((0, w.points[0], w.points[1]),
                                   (len(w.points) - 1, w.points[-1], w.points[-2]))]  # fmt: skip
    out = []
    for w, v, (x, y), (ux, uy) in ends:
        carrier, big = carriers[w.name]
        for o, i, (px, py), (vx, vy) in ends:
            oc, small = carriers[o.name]
            less = big.width_mm - small.width_mm
            off = -(px - x) * uy + (py - y) * ux
            if (o is w or joins(o.service) != joins(w.service) or ux * vx + uy * vy > PARALLEL - 1
                    or abs(o.elevation_mm - w.elevation_mm) > _EPS or less <= _WIDER_MM
                    or oc != carrier or abs((px - x) * ux + (py - y) * uy) > _EPS
                    or abs(abs(off) - less / 2) > _EPS):  # fmt: skip
                continue
            off = math.copysign(less / 2, off)
            out.append(Component(
                "fitting:" + "+".join(sorted((f"{w.name}:v{v}", f"{o.name}:v{i}"))), "reducer",
                w.name, carrier, big, (_pt(x, y, w.elevation_mm),), big.outer_mm,
                max(big.depth_mm, small.depth_mm), w.service, ((ux, uy), (-ux + 0.0, -uy + 0.0)),
                pathways=tuple(sorted((w.name, o.name))),
                reach_mm=_r((_REDUCER_ENDS_MM + less * _TAPER) / 2),
                arm_widths_mm=(_r(small.outer_mm), _r(big.outer_mm)),
                arm_offsets_mm=(_r(off), 0.0)))  # fmt: skip
    return out


def _riser_size(lk: _Link, carriers) -> Product | None:
    """Where two raceways of different sizes change level end to end, the one whose size the elbows
    and the riser have: the smaller, unless only the larger is made with both elbows. None anywhere
    else."""
    from .raceway_parts import fittings, size_slug

    (ca, a), (cb, b) = carriers[lk.ends.name], carriers[lk.other.name]
    if not ca == cb == "raceway" or any(len(arms) != 1 for arms in lk.arms.values()):
        return None
    if len(_chain(a, b)) < 2:
        return None
    small, big = sorted((a, b), key=lambda p: p.width_mm * p.depth_mm)
    return next((p for p in (small, big) if {"up-90", "down-90"}
                 <= set(fittings(size_slug(p.width_mm, p.depth_mm)))), small)  # fmt: skip


def components(layout: Layout) -> list[Component]:
    """Every piece of every pathway of a layout, in a fixed order: each pathway's segments and
    their supports (or its J-hooks), then the fittings, then the waterfalls.

    Parameters
    ----------
    layout
        The floor layout.

    Returns
    -------
    list[Component]
        The components.
    """
    return _build(layout)[0]


def _hinged(n: _Node, ways: dict[str, Pathway]) -> bool:
    """Whether a turn is made with hinged splices: they are fitted, and no bend is made for it."""
    kind, angle = n.kind()
    if kind != "bend" or angle is None or n.reduced():
        return False
    return (min(abs(angle - a) for a in fitting_kinds()["bend"]["angles_deg"]) > 0.5
            and all("hinged-splice" in ways[name].fitted for name in n.pathways))  # fmt: skip


def _is_cut_in(n: _Node, ways: dict[str, Pathway]) -> bool:
    """Whether a tee is cut into a raceway that runs through it: its branch has the cut-in tee
    fitted, and the run is one pathway's, with no end or turn there."""
    if n.kind()[0] != "tee" or len(n.pathways) != 2:
        return False
    for run, branch in (n.pathways, n.pathways[::-1]):
        if "cut-in-tee" in ways[branch].fitted and any(
                name.startswith(f"{run}:r") for name in n.names):  # fmt: skip
            return True
    return False


def end_elbow_leg_mm(c: Component) -> float:
    """How far the elbow down on a raceway's end goes on straight at both ends of its curve."""
    from .raceway_parts import leg_mm, size_slug

    return leg_mm("vertical", size_slug(c.product.width_mm, c.product.depth_mm), 90)


def _open_ends(w: Pathway, carrier: str, prod: Product, taken: Sequence[Point3]
               ) -> list[Component]:  # fmt: skip
    """What is fitted to each end of ``w`` that is at none of the points ``taken``: a flare or an
    elbow down that cords leave by, or a blind end."""
    kind = _end_piece(w) or "blind-end"
    out = []
    for which, (x, y), before in (("start", w.points[0], w.points[1]),
                                  ("end", w.points[-1], w.points[-2])):  # fmt: skip
        at = (x, y, w.elevation_mm)
        if any(math.dist(at, p) <= SNAP_MM for p in taken):
            continue
        radius = _r(sweep_radius(w, carrier, prod)[0]) if kind == "end-elbow" else None
        out.append(Component(f"{kind}:{w.name}:{which}", kind, w.name, carrier, prod,
                             (_pt(*at),), prod.outer_mm, prod.depth_mm, w.service,
                             arms=(_unit(before, (x, y)),), radius_mm=radius))  # fmt: skip
    return out


_AGAINST_MM = 50.0  # an end this near a cabinet's side enters it


def _box_connectors(layout: Layout, w: Pathway, carrier: str, prod: Product) -> list[Component]:
    """A box connector on each end of ``w`` that stops against the side of a cabinet, no higher than
    the cabinet's top."""
    from ..spaces.keys import rack_key
    from ..spaces.racks import rack_height

    out = []
    for which, (x, y), before in (("start", w.points[0], w.points[1]),
                                  ("end", w.points[-1], w.points[-2])):  # fmt: skip
        ux, uy = _unit(before, (x, y))
        on = (x + ux * _AGAINST_MM, y + uy * _AGAINST_MM)  # past the side it stops against
        for p in layout.racks:
            x0, y0, x1, y1 = p.box_mm
            near = x0 < on[0] < x1 and y0 < on[1] < y1
            deep = x0 + _EPS < x - ux * _AGAINST_MM < x1 - _EPS and (
                y0 + _EPS < y - uy * _AGAINST_MM < y1 - _EPS)  # fmt: skip
            top = w.elevation_mm + prod.depth_mm
            if near and not deep and top <= rack_height(p.rack.rack_type).mm:
                out.append(Component(f"{BOX_CONNECTOR}:{w.name}:{which}", BOX_CONNECTOR, w.name,
                                     carrier, prod, (_pt(x, y, w.elevation_mm),), prod.outer_mm,
                                     prod.depth_mm, w.service, arms=((ux, uy),),
                                     mount=rack_key(layout, p)))  # fmt: skip
                break
    return out


def _build(layout: Layout) -> tuple[list[Component], list[tuple[str, str, float, float]]]:
    """The components, and every straight run too short for the fittings at its ends: its
    key, pathway, length and the length its fittings take, in mm."""
    from ..spaces.keys import rack_key, run_key
    from ..spaces.routes import drops
    from .raceway_parts import size_slug

    carriers = {w.name: carrier_of(w) for w in layout.pathways}
    ways = {w.name: w for w in layout.pathways}
    nodes = _nodes(layout, carriers)
    for n in nodes.values():
        n.cut_in = _is_cut_in(n, ways)
    fit: dict[int, tuple[float, float]] = {}  # id(node) -> (inside radius, reach)
    ducts: dict[int, tuple[list[tuple[float, float]], Junction]] = {}  # raceways of made sizes
    # id(node) -> what adapters take beyond the reach, by the arm they are on
    beyond: dict[int, list[tuple[tuple[float, float], float]]] = {}
    for n in nodes.values():
        kind, angle = n.kind()
        radius = max(sweep_radius(ways[name], *carriers[name], n.point)[0] for name in n.pathways)
        if kind != "bend" and all(carriers[name][0] == "conduit" for name in n.pathways):
            radius = 0.0  # conduits meet three or four ways in a box, not in a sweep
        if _hinged(n, ways):
            radius = 0.0  # two lengths cut at an angle, with no fitting between them
        half = min(n.widths) / 2 if n.reduced() else n.half
        duct = n.raceways()
        if duct is not None:
            ducts[id(n)] = duct
            reaches = _duct_reaches(kind, angle, radius, *duct)
            fit[id(n)] = (radius, max(reaches))
            if kind in ("bend", "tee", "cross"):
                beyond[id(n)] = [(u, _chain_mm(chain) + own - max(reaches)) for u, chain, own
                                 in zip(duct[0], duct[1].chains, reaches, strict=True)]  # fmt: skip
            continue
        reach = _reach(kind, angle, radius, half)
        if kind in ("tee", "cross"):
            reach = max(reach, _skewed_reach(n, radius))
        fit[id(n)] = (radius, reach)

    def cut(n: _Node | None, w: Pathway, u: tuple[float, float]) -> float:
        """How far node ``n``'s fittings take from pathway ``w``'s run that leaves it along
        ``u``: its reach, and on the wider run at a reduced bend the reducer's length too, or the
        raceway adapters on that arm."""
        if n is None:
            return 0.0
        reach = fit[id(n)][1]
        if id(n) in beyond:
            return reach + sum(mm for arm, mm in beyond[id(n)] if coincident(arm, u))
        if n.reduced() and carriers[w.name][1].outer_mm > min(n.widths) + _WIDER_MM:
            reach += carriers[w.name][1].outer_mm * _REDUCER_LENGTH_WIDTHS
        return reach

    links = _links(layout, carriers)
    cut_nodes = list(nodes.values())
    link_fit: dict[str, _LinkFit] = {}
    for lk in links:  # each riser's sweeps cut back both pathways at their own levels
        radius = max(sweep_radius(ways[n], *carriers[n], lk.point)[0]
                     for n in (lk.ends.name, lk.other.name))  # fmt: skip
        shared = _riser_size(lk, carriers)
        carrier, own = carriers[lk.ends.name]
        prod = shared or own
        made = size_slug(prod.width_mm, prod.depth_mm) if carrier == "raceway" else ""
        lf = link_fit[lk.base] = _link_fit(lk, radius, prod.depth_mm, made)
        for level in (lk.ends, lk.other):
            vn = _Node(lk.point, level.elevation_mm, level.service)
            fit[id(vn)] = (radius, lf.cut)
            if shared is not None:
                beyond[id(vn)] = [(lk.arms[level.name][0],
                                   _chain_mm(_chain(shared, carriers[level.name][1])))]  # fmt: skip
            cut_nodes.append(vn)
    foot_radius: dict[str, float] = {}
    for w in layout.pathways:
        if _rises(w, carriers):
            foot_radius[w.name] = radius = sweep_radius(w, *carriers[w.name])[0]
            vn = _Node(w.points[0], w.elevation_mm, w.service)
            fit[id(vn)] = (radius, radius + carriers[w.name][1].depth_mm / 2)
            cut_nodes.append(vn)
    offsets = _offset_adapters(layout, carriers) + _hand_reducers(layout, carriers)
    for c in offsets:  # one between runs off each other's centerline cuts both back
        for spot in {c.points[0][:2], *_ends_at(c)}:
            vn = _Node(spot, c.points[0][2], joins(c.service))
            fit[id(vn)] = (0.0, c.reach_mm)
            cut_nodes.append(vn)
    out: list[Component] = []
    short: list[tuple[str, str, float, float]] = []
    boxes = _pull_points(layout)  # conduit ends at a pull box, and starts again on its other side
    for w in layout.pathways:
        carrier, prod = carriers[w.name]
        if carrier == "jhook":
            out += _jhooks(layout, w, prod, _ceiling(layout, w.points[0], w.elevation_mm))
            continue
        size = prod.outer_mm
        section = section_length(w, carrier, prod)[0]
        for r, (a, b) in enumerate(pairwise(w.points), 1):
            ux, uy = _unit(a, b)
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            cuts: list[tuple[float, _Node | None]] = [(0.0, None), (length, None)]
            for n in cut_nodes:
                if n.service != joins(w.service) or abs(n.z - w.elevation_mm) > _EPS:
                    continue
                t = along(a, b, n.point)
                if t is not None:
                    cuts.append((min(max(t, 0.0), length), n))
            cuts += [
                (t, None)
                for p in boxes.get(w.name, ())
                if (t := along(a, b, p)) is not None and _EPS < t < length - _EPS
            ]
            cuts.sort(key=lambda c: (c[0], c[1] is None))
            merged: list[tuple[float, _Node | None]] = []
            for t, m in cuts:
                if merged and abs(merged[-1][0] - t) <= _EPS:
                    merged[-1] = (merged[-1][0], merged[-1][1] or m)
                else:
                    merged.append((t, m))
            pieces = list(pairwise(merged))
            for k, ((t0, n0), (t1, n1)) in enumerate(pieces, 1):
                s0 = t0 + cut(n0, w, (ux, uy))
                s1 = t1 - cut(n1, w, (-ux, -uy))
                key = run_key(w, r) if len(pieces) == 1 else f"{run_key(w, r)}:{k}"
                if s1 - s0 <= _EPS:
                    if s1 - s0 < -_EPS:
                        short.append((key, w.name, t1 - t0, (t1 - t0) - (s1 - s0)))
                    continue
                run = Component(key, "segment", w.name, carrier, prod,
                                (_pt(a[0] + ux * s0, a[1] + uy * s0, w.elevation_mm),
                                 _pt(a[0] + ux * s1, a[1] + uy * s1, w.elevation_mm)),
                                size, prod.depth_mm, w.service, arms=((ux, uy),))  # fmt: skip
                here = [
                    t for p in w.slack_at if (t := along(a, b, p)) is not None and s0 <= t <= s1
                ]
                if here and carrier == "raceway":
                    out += _with_slack(run, section, a, here, s0, s1)
                else:
                    out += _sections(run, section, a, (ux, uy), s0, s1, w.elevation_mm)
                out += _supports(
                    run,
                    w,
                    layout,
                    carrier,
                    prod,
                    _ceiling(layout, a, w.elevation_mm),
                    (n0 is not None, n1 is not None),
                    section,
                )
    for n in sorted(nodes.values(), key=lambda n: sorted(n.names)):
        kind, angle = n.kind()
        carrier, prod = max(n.carriers, key=lambda cp: cp[1].outer_mm)
        radius, reach = fit[id(n)]
        arms = _distinct(n.arms)
        widths = tuple(_r(max(wd for a, wd in zip(n.arms, n.widths, strict=True)
                              if abs(a[0] - u[0]) < 1e-6 and abs(a[1] - u[1]) < 1e-6))
                       for u in arms)  # fmt: skip
        key = "fitting:" + "+".join(sorted(n.names))
        if id(n) in ducts:
            out += _duct_fitting(n, key, radius, ducts[id(n)])
            continue
        if n.reduced():  # a bend at the narrower width, and a reducer on the wider run
            narrow = min(n.widths)
            carrier, prod = min(n.carriers, key=lambda cp: cp[1].outer_mm)
            out.append(Component(key, kind, n.pathways[0], carrier, prod,
                                 (_pt(n.point[0], n.point[1], n.z),), narrow, max(n.depths),
                                 n.service, tuple(arms), angle,
                                 pathways=tuple(sorted(n.pathways)), radius_mm=_r(radius),
                                 reach_mm=_r(reach),
                                 arm_widths_mm=tuple(_r(narrow) for _ in arms)))  # fmt: skip
            for u, wd in zip(arms, widths, strict=True):
                if wd <= _r(narrow) + _WIDER_MM:
                    continue
                wide = next(name for name, a in zip(n.pathways_of(), n.arms, strict=True)
                            if coincident(a, u))  # fmt: skip
                wc, wp = carriers[wide]
                length = wp.outer_mm * _REDUCER_LENGTH_WIDTHS
                at = reach + length / 2
                out.append(Component(f"{key}:reducer", "reducer", wide, wc, wp,
                                     (_pt(n.point[0] + u[0] * at, n.point[1] + u[1] * at,
                                          n.z),),
                                     wd, max(n.depths), n.service, (u, (-u[0], -u[1])),
                                     pathways=(wide,), reach_mm=_r(length / 2),
                                     arm_widths_mm=(wd, _r(narrow))))  # fmt: skip
            continue
        out.append(Component(key, kind, n.pathways[0],
                             carrier, prod, (_pt(n.point[0], n.point[1], n.z),), max(n.widths),
                             max(n.depths), n.service, tuple(arms), angle,
                             pathways=tuple(sorted(n.pathways)),
                             radius_mm=_r(radius) if kind in ("bend", "tee", "cross") else None,
                             reach_mm=_r(reach), arm_widths_mm=widths))  # fmt: skip
    out += offsets
    for lk in links:
        riser, gap = _vertical(lk, carriers, link_fit[lk.base])
        out += riser
        for c in [c for c in riser if c.kind == "riser"]:
            out += _riser_supports(layout, c, ways[c.pathway])
        if gap:
            short.append(gap)
    for name, radius in foot_radius.items():
        parts, gap = _foot_parts(ways[name], carriers, radius)
        out += parts
        for c in [c for c in parts if c.kind == "riser"]:
            out += _riser_supports(layout, c, ways[name])
        if gap:
            short.append(gap)
    from .raceways import exit_tubes

    served: dict[int, list[Pathway]] = {}

    def apart(w: Pathway, o: Pathway, p) -> bool:  # w's drop point clear of tray o
        gap = min(math.dist(p, _foot(p, a, b)) for a, b in pairwise(o.points))
        return gap >= (w.width_mm + o.width_mm) / 2

    dropping = drops(layout)
    over: dict[int, list[Pathway]] = {}  # the open trays over each rack
    for d in dropping:
        w = layout.pathways[d.index]
        if carriers[w.name][0] in DROPS_OUT and w.kind == "overhead":
            over.setdefault(d.rack, []).append(w)
    for d in dropping:
        # a waterfall on the first open tray over each rack, and on each other one beside it,
        # clear of the first (a second, diverse feed), and on a tray stacked over one of the
        # same service, as its cables fall past the edge of the lower; on a tray that passes over
        # one at an angle, beside the lower one; never on a tray that meets the first in a fitting
        # over the rack
        w = layout.pathways[d.index]
        carrier, prod = carriers[w.name]
        if carrier not in DROPS_OUT or w.kind != "overhead":
            continue
        p = layout.racks[d.rack]
        near = [o for o in over[d.rack] if o is not w and not apart(w, o, d.point)]
        lower = [o for o in near if _passes_over(w, o)]
        if not all(o in lower or _passes_over(o, w) or _falls_past(w, o, d.point)
                   for o in near if any(o is x for x in served.get(d.rack, ()))):  # fmt: skip
            continue
        leaves_at, widest = d.point, 300.0
        if lower:
            found = _beside_lower(w, p.box_mm, lower, d.point)
            if found is None:
                continue
            leaves_at, widest = found[0], min(found[1], widest)
        served.setdefault(d.rack, []).append(w)
        (fa, fb) = p.front_edge
        cx, cy = (fa[0] + fb[0]) / 2, (fa[1] + fb[1]) / 2
        under = next(((a, b) for a, b in pairwise(w.points)
                      if along(a, b, d.point) is not None), (w.points[0], w.points[1]))  # fmt: skip
        ux, uy = _unit(*under)
        nx, ny = -uy, ux  # a normal; point it at the rack's front, outward when right over it
        end = _free_end(layout, w, d.point, (cx, cy))
        if end is not None:  # the tray stops at the rack: the waterfall across its end
            nx, ny = end
            rk = rack_key(layout, p)
            last = _end_piece(w)
            leaves = (last,) if last else _exit(w, carrier, prod)
            turns = _r(sweep_radius(w, carrier, prod)[0]) if last == "end-elbow" else None
            out.append(Component(f"waterfall:{rk.removeprefix('rack:')}:{w.name}", "waterfall",
                                 w.name, carrier, prod,
                                 (_pt(d.point[0], d.point[1], w.elevation_mm),),
                                 _exit_width_mm(() if last else leaves, prod.outer_mm, prod),
                                 prod.depth_mm, w.service, arms=((nx + 0.0, ny + 0.0),),
                                 mount=rk, fitted=leaves, radius_mm=turns))  # fmt: skip
            continue
        side = (cx - d.point[0]) * nx + (cy - d.point[1]) * ny
        if abs(side) <= _EPS:
            from ..spaces.floor import FACINGS

            fx, fy = FACINGS[p.facing]
            side = fx * nx + fy * ny
        if side < 0:
            nx, ny = -nx, -ny
        h = prod.outer_mm / 2
        # toward the front, unless the cabinet's box stops short of that edge of the tray and
        # reaches the other: a cabinet barely under the tray takes the edge over its top (#657)
        x0, y0, x1, y1 = p.box_mm
        ends = [(x - d.point[0]) * nx + (y - d.point[1]) * ny
                for x in (x0, x1) for y in (y0, y1)]  # fmt: skip
        lo, hi = min(ends), max(ends)
        if not lo - _EPS <= h <= hi + _EPS and lo - _EPS <= -h <= hi + _EPS:
            nx, ny = -nx, -ny
        rk = rack_key(layout, p)
        leaves = _exit(w, carrier, prod)
        if "bottom-drop-out" in w.fitted or "downspout" in leaves:
            h = 0.0  # in the middle of the tray
        beside = _over_managers(p, under, leaves_at, (nx, ny), h) if h and not (lower or leaves) \
            else []  # fmt: skip
        out += [Component(f"waterfall:{rk.removeprefix('rack:')}:{w.name}/{name}", "waterfall",
                          w.name, carrier, prod,
                          (_pt(x + nx * h, y + ny * h, w.elevation_mm),), _r(wide), prod.depth_mm,
                          w.service, arms=((nx + 0.0, ny + 0.0),), mount=rk)
                for name, (x, y), wide in beside]  # fmt: skip
        if beside:
            continue
        out.append(Component(f"waterfall:{rk.removeprefix('rack:')}:{w.name}", "waterfall",
                             w.name, carrier, prod,
                             (_pt(leaves_at[0] + nx * h, leaves_at[1] + ny * h,
                                  w.elevation_mm),),
                             _exit_width_mm(_exit(w, carrier, prod), min(prod.outer_mm, widest),
                                            prod),
                             prod.depth_mm, w.service,
                             arms=((nx + 0.0, ny + 0.0),), mount=rk,
                             fitted=leaves if h or leaves else ("bottom-drop-out",)))  # fmt: skip
    where = {slug: row["on"] for slug, row in accessories().items()}
    fitted = {w.name: _fitted(w, carriers[w.name][0]) for w in layout.pathways}
    along_it = {
        name: tuple(s for s in slugs if where[s] in ALONG) for name, slugs in fitted.items()
    }
    racks = {rack_key(layout, p): p for p in layout.racks}
    from .fitting_supports import fitting_supports

    out = [replace(c, tubes=exit_tubes(c, racks[c.mount]))
           if c.kind == "waterfall" and c.carrier == "raceway" else c for c in out]  # fmt: skip
    out = _rods_clear(out)
    out = [replace(c, fitted=along_it[c.pathway]) if along_it[c.pathway] and c.kind not in _PLAIN
           else c for c in out]  # fmt: skip
    hinges = {"fitting:" + "+".join(sorted(n.names)) for n in nodes.values() if _hinged(n, ways)}
    out = [replace(c, fitted=(*c.fitted, "hinged-splice")) if c.key in hinges else c for c in out]
    cuts_in = {"fitting:" + "+".join(sorted(n.names)) for n in nodes.values() if n.cut_in}
    out = [replace(c, fitted=(*c.fitted, "cut-in-tee")) if c.key in cuts_in else c for c in out]
    made_of = {name for name, slugs in fitted.items() if BEND_SEGMENTS in slugs}
    out = [replace(c, fitted=(*c.fitted, BEND_SEGMENTS)) if c.pathway in made_of
           and c.kind in ("vertical-outside-bend", "vertical-inside-bend") else c
           for c in out]  # fmt: skip
    bridged = {name for name, slugs in fitted.items() if BRIDGE in slugs}
    out = [_with_bridge(c) if bridged.intersection(c.pathways) else c for c in out]
    met = [(*n.point, n.z) for n in cut_nodes]
    met += [c.points[0] for c in out if c.kind == "waterfall"]
    for w in layout.pathways:
        boxed = (_box_connectors(layout, w, *carriers[w.name])
                 if BOX_CONNECTOR in fitted[w.name] else [])  # fmt: skip
        into = {(c.pathway, c.mount) for c in boxed}  # its cables go straight in, over no lip
        out = [c for c in out if c.kind != "waterfall" or (c.pathway, c.mount) not in into]
        out += boxed
        met += [c.points[0] for c in boxed]
        if any(a in END_PIECES and a != BOX_CONNECTOR for a in fitted[w.name]):
            start = [(*w.points[0], w.elevation_mm)] if w.name in foot_radius else []
            out += _open_ends(w, *carriers[w.name], [*met, *start])
    out = _clear_hangers(out, layout.pathways, layout.pathways)
    return _one_hook_each(layout, [*out, *fitting_supports(layout, out)]), short


_PLAIN = (
    "support",
    "riser-support",
    "jhook",
    "waterfall",
    "connector",
    *END_PIECES,
)  # nothing fits along these


def _rods_clear(parts: list[Component]) -> list[Component]:
    """The brackets on a rod turned, where they must be, so that the rod beside a raceway, or the
    strap of a C-bracket, is on the side away from the nearest exit of its run."""
    beside = {s.slug for s in _tray_supports() if s.mount in ("rod", "c")}
    out = []
    for c in parts:
        if c.kind != "support" or c.mount not in beside:
            out.append(c)
            continue
        (x, y, _), (ux, uy) = c.points[0], c.arms[0]
        sides = [(math.dist((x, y), f.points[0][:2]), uy * f.arms[0][0] - ux * f.arms[0][1])
                 for f in parts if f.kind == "waterfall" and f.pathway == c.pathway]  # fmt: skip
        near = min((s for s in sides if abs(s[1]) > 0.5), default=(0.0, 0.0))
        out.append(replace(c, arms=((-ux + 0.0, -uy + 0.0),)) if near[1] > 0 else c)
    return out


def _free_end(layout: Layout, w: Pathway, at, toward) -> tuple[float, float] | None:
    """The outward direction of ``w``'s end at ``at`` when that end meets no other pathway
    and ``toward`` (a rack's front) lies beyond it, so the cables drop off the end; else
    None."""
    for end, prev in ((w.points[-1], w.points[-2]), (w.points[0], w.points[1])):
        if math.dist(end, at) > SNAP_MM:
            continue
        ux, uy = _unit(prev, end)
        if (toward[0] - end[0]) * ux + (toward[1] - end[1]) * uy <= _EPS:
            return None
        for o in layout.pathways:
            if o is not w and any(along(a, b, end) is not None for a, b in pairwise(o.points)):
                return None
        return ux, uy
    return None


def _across_end(w: Pathway | None, c: Component) -> bool:
    """Whether waterfall ``c`` lies across an end of ``w``, facing out along it."""
    if w is None or len(w.points) < 2:
        return False
    for end, prev in ((w.points[-1], w.points[-2]), (w.points[0], w.points[1])):
        ux, uy = _unit(prev, end)
        ax, ay = c.arms[0]
        if (math.dist(end, c.points[0][:2]) <= SNAP_MM and abs(ux * ay - uy * ax) <= PARALLEL
                and ux * ax + uy * ay > 0):  # fmt: skip
            return True
    return False


_RUNWAY_FIT_MM = 10.0  # how far off its height a raceway's plate on a ladder rack may be
ROD_CLEARANCE_MM = 25.0  # between a hanger rod and the waterfall beside it
SPLICE_MM = 200.0  # how long the plates that splice two lengths of tray are, for drawing
WATERFALL_LIP_MM = 100.0  # how far a waterfall's curved lip reaches past the tray edge (4 in)
LEAST_WATERFALL_MM = 100.0  # the narrowest waterfall fitted beside a tray under it (4 in)


def _tray_supports() -> tuple:
    from .tray_supports import supports

    return supports()


def _keeps_span(q: float, before: float | None, after: float | None, span: float) -> bool:
    """A support at ``q`` leaves no gap over ``span`` to its neighbors at ``before``, ``after``."""
    return ((before is None or q - before <= span + _EPS)
            and (after is None or after - q <= span + _EPS))  # fmt: skip


def _shut_by(c: Component, over: Sequence[Pathway], a: tuple[float, float], beside_mm: float
             ) -> list[tuple[float, float]]:  # fmt: skip
    """The stretches of support ``c``'s run, from ``a`` on, where its rods would go up within
    ``beside_mm`` of a pathway of ``over``. One that goes the same way is left out: a support
    can't get past it, and ``planning.floor.overhead`` says so."""
    (ux, uy), (x, y, _) = c.arms[0], c.points[0]
    middle = (y - a[1]) * ux - (x - a[0]) * uy
    reach = c.width_mm / 2 + OVERHANG_MM
    out = []
    for o in over:
        for (p, q), (x0, y0, x1, y1) in zip(pairwise(o.points), o.boxes(), strict=True):
            vx, vy = _unit(p, q)
            if abs(ux * vy - uy * vx) <= PARALLEL:
                continue
            at = [(i - a[0], j - a[1]) for i in (x0, x1) for j in (y0, y1)]
            off = [j * ux - i * uy - middle for i, j in at]
            if min(off) < reach and max(off) > -reach:
                ts = [i * ux + j * uy for i, j in at]
                out.append((min(ts) - beside_mm, max(ts) + beside_mm))
    return out


def _clear_hangers(parts: list[Component], pathways: Sequence[Pathway],
                   over: Sequence[Pathway]) -> list[Component]:  # fmt: skip
    """Supports of ``pathways`` moved along their run, the least distance, so their hanger rods
    miss the waterfalls on the tray's edges and whatever in ``over`` passes over it at an angle.
    Where a move leaves more than a span between two supports, one more goes between them. One with
    no room either side stays, for ``check_supports`` and ``planning.floor.overhead`` to report."""
    from ..geometry.plan import boxes_overlap

    falls: dict[str, list[Component]] = {}
    for c in parts:
        if c.kind == "waterfall":
            falls.setdefault(c.pathway, []).append(c)
    above: dict[str, list[Pathway]] = {}
    for w in pathways:
        if w.kind == "overhead":
            high = [o for o in over if o.kind == "overhead" and o is not w and _clear_over(o, w)]
            if found := [
                o for o in high if any(boxes_overlap(p, q) for p in w.boxes() for q in o.boxes())
            ]:
                above[w.name] = found  # fmt: skip
    if not falls and not above:
        return parts
    most = {w.name: w.support_mm or math.inf for w in pathways}
    spans: dict[str, tuple[float, float, tuple[float, float]]] = {}
    for c in parts:
        if c.kind == "segment":
            head, _, tail = c.key.rpartition(":")
            run = head if tail[:1] == "s" and tail[1:].isdigit() else c.key  # a section
            (x0, y0, _), (x1, y1, _) = c.points
            lo, hi, a = spans.get(run, (math.inf, -math.inf, (x0, y0)))
            ux, uy = c.arms[0]
            t0, t1 = sorted(((x0 - a[0]) * ux + (y0 - a[1]) * uy,
                             (x1 - a[0]) * ux + (y1 - a[1]) * uy))  # fmt: skip
            spans[run] = (min(lo, t0), max(hi, t1), a)
    placed: dict[str, list[Component]] = {}
    extra: dict[str, int] = {}  # supports added to a run, numbered after its own
    crossed: set[str] = set()  # the runs with a support moved out from under another pathway
    for c in parts:
        if c.kind == "support":
            placed.setdefault(c.key.rsplit(":support:", 1)[0], []).append(c)
    out = []
    moved = {"trapeze", *(s.slug for s in _tray_supports() if s.mount in ("rod", "c"))}
    for c in parts:
        if (c.kind != "support" or c.mount not in moved or c.key.startswith("riser:")
                or (c.pathway not in falls and c.pathway not in above)):  # fmt: skip
            out.append(c)
            continue
        run = c.key.rsplit(":support:", 1)[0]
        ux, uy = c.arms[0]
        lo, hi, a = spans.get(run, (-math.inf, math.inf, c.points[0][:2]))
        t = (c.points[0][0] - a[0]) * ux + (c.points[0][1] - a[1]) * uy
        blocked = []
        for f in falls.get(c.pathway, ()):
            fx, fy, _ = f.points[0]
            ft = (fx - a[0]) * ux + (fy - a[1]) * uy
            off = (
                -(fx - a[0]) * uy
                + (fy - a[1]) * ux
                - (-(c.points[0][0] - a[0]) * uy + (c.points[0][1] - a[1]) * ux)
            )
            if abs(off) > c.width_mm / 2 + f.width_mm:  # on another run of the pathway
                continue
            blocked.append((ft - f.width_mm / 2 - ROD_CLEARANCE_MM,
                            ft + f.width_mm / 2 + ROD_CLEARANCE_MM))  # fmt: skip
        higher = above.get(c.pathway, ())
        through = _shut_by(c, higher, a, ROD_CLEARANCE_MM)
        if not any(b0 < t < b1 for b0, b1 in blocked + through):
            out.append(c)
            continue
        if any(b0 < t < b1 for b0, b1 in through):
            crossed.add(run)
        # out from under one, it goes clear of the strut that holds that one too
        shut = (_shut_by(c, higher, a, OVERHANG_MM + 2 * ROD_CLEARANCE_MM)
                if run in crossed else through)  # fmt: skip
        blocked += shut
        free = [q for b in blocked for q in b
                if lo <= q <= hi and not any(b0 < q < b1 for b0, b1 in blocked)]  # fmt: skip
        if not free:
            out.append(c)
            continue
        span = c.product.span_m * 1000
        if run in crossed:
            span = min(span, most[c.pathway])
        others = [(o.points[0][0] - a[0]) * ux + (o.points[0][1] - a[1]) * uy
                  for o in placed.get(run, ()) if o is not c]  # fmt: skip
        before = max((o for o in others if o < t), default=None)
        after = min((o for o in others if o > t), default=None)

        q = min(free, key=lambda q: (not _keeps_span(q, before, after, span), abs(q - t)))
        dx, dy = ux * (q - t), uy * (q - t)
        there = replace(c, points=tuple(_pt(x + dx, y + dy, z) for x, y, z in c.points))
        out.append(there)
        if run in crossed:  # the next one is judged by where this one went
            placed[run] = [there if o is c else o for o in placed[run]]
        if _keeps_span(q, before, after, span):
            continue
        # no room either way within a span of its neighbors: one more support in the gap
        lo_n, hi_n = (before, q) if before is not None and q - before > span + _EPS else (q, after)
        if lo_n is None or hi_n is None:
            continue
        mid = (lo_n + hi_n) / 2
        if any(b0 < mid < b1 for b0, b1 in blocked):
            mid = min((v for b in blocked for v in b if lo_n < v < hi_n
                       and not any(b0 < v < b1 for b0, b1 in blocked)),
                      key=lambda v: abs(v - mid), default=mid)  # fmt: skip
        if any(b0 < mid < b1 for b0, b1 in shut):
            continue
        n = len(placed[run]) + extra.get(run, 0) + 1
        extra[run] = extra.get(run, 0) + 1
        dx, dy = ux * (mid - t), uy * (mid - t)
        out.append(
            replace(
                c,
                key=f"{run}:support:{n}",
                points=tuple(_pt(x + dx, y + dy, z) for x, y, z in c.points),
            )
        )
    return out


def _arc(o, r: float, p, q, step_deg: float) -> list[tuple[float, float]]:
    """Points along the shorter arc round ``o`` at radius ``r`` from toward ``p`` to toward
    ``q``, ends included."""
    a0 = math.atan2(p[1] - o[1], p[0] - o[0])
    a1 = math.atan2(q[1] - o[1], q[0] - o[0])
    sweep = (a1 - a0 + math.pi) % (2 * math.pi) - math.pi
    n = max(1, math.ceil(abs(math.degrees(sweep)) / step_deg))
    return [(o[0] + r * math.cos(a0 + sweep * i / n), o[1] + r * math.sin(a0 + sweep * i / n))
            for i in range(n + 1)]  # fmt: skip


def _meet(p, u, q, v):
    """Where the line through p along u meets the line through q along v; None if parallel."""
    den = u[0] * v[1] - u[1] * v[0]
    if abs(den) < PARALLEL:
        return None
    t = ((q[0] - p[0]) * v[1] - (q[1] - p[1]) * v[0]) / den
    return p[0] + u[0] * t, p[1] + u[1] * t


def fitting_outline(c: Component, step_deg: float = 7.5) -> tuple[
        tuple[tuple[float, float], ...], tuple[tuple[tuple[float, float], ...], ...]]:  # fmt: skip
    """A bend's, tee's or cross's outline in plan, swept round its inside radius, and its
    side edges (the rails of a ladder tray): each from one arm's mouth to the next arm's,
    leaving the mouths open where the segments join. Arcs are drawn as chords of at most
    ``step_deg``. A bend's outer edge sweeps round the same center as its inner one.

    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000)))
    >>> lay.pathways.append(Pathway("T", ((500, 500), (5500, 500), (5500, 3500)), 304.8))
    >>> bend = components(lay)[-1]
    >>> outline, edges = fitting_outline(bend)
    >>> len(edges), [tuple(round(v) for v in pt) for pt in (edges[0][0], edges[0][-1])]
    (2, [(5348, 957), (5043, 652)])
    """
    if c.arm_offsets_mm:
        return _offset_outline(c)
    p = c.points[0][:2]
    h = c.width_mm / 2
    radius = c.radius_mm or 0.0
    reach = c.reach_mm or (SPLICE_MM / 2 if c.kind == "connector" else h)
    half_of = dict(zip(c.arms, (w / 2 for w in c.arm_widths_mm), strict=False))
    reach_of = dict(zip(c.arms, c.arm_reaches_mm, strict=False))
    arms = sorted(c.arms, key=lambda u: math.atan2(u[1], u[0]))
    k = len(arms)
    edges: list[tuple[tuple[float, float], ...]] = []
    outline: list[tuple[float, float]] = []
    inner_center = None
    if c.kind == "bend" and k == 2 and radius > 0:
        u, v = arms
        bis = _unit((0, 0), (u[0] + v[0], u[1] + v[1]))
        half_gap = math.acos(max(-1.0, min(1.0, u[0] * v[0] + u[1] * v[1]))) / 2
        inner_center = (p[0] + bis[0] * (radius + h) / math.sin(half_gap),
                        p[1] + bis[1] * (radius + h) / math.sin(half_gap))  # fmt: skip
    for i in range(k):
        u, v = arms[i], arms[(i + 1) % k]
        nu, nv = (-u[1], u[0]), (-v[1], v[0])  # each arm's left
        hu, hv = half_of.get(u, h), half_of.get(v, h)
        ru, rv = reach_of.get(u, reach), reach_of.get(v, reach)
        mouth_u = (p[0] + u[0] * ru + nu[0] * hu, p[1] + u[1] * ru + nu[1] * hu)
        mouth_v = (p[0] + v[0] * rv - nv[0] * hv, p[1] + v[1] * rv - nv[1] * hv)
        gap = (math.atan2(v[1], v[0]) - math.atan2(u[1], u[0])) % (2 * math.pi)
        if k == 1:
            gap = 2 * math.pi
        edge: list[tuple[float, float]]
        if abs(gap - math.pi) < 1e-3:  # straight through, the far side of a tee
            edge = [mouth_u, mouth_v]
        elif gap < math.pi:  # an inside corner, swept round the radius
            eu = (p[0] + nu[0] * hu, p[1] + nu[1] * hu)
            ev = (p[0] - nv[0] * hv, p[1] - nv[1] * hv)
            corner = _meet(eu, u, ev, v)
            if corner is None or radius <= 0:
                edge = [mouth_u, corner or p, mouth_v]
            else:
                d = radius / math.tan(gap / 2)
                tu = (corner[0] + u[0] * d, corner[1] + u[1] * d)
                tv = (corner[0] + v[0] * d, corner[1] + v[1] * d)
                bis = _unit((0, 0), (u[0] + v[0], u[1] + v[1]))
                off = radius / math.sin(gap / 2)
                o = (corner[0] + bis[0] * off, corner[1] + bis[1] * off)
                edge = [mouth_u, *_arc(o, radius, tu, tv, step_deg), mouth_v]
        elif inner_center is not None:  # a bend's outside, round the inner sweep's center
            turned = (radius + h) * math.tan((gap - math.pi) / 2)  # where its curve starts
            more = reach - turned if reach - turned > _EPS else 0.0
            start = (mouth_u[0] - u[0] * more, mouth_u[1] - u[1] * more)
            stop = (mouth_v[0] - v[0] * more, mouth_v[1] - v[1] * more)
            edge = _arc(inner_center, radius + 2 * h, start, stop, step_deg)
            if more:
                edge = [mouth_u, *edge, mouth_v]
        else:  # a square bend's outside corner
            eu = (p[0] + nu[0] * hu, p[1] + nu[1] * hu)
            ev = (p[0] - nv[0] * hv, p[1] - nv[1] * hv)
            corner = _meet(eu, u, ev, v)
            edge = [mouth_u, corner, mouth_v] if corner is not None else [mouth_u, mouth_v]
        edge = [(_r(x), _r(y)) for x, y in edge]
        edges.append(tuple(edge))
        outline += edge
    return tuple(outline), tuple(edges)


def _offset_outline(c: Component) -> tuple[
        tuple[tuple[float, float], ...], tuple[tuple[tuple[float, float], ...], ...]]:  # fmt: skip
    """An offset adapter's outline and its two sides, from its narrower end to its wider one, and on
    a dual one the edge of the notch between its narrower ends."""
    ux, uy = c.arms[0]
    spans = [(m, w / 2) for m, w in zip(c.mouths(), c.arm_widths_mm, strict=True)]
    (wide, half), near = spans[-1], spans[:-1]

    def beside(at: tuple[float, float], by: float) -> tuple[float, float]:
        return _r(at[0] - uy * by), _r(at[1] + ux * by)

    one = (beside(near[0][0], -near[0][1]), beside(wide, -half))
    other = (beside(wide, half), beside(near[-1][0], near[-1][1]))
    if len(near) < 2:
        return (*one, *other), (one, other)
    (p, hp), (q, hq) = near[0], near[-1]
    a, b = beside(p, hp), beside(q, -hq)
    half = math.dist(a, b) / 2
    x, y = (a[0] + b[0]) / 2 - ux * c.reach_mm / 3, (a[1] + b[1]) / 2 - uy * c.reach_mm / 3
    round_ = [(math.cos(t), math.sin(t)) for t in (math.pi * i / 12 for i in range(13))]
    notch = (b, *((_r(x + (-uy * co - ux * si) * half), _r(y + (ux * co - uy * si) * half))
                  for co, si in round_), a)  # fmt: skip
    return (*one, *other, *notch), (one, other, notch)


def centerline(c: Component, step_deg: float = 7.5) -> tuple[tuple[float, float], ...]:
    """The plan centerline of a swept bend, from its first arm's mouth to its second's, its arc
    drawn as chords of at most ``step_deg``.

    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000)))
    >>> lay.pathways.append(Pathway("C", ((500, 500), (5500, 500), (5500, 3500)),
    ...                             product="conduit:emt-27"))
    >>> line = centerline(components(lay)[-1])
    >>> [tuple(round(v) for v in p) for p in (line[0], line[-1])]
    [(5195, 500), (5500, 805)]
    """
    x, y = c.points[0][:2]
    u, v = c.arms
    a, b = ((x + d[0] * c.reach_mm, y + d[1] * c.reach_mm) for d in (u, v))
    o = _meet(a, (-u[1], u[0]), b, (-v[1], v[0]))
    if o is None:
        return a, b
    return tuple(_arc(o, math.dist(o, a), a, b, step_deg))


def vertical_outline(c: Component, *, step_deg: float = 7.5,
                     band: tuple[float, float] | None = None) -> tuple[
        tuple[tuple[float, float], ...], ...]:  # fmt: skip
    """A vertical bend's or vertical tee's side view: for each of its arms, the sweep
    (a quarter turn, or 30, 45 or 60 degrees in an offset) between the arm and the riser, as
    a ring of (along, up) points in mm from the fitting's point at its level's underside,
    ``along`` measured out along the arm. The sweep turns
    round ``radius_mm`` on the inside: the tray's bottom for an outside bend (down), its top
    for an inside bend (up), through ``angle_deg``. Arcs are drawn as chords of at
    most ``step_deg``, or as the straight segments the bend is made of. ``band`` gives only the
    part between two heights above the tray's bottom, such as its bottom sheet.

    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> lay = Layout(Floor("TR", rect(0, 0, 6000, 4000), ceiling_mm=3500))
    >>> lay.pathways += [Pathway("Upper", ((500, 1000), (3000, 1000)), 304.8, 3000),
    ...                  Pathway("Lower", ((3000, 1000), (5500, 1000)), 304.8, 2000)]
    >>> top = next(c for c in components(lay) if c.key.endswith(":top"))
    >>> top.kind, top.vertical, top.radius_mm, top.reach_mm
    ('vertical-outside-bend', 'down', 304.8, 354.8)
    >>> ring = vertical_outline(top)[0]
    >>> ring[0], ring[-1]
    ((354.8, 0.0), (354.8, 100.0))
    """
    radius = c.radius_mm or 0.0
    d = c.depth_mm
    sign = 1.0 if c.vertical == "up" else -1.0
    rise = radius + d / 2 if c.sloped or c.carrier == "raceway" else c.reach_mm  # its centerline
    a0 = -sign * math.pi / 2
    turn = -sign * math.radians(90.0 if c.angle_deg is None else c.angle_deg)
    leg = 0.0  # a raceway's elbow goes on straight at both ends of its curve
    if c.carrier == "raceway":
        leg = c.reach_mm - rise * math.tan(abs(turn) / 2)
    cx, cz = c.reach_mm - leg, d / 2 + sign * rise
    n = max(1, math.ceil(abs(math.degrees(turn)) / step_deg))
    if BEND_SEGMENTS in c.fitted:
        n = segment_count(c)
    angles = [a0 + turn * i / n for i in range(n + 1)]
    b0, b1 = band or (0.0, d)
    lo, hi = radius + b0, radius + b1
    if sign > 0:  # the bottom sweeps round the outside: start the ring at the bottom
        lo, hi = radius + d - b0, radius + d - b1
    ring: list[tuple[float, float]] = []
    for r, way in ((lo, 1), (hi, -1)):
        side = [(cx + r * math.cos(a), cz + r * math.sin(a)) for a in angles]
        if leg > _EPS:
            out, up = -math.cos(turn), sign * math.sin(abs(turn))
            side = [(side[0][0] + leg, side[0][1]), *side,
                    (side[-1][0] + leg * out, side[-1][1] + leg * up)]  # fmt: skip
        ring += side[::way]
    one = tuple((_r(u), _r(v)) for u, v in ring)
    return tuple(one for _ in c.arms)


def runs(parts: Sequence[Component]) -> list[Component]:
    """The parts with each straight run's sections joined back into one ``segment`` keyed as
    the run (``pathway:Tray:1`` for ``pathway:Tray:1:s1`` to ``:s3``), for work that follows a
    run rather than the pieces it is bought in, such as fill (``pathways.routing``)."""
    out: list[Component] = []
    for c in parts:
        base, _, last = c.key.rpartition(":")
        if c.kind != "segment" or not (last.startswith("s") and last[1:].isdigit()):
            out.append(c)
        elif last == "s1":
            out.append(replace(c, key=base))
        else:
            prev = out[-1]
            out[-1] = replace(prev, points=(prev.points[0], c.points[1]))
    return out


def _pull_points(layout: Layout) -> dict[str, list[tuple[float, float]]]:
    """Where each conduit's pull boxes stand on the plan, by the conduit's name."""
    from .drops import PullBox

    out: dict[str, list[tuple[float, float]]] = {}
    for b in getattr(layout, "pathway_items", ()):
        if isinstance(b, PullBox):
            out.setdefault(b.pathway, []).append((b.x_mm, b.y_mm))
    return {w.name: out[w.name] for w in layout.pathways
            if w.name in out and carrier_of(w)[0] == "conduit"}  # fmt: skip


def _with_slack(run: Component, section: float | None, a, places: Sequence[float], s0: float,
                s1: float) -> list[Component]:  # fmt: skip
    """A straight run of raceway with a slack section centered at each of ``places`` along it, moved
    in from its ends and clear of the one before, and stock lengths between them. One with no room
    left is not there, for ``raceways.check`` to report."""
    from .raceways import slack_section

    made = slack_section()
    long, (ux, uy), z = made.length_mm, run.arms[0], run.points[0][2]
    pieces: list[tuple[float, float, bool]] = []
    at = s0

    def plain(end: float) -> None:
        nonlocal at
        while end - at > _EPS:
            to = end if not section else min(at + section, end)
            pieces.append((at, to, False))
            at = to

    for t in sorted(places):
        start = max(min(t - long / 2, s1 - long), at)
        if start + long > s1 + _EPS:
            continue
        plain(start)
        pieces.append((start, start + long, True))
        at = start + long
    plain(s1)

    def on(t: float) -> Point3:
        return _pt(a[0] + ux * t, a[1] + uy * t, z)

    return [replace(run, key=run.key if len(pieces) == 1 else f"{run.key}:s{i}",
                    points=(on(t0), on(t1)),
                    spools=tuple(on(t0 + v) for v in made.spools_mm) if slack else ())
            for i, (t0, t1, slack) in enumerate(pieces, 1)]  # fmt: skip


def _sections(run: Component, section: float | None, a, u, s0: float, s1: float,
              z: float) -> list[Component]:  # fmt: skip
    """A straight run cut into stock-length sections from its start, the last one shorter;
    one piece, keyed as the run, when it is no longer than a section."""
    length = s1 - s0
    if section is None or section <= 0 or length <= section + _EPS:
        return [run]
    n = math.ceil(length / section - _EPS / section)
    out = []
    for i in range(n):
        t0, t1 = s0 + i * section, min(s0 + (i + 1) * section, s1)
        out.append(Component(f"{run.key}:s{i + 1}", "segment", run.pathway, run.carrier,
                             run.product, (_pt(a[0] + u[0] * t0, a[1] + u[1] * t0, z),
                                           _pt(a[0] + u[0] * t1, a[1] + u[1] * t1, z)),
                             run.width_mm, run.depth_mm, run.service, arms=run.arms))  # fmt: skip
    return out


TRAPEZE_OVERHANG_MM = OVERHANG_MM  # how far a trapeze bar reaches past the tray each side, typical
ROD_INSET_MM = INSET_MM  # a hanger rod's distance in from the bar's end, typical


def rods(c: Component) -> list[tuple[float, float]]:
    """Where a trapeze support's two hanger rods are, in plan, or the one of a center hanger or a
    raceway's bracket, or a wire rope support's two ropes; none for a support that hangs from
    nothing."""
    if c.kind != "support" or len(c.points) < 2:
        return []
    p = c.points[0][:2]
    if c.mount != "trapeze":
        from .tray_supports import rods_at

        return [at for at, _ in rods_at(c)]
    u = c.arms[0] if c.arms else (1.0, 0.0)
    n = (u[1], -u[0])
    reach = c.width_mm / 2 + TRAPEZE_OVERHANG_MM - ROD_INSET_MM
    return [(p[0] + n[0] * reach, p[1] + n[1] * reach), (p[0] - n[0] * reach, p[1] - n[1] * reach)]


def check_supports(layout: Layout, parts: Sequence[Component] | None = None, *,
                   share: bool = False) -> list:  # fmt: skip
    """Supports that clash or are missing, as ``ictdesign.problems.Problem`` warnings.

    Five kinds:

    * ``support-clash``: the hanger rod of a trapeze or a center hanger that runs through an
      overhead keepout (a light, a sprinkler head, a duct, a beam), through another pathway above
      the tray it holds, between the tray and the ceiling, or through a waterfall on the tray's
      edge (supports are moved off waterfalls where the run has room, so this flags one that has
      none);
    * ``support-fitting``: an overhead bend, tee or cross with no support within
      2 ft (18 in for a basket tray 24 in wide or more) of the fitting on one of its runs;
    * ``support-span``: supports further apart than the run's support span;
    * ``support-end``: a run's free end with no support within reach of it (2 ft for tray,
      3 ft for conduit);
    * ``support-splice``: a splice between sections more than a quarter span from a support;
    * ``support-stand``: a floor stand under a raised floor that lands within a rack's
      footprint, or on a perforated tile (``Floor.perforated``), where it can't be set.

    The rules and their sources are in ``data/support_rules.toml`` (``support_rules``).

    Parameters
    ----------
    layout
        The floor layout.
    parts
        Its pathway components; ``components(layout)`` by default.
    share
        Check the rods of ``pathways.trapezes.trapezes(layout, share=True)``: pathways that
        line up hang from one trapeze, so its rods pass them all.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from ..geometry.plan import inside
    from ..problems import Problem
    from .fitting_supports import fitting_rule, without_support
    from .trapezes import trapezes

    parts = components(layout) if parts is None else list(parts)
    ways = {w.name: w for w in layout.pathways}
    out = []
    by_key = {c.key: c for c in parts}
    # Each: a support, the pathways it holds, the top of its rods, and where they are. A shared
    # trapeze's lowest tray is the one its rods run furthest past.
    hangers = [(min((by_key[h.key] for h in hung.holds), key=lambda c: c.points[1][2]),
                {h.pathway for h in hung.holds}, max(h.top_mm for h in hung.frame.hangers),
                hung.rods) for hung in trapezes(layout, parts, share=share)]  # fmt: skip
    hangers += [(c, {c.pathway}, c.points[0][2], rods(c)) for c in parts
                if c.kind == "support" and c.mount != "trapeze" and rods(c)]  # fmt: skip
    for c, held, top, at in hangers:
        lo = c.points[1][2] + c.depth_mm
        for q in at:
            for k in layout.floor.keepouts:
                if k.on_floor or not inside(q, k.outline):
                    continue
                k_top = top if k.z_max_mm is None else k.z_max_mm
                if k.z_min_mm < top - _EPS and k_top > lo + _EPS:
                    out.append(Problem("support-clash", f"A hanger rod of {c.key} runs through "
                                       f"{k.name} ({k.kind}): move the support along the "
                                       "tray or hang it from a bridge across.",
                                       (c.key, k.name), "warning"))  # fmt: skip
            for w in layout.pathways:
                if w.name in held or w.kind != "overhead":
                    continue
                if not lo + _EPS < w.elevation_mm < top - _EPS:
                    continue
                if any(b[0] <= q[0] <= b[2] and b[1] <= q[1] <= b[3] for b in w.boxes()):
                    out.append(Problem("support-clash", f"A hanger rod of {c.key} runs through "
                                       f"{w.name} above {c.pathway}: move the support, or hang "
                                       "both from one multi-tier trapeze.", (c.key, w.name),
                                       "warning"))  # fmt: skip
            for f in parts:
                if f.kind != "waterfall" or f.pathway not in held:
                    continue
                (fx, fy, _), (nx, ny) = f.points[0], f.arms[0]
                out_mm = (q[0] - fx) * nx + (q[1] - fy) * ny
                side_mm = -(q[0] - fx) * ny + (q[1] - fy) * nx
                if (-ROD_CLEARANCE_MM <= out_mm <= WATERFALL_LIP_MM + ROD_CLEARANCE_MM
                        and abs(side_mm) < f.width_mm / 2 + ROD_CLEARANCE_MM):  # fmt: skip
                    out.append(Problem("support-clash", f"A hanger rod of {c.key} runs "
                                       f"through {f.key}: move the support along the tray.",
                                       (c.key, f.key), "warning"))  # fmt: skip
    sup = [c for c in parts if c.kind == "support"]
    reducers: dict[str, list[Component]] = {}
    for c in parts:
        base, mark, _ = c.key.rpartition(":reducer")
        if c.kind == "reducer" and mark:
            reducers.setdefault(base, []).append(c)
    for c in parts:
        if c.kind not in ("bend", "tee", "cross") or c.carrier in ("conduit", "jhook"):
            continue
        if not any(ways[n].kind == "overhead" for n in c.pathways if n in ways):
            continue
        p = c.points[0][:2]
        h = max(c.reach_mm, c.width_mm / 2)  # where the fitting ends along each arm
        rule = fitting_rule(c)
        within_mm = in_to_mm(rule["within_in"])
        bare = []
        for ax, ay in c.arms:
            near = False
            here = h + sum(2 * red.reach_mm for red in reducers.get(c.key, ())
                           if coincident(red.arms[0], (ax, ay)))  # fmt: skip
            for s in sup:
                if s.pathway not in c.pathways:
                    continue
                q = s.points[0][:2]
                t = (q[0] - p[0]) * ax + (q[1] - p[1]) * ay
                off = abs(-(q[0] - p[0]) * ay + (q[1] - p[1]) * ax)
                if off <= _EPS + 1 and 0 < t <= here + within_mm + _EPS:
                    near = True
                    break
            if not near:
                bare.append(_compass(ax, ay))
        if bare:
            out.append(Problem("support-fitting", f"{c.key} ({c.kind}) has no support within "
                               f"{fmt(within_mm, 'mm')} on its {', '.join(bare)} run"
                               f"{'s' if len(bare) > 1 else ''}: add one on each side.",
                               (c.key,), "warning", rule["source"]))  # fmt: skip
    for c in without_support(layout, parts):
        slug = "basket-fitting-center" if c.carrier == "basket" else "fitting-center"
        out.append(Problem("support-wide-fitting", f"{c.key} ({c.kind}) is wide enough to need a "
                           "support under its middle, and something is in the way of one: hold it "
                           "another way, or move what is in the way.", (c.key,), "warning",
                           _support_rules()[slug]["source"]))  # fmt: skip
    out += _check_stands(layout, parts)
    return out + _check_runs(parts)


def _check_stands(layout: Layout, parts: Sequence[Component]) -> list:
    """Floor stands that land on a rack's footprint or a perforated tile (``support-stand``)."""
    from ..problems import Problem

    grid = layout.floor.tiles
    perforated = {grid.cell(*pt) for pt in layout.perforated} if grid else set()
    out = []
    for c in parts:
        if c.kind != "support" or c.mount != "stand":
            continue
        x, y = c.points[0][:2]
        for p in layout.racks:
            x0, y0, x1, y1 = p.box_mm
            if x0 + _EPS < x < x1 - _EPS and y0 + _EPS < y < y1 - _EPS:
                out.append(Problem("support-stand", f"The floor stand {c.key} lands under "
                                   f"{layout.label(p)}: move it along {c.pathway} clear of the "
                                   "rack, or bridge the rack with a longer span.",
                                   (c.key, layout.label(p)), "warning"))  # fmt: skip
                break
        if grid and grid.cell(x, y) in perforated:
            out.append(Problem("support-stand", f"The floor stand {c.key} lands on the "
                               f"perforated tile {grid.location(x, y)}: move it along "
                               f"{c.pathway} onto a solid tile.",
                               (c.key, grid.location(x, y)), "warning"))  # fmt: skip
    return out


@dataclass(frozen=True, slots=True)
class SupportLoad:
    """The load routed cables put on one support (``support_loads``): its ``key`` and
    ``pathway``, the length of tray it carries (``tributary_m``: half the way to each
    neighbor, or to the run's end), the cables' weight over that length (``cable_kg``), and
    the most it is rated for (``rated_kg``: the tray's working load times its support span,
    from ``pathways.tray``; None for a carrier not sized there). ``unweighted`` counts cables
    on it with no known weight, which are left out of ``cable_kg``."""

    key: str
    pathway: str
    tributary_m: float
    cable_kg: float
    rated_kg: float | None
    unweighted: int = 0

    @property
    def load_pct(self) -> float | None:
        """``cable_kg`` as a percentage of ``rated_kg``."""
        return None if not self.rated_kg else self.cable_kg / self.rated_kg * 100


_LOAD_SOURCE = ("The tray's working load at its support span, from pathways.tray: a NEMA BI 50015 "
               "(formerly VE 1) class or a maker's rating (needs validation, pending)")  # fmt: skip


def support_loads(
    layout: Layout, plan: CablePlan, parts: Sequence[Component] | None = None
) -> tuple[list[SupportLoad], list]:
    """The cable load on every support of the trays a cable plan uses, and the supports loaded
    past their rating.

    Each support carries the tray from halfway to the support before it to halfway to the
    next (to the run's end for the first and last), and the cables of every stretch of the
    plan (``pathways.routing.route_cables``) along that length, by their weight per meter.
    The rating is the tray's working load at its support span (``tray_load``;
    needs validation, pending) times that span, as ``TrayFillResult.support_load_kg`` gives
    it; a support over it is a ``support-load`` warning. The tray's own weight is not in the
    library's product data, so it is left out (add it from the maker's data).

    Parameters
    ----------
    layout
        The floor layout.
    plan
        A ``pathways.routing.CablePlan`` routed through ``layout``.
    parts
        Its pathway components; ``components(layout)`` by default.

    Returns
    -------
    tuple[list[SupportLoad], list[Problem]]
        One record a support under a segment that carries cables, by key, and the warnings.
    """
    from ..problems import Problem

    parts = components(layout) if parts is None else list(parts)
    lines = {rc.cable.name: rc.cable.line for rc in plan.laid or plan.cables}
    sup = [c for c in parts if c.kind == "support"]
    loads: list[SupportLoad] = []
    out = []
    for s in plan.segments:
        c = s.component
        a, b = c.points[0][:2], c.points[1][:2]
        here = sorted((t, x.key) for x in sup if x.pathway == c.pathway
                      for t in (along(a, b, x.points[0][:2]),) if t is not None)  # fmt: skip
        for i, (t, key) in enumerate(here):
            lo = 0.0 if i == 0 else (here[i - 1][0] + t) / 2
            hi = c.length_mm if i == len(here) - 1 else (t + here[i + 1][0]) / 2
            kg, unweighted, rated = 0.0, set(), None
            for st in s.stretches:
                overlap = max(0.0, min(hi, st.end_mm) - max(lo, st.start_mm)) / 1000
                if overlap <= 0:
                    continue
                for name in st.cables:
                    line = lines[name]
                    if line.weight_kg_per_m is None:
                        unweighted.add(name)
                    else:
                        kg += line.weight_kg_per_m * line.count * overlap
                r = st.result
                if r is not None and hasattr(r, "load_rating_kg_per_m"):
                    rated = r.load_rating_kg_per_m * r.span_m
            rated_kg = None if rated is None else round(rated, 1)
            rec = SupportLoad(key, c.pathway, round((hi - lo) / 1000, 3), round(kg, 2),
                              rated_kg, len(unweighted))  # fmt: skip
            loads.append(rec)
            if rec.rated_kg and rec.cable_kg > rec.rated_kg + _EPS:
                out.append(Problem("support-load", f"{key} carries {fmt(rec.cable_kg, 'kg')} of "
                                   f"cable over {fmt(rec.tributary_m, 'm')} of {c.pathway}, over "
                                   f"the {fmt(rec.rated_kg, 'kg')} its tray is rated for at its "
                                   "span: add supports or use a heavier load class.",
                                   (key, c.pathway), "warning", _LOAD_SOURCE))  # fmt: skip
    return sorted(loads, key=lambda r: r.key), out


def _check_runs(parts: Sequence[Component]) -> list:
    """Each straight run's supports against ``support_rules``: no gap over a span
    (``support-span``), a support within reach of each free end (``support-end``), and every
    splice within a quarter span of a support (``support-splice``)."""
    from ..problems import Problem

    rules = _support_rules()
    sup: dict[str, list[Component]] = {}
    for c in parts:
        if c.kind == "support":
            sup.setdefault(c.key.split(":support:")[0], []).append(c)
    fits = [c for c in parts if c.kind in fitting_kinds() and c.kind != "waterfall"]
    out = []
    for run in runs(parts):
        if run.kind != "segment" or run.carrier == "jhook":
            continue
        a, b = run.points[0][:2], run.points[1][:2]
        length = run.length_mm
        span = run.product.span_m * 1000
        at = sorted(
            t for s in sup.get(run.key, ()) if (t := along(a, b, s.points[0][:2])) is not None
        )
        gaps = [q - p for p, q in pairwise([0.0, *at, length])]
        inner = gaps[1:-1] if len(gaps) > 2 else []
        if any(g > span + _EPS for g in inner):
            out.append(Problem("support-span", f"{run.key} has supports {fmt(max(inner), 'mm')} "
                               f"apart, more than its {fmt(span, 'mm')} span: add one between.",
                               (run.key,), "warning", rules["span"]["source"]))  # fmt: skip
        for end, gap in ((a, gaps[0]), (b, gaps[-1])):
            at_fitting = any(
                math.dist(end, f.points[0][:2]) <= max(f.reach_mm, f.width_mm / 2) + _EPS
                for f in fits
                if run.pathway in (f.pathways or (f.pathway,))
            )
            rule = _end_rule(run.carrier, run.product, at_fitting)
            reach = in_to_mm(rule["within_in"])
            if not at_fitting and gap > reach + _EPS:
                out.append(Problem("support-end", f"{run.key}'s free end has no support within "
                                   f"{fmt(reach, 'mm')} ({fmt(gap, 'mm')} to the nearest): add one "
                                   "near the end.", (run.key,), "warning",
                                   rule["source"]))  # fmt: skip
        if run.carrier not in rules["splice"]["carriers"] or not at:
            continue
        quarter = span * rules["splice"]["fraction_of_span"]
        for c in parts:
            if c.kind != "segment" or not c.key.startswith(run.key + ":s") or c.key.endswith(
                    ":s1"):  # fmt: skip
                continue
            t = along(a, b, c.points[0][:2])
            if t is None:
                continue
            off = min(abs(t - q) for q in at)
            if off > quarter + _EPS:
                out.append(Problem("support-splice", f"The splice at the start of {c.key} is "
                                   f"{fmt(off, 'mm')} from the nearest support, past a quarter "
                                   f"span ({fmt(quarter, 'mm')}): move a support or the splice.",
                                   (c.key,), "warning", rules["splice"]["source"]))  # fmt: skip
    return out


FRONT_TOLERANCE_MM = 25.0  # a waterfall lip this close to the cabinet face is on it
_FRONT_SOURCE = (
    "Design practice: a row's tray runs over its cabinets with the waterfall's curved lip on "
    "the cabinet face, the patching side, so cables spill over it where they are patched "
    "(needs validation, pending)"
)


def _managers_under(p: PlacedRack, lip: tuple[float, float]) -> list[VerticalManager]:
    """The telecom managers of a rack that a waterfall's ``lip`` is far enough back to drop cables
    into, whichever side of the rack they are on."""
    (ox, oy), (bx, by) = p.local(0.0, 0.0), p.local(0.0, 1.0)
    back = (lip[0] - ox) * (bx - ox) + (lip[1] - oy) * (by - oy)
    return [m for m in p.rack.rack_type.managers if "telecom" in m.takes
            and abs(back - m.back_mm) <= m.depth_mm / 2 + FRONT_TOLERANCE_MM + _EPS]  # fmt: skip


def _over_managers(p: PlacedRack, run: tuple[tuple[float, float], tuple[float, float]],
                   point: tuple[float, float], out: tuple[float, float], half: float,
                   ) -> list[tuple[str, tuple[float, float], float]]:  # fmt: skip
    """Where a tray's waterfalls go over a rack with vertical cable managers: one over each, by
    its name, as the point of the tray's run across from it and the waterfall's width. None when
    the tray crosses the rack front to back, or its edge isn't over the managers."""
    from ..spaces.floor import FACINGS

    fx, fy = FACINGS[p.facing]
    if abs(fx * out[1] - fy * out[0]) > PARALLEL:
        return []
    reach = half + WATERFALL_LIP_MM
    lip = point[0] + out[0] * reach, point[1] + out[1] * reach
    ux, uy = _unit(*run)
    wide = math.dist(*p.front_edge)
    found = []
    for m in _managers_under(p, lip):
        across, left = max(m.width_mm, LEAST_WATERFALL_MM), m.left_mm
        if 0 <= left <= wide:  # inside the rack: a narrow manager's waterfall stays over its rack
            left = min(max(left, across / 2), wide - across / 2)
        x, y = p.local(left, m.back_mm)
        t = (x - point[0]) * ux + (y - point[1]) * uy
        at = point[0] + ux * t, point[1] + uy * t
        if along(*run, at) is not None:
            found.append((m.name, at, across))
    return found


def check_waterfalls(layout: Layout, parts: Sequence[Component] | None = None) -> list:
    """Waterfalls off the cabinet front, as ``ictdesign.problems.Problem`` warnings of kind
    ``waterfall-front``. A row's tray sits over its cabinets so that the curved lip of the
    waterfall on its front edge, ``WATERFALL_LIP_MM`` past the edge, meets the cabinet face,
    and the cables spill over it where they are patched. A lip more than
    ``FRONT_TOLERANCE_MM`` behind the face or out over the aisle is reported with the
    distance to move the tray. A tray that ends at a cabinet front drops its cables off its
    end, the waterfall across it: there the lip should meet the face and the cabinet sit on
    the tray's centerline. A tray that crosses the rack front to back is left alone, and so is a
    drop-out through the bottom. A rack with vertical cable managers takes its cables in them, so
    there a lip over its managers is in its place, however far behind the face they stand."""
    from ..problems import Problem
    from ..spaces.floor import FACINGS
    from ..spaces.keys import rack_key

    parts = components(layout) if parts is None else parts
    racks = {rack_key(layout, p): p for p in layout.racks}
    ways = {w.name: w for w in layout.pathways}
    out = []
    for c in parts:
        if c.kind != "waterfall" or c.mount not in racks or "bottom-drop-out" in c.fitted:
            continue
        p = racks[c.mount]
        fx, fy = FACINGS[p.facing]
        nx, ny = c.arms[0]
        if abs(fx * ny - fy * nx) > PARALLEL:  # the tray crosses the rack front to back
            continue
        (fa, fb) = p.front_edge
        mx, my = (fa[0] + fb[0]) / 2, (fa[1] + fb[1]) / 2
        lip = c.points[0][0] + nx * WATERFALL_LIP_MM, c.points[0][1] + ny * WATERFALL_LIP_MM
        move = (mx - lip[0]) * fx + (my - lip[1]) * fy  # the lip behind the front: + forward
        name = c.mount.removeprefix("rack:")
        if _managers_under(p, lip):
            continue
        if _across_end(ways.get(c.pathway), c):  # across the tray's end, at the cabinet front
            off = (mx - lip[0]) * -fy + (my - lip[1]) * fx  # the cabinet off the centerline
            if abs(move) > FRONT_TOLERANCE_MM + _EPS:
                out.append(Problem("waterfall-front", f"{c.key}: the waterfall's lip is "
                                   f"{fmt(abs(move), 'mm')} {'short of' if move < 0 else 'past'} "
                                   f"the front of {name}: "
                                   f"{'extend' if move < 0 else 'shorten'} the tray "
                                   f"{fmt(abs(move), 'mm')} so the lip meets the cabinet face.",
                                   (c.key, c.mount), "warning", _FRONT_SOURCE))  # fmt: skip
            if abs(off) > FRONT_TOLERANCE_MM + _EPS:
                out.append(Problem("waterfall-front", f"{c.key}: {name} is {fmt(abs(off), 'mm')} "
                                   "off the tray's centerline: center the cabinet on the tray "
                                   "end.", (c.key, c.mount), "warning", _FRONT_SOURCE))  # fmt: skip
            continue
        if abs(move) > FRONT_TOLERANCE_MM + _EPS:
            way = "forward" if move > 0 else "back"
            out.append(Problem("waterfall-front", f"{c.key}: the waterfall's lip is "
                               f"{fmt(abs(move), 'mm')} {'behind' if move > 0 else 'in front of'} "
                               f"the front of {c.mount.removeprefix('rack:')}: move the tray "
                               f"{fmt(abs(move), 'mm')} {way}, so the waterfall's lip meets the "
                               "cabinet face.", (c.key, c.mount),
                               "warning", _FRONT_SOURCE))  # fmt: skip
    return out


_POWER_TRAY_SOURCE = (
    "Design practice: a row's power tray runs below its telecom tray and over the rear of the "
    "cabinets, where their power inlets are (needs validation, pending)"
)


def check_power_trays(layout: Layout, *, tier: Literal["below", "above", "any"] = "below",
                      side: Literal["rear", "front", "any"] = "rear") -> list:  # fmt: skip
    """Power trays in the wrong place over a row, as ``ictdesign.problems.Problem`` warnings.

    Where power runs is the design's choice: say it in ``tier`` and ``side``. Unless you do, a
    row's power tray runs below its telecom tray (``power-tray-tier``) and over the rear half of
    its cabinets (``power-tray-side``), so that the power cables drop straight to the rear, clear
    of the telecom cables that fall at the front. Power cables need no waterfall, and
    ``components`` puts none on a power tray: they leave it at their own bend radius.

    Only overhead pathways of service ``power`` with an open tray for a ``carrier`` or a
    ``product`` are checked, not a busway. A tray that crosses a row is left alone.

    Parameters
    ----------
    layout
        The floor layout.
    tier
        Where a row's power tray runs from its telecom trays: ``below`` or ``above`` them, or
        ``any`` for either.
    side
        The half of the cabinets it runs over: the ``rear``, the ``front``, or ``any``.

    Returns
    -------
    list[Problem]
        One warning for each tray and kind, with how far to move the tray.

    Raises
    ------
    ComponentError
        ``tier`` or ``side`` is none of these.
    """
    from ..geometry.plan import boxes_overlap
    from ..problems import Problem
    from ..spaces.floor import FACINGS
    from ..spaces.keys import rack_key

    for name, value, known in (("tier", tier, ("below", "above", "any")),
                               ("side", side, ("rear", "front", "any"))):  # fmt: skip
        if value not in known:
            raise ComponentError(f"{name} is one of {', '.join(known)}, not “{value}”.")
    up, rear = 1 if tier == "above" else -1, 1 if side == "rear" else -1
    out = []
    overhead = [w for w in layout.pathways if w.kind == "overhead"]
    for w in overhead:
        if w.service != "power" or not (w.carrier or w.product):
            continue
        if carrier_of(w)[0] not in OPEN_TRAYS:
            continue
        amiss: dict[str, float] = {}  # the telecom trays on its wrong side, by their height
        short: dict[str, float] = {}  # how far the tray is from the right half of each rack
        for p in layout.racks:
            fx, fy = FACINGS[p.facing]
            x0, y0, x1, y1 = p.box_mm
            cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
            for a, b in pairwise(w.points):
                ux, uy = _unit(a, b)
                foot = _foot((cx, cy), a, b)
                ahead = (foot[0] - cx) * fx + (foot[1] - cy) * fy  # toward the front: +
                deep = (x1 - x0) * abs(fx) + (y1 - y0) * abs(fy)
                if (abs(ux * fx + uy * fy) > PARALLEL  # the tray crosses the row
                        or abs(ahead) > (deep + w.width_mm) / 2
                        or abs((foot[0] - cx) * ux + (foot[1] - cy) * uy) > _EPS):  # fmt: skip
                    continue
                if side != "any" and ahead * rear > _EPS:
                    short[rack_key(layout, p)] = ahead * rear
                for o in overhead:
                    if (
                        tier == "any"
                        or o.service == "power"
                        or (w.elevation_mm - o.elevation_mm) * up > _EPS
                    ):
                        continue  # fmt: skip
                    if any(boxes_overlap(p.box_mm, box) for box in o.boxes()):
                        amiss[o.name] = o.elevation_mm
        for name, elevation in amiss.items():
            out.append(Problem("power-tray-tier", f"{w.name} runs at "
                               f"{fmt(w.elevation_mm, 'mm', places=0)} and the telecom tray {name} "
                               f"at {fmt(elevation, 'mm', places=0)}: put the power tray {tier} "
                               "the telecom tray.",
                               (w.name, name), "warning", _POWER_TRAY_SOURCE))  # fmt: skip
        if short:
            names = ", ".join(k.removeprefix("rack:") for k in short)
            wrong = "front" if side == "rear" else "rear"
            out.append(Problem("power-tray-side", f"{w.name} runs over the {wrong} half of "
                               f"{names}: move it at least "
                               f"{fmt(max(short.values()), 'mm', places=0)} toward the {side}.",
                               (w.name, *short), "warning", _POWER_TRAY_SOURCE))  # fmt: skip
    return out


def check_fittings(layout: Layout) -> list:
    """Straight runs too short for the swept fittings at their ends, as
    ``ictdesign.problems.Problem`` warnings of kind ``fitting-overlap``: the bends or tees
    either side would overlap at their radius. Move a turn, or use a tighter radius where the
    cables allow it (``Pathway.bend_radius_mm``)."""
    from ..problems import Problem

    return [
        Problem(
            "fitting-overlap",
            f"{key} is {fmt(length, 'mm')} long but its fittings take "
            f"{fmt(need, 'mm')} at their radius: move a turn apart or use a tighter "
            "radius.",
            (key, name),
            "warning",
        )  # fmt: skip
        for key, name, length, need in _build(layout)[1]
    ]


def check_widths(layout: Layout) -> list:
    """Reducers that no one asked for, as ``ictdesign.problems.Problem`` warnings of kind
    ``tray-reducer``: a tray that narrows at a bend, at a change of level or along a run, and not at
    a tee or a cross.
    Keep one width through the run; where the design does call for a reducer, waive the
    convention with the reason (``conventions.Override("one-tray-width", ...)``).

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    list
        A warning for each reducer.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> hall = Layout(Floor("Hall", rect(0, 0, 9000, 9000)))
    >>> hall.pathways += [
    ...     Pathway("Main", ((1000, 1000), (1000, 8000)), 600),
    ...     Pathway("Row A", ((1000, 1000), (8000, 1000)), 300),
    ... ]
    >>> for p in check_widths(hall):
    ...     print(p.message)
    The tray narrows from 600 to 300 mm where Main meets Row A, which takes a reducer: keep one \
width, or change it at a tee or a cross.
    """
    from ..problems import Problem

    ways = {w.name: w for w in layout.pathways}
    parts = {c.key: c for c in components(layout)}
    out = []
    for c in parts.values():
        if c.kind != "reducer" or c.carrier == "raceway":  # made to change size, with adapters
            continue
        fitting = parts[c.key.removesuffix(":reducer")]  # its bend, or itself between two runs
        met = sorted((ways[n] for n in fitting.pathways), key=lambda w: -w.width_mm)
        out.append(Problem(
            "tray-reducer",
            f"The tray narrows from {met[0].width_mm:g} to {met[-1].width_mm:g} mm where "
            f"{met[0].name} meets {met[-1].name}, which takes a reducer: keep one width, or change "
            "it at a tee or a cross.",
            (c.key, *(w.name for w in met)), "warning"))  # fmt: skip
    for key, c in parts.items():  # the two bends where a tray goes up or down to another
        foot = parts.get(key.removesuffix(":top") + ":bottom") if key.endswith(":top") else None
        if c.carrier == "raceway" or foot is None or len(set(c.pathways)) != 2:
            continue
        if not {c.kind, foot.kind} <= {"vertical-outside-bend", "vertical-inside-bend"}:
            continue  # one is a tee, which may change the width
        met = sorted((ways[n] for n in c.pathways), key=lambda w: -w.width_mm)
        if not close(met[0].width_mm, met[1].width_mm):
            out.append(Problem(
                "tray-reducer",
                f"The tray narrows from {met[0].width_mm:g} to {met[1].width_mm:g} mm where "
                f"{met[0].name} changes level to {met[1].name}, which takes a reducer: keep one "
                "width, or change it at a tee or a cross.",
                (key, *(w.name for w in met)), "warning"))  # fmt: skip
    return out


_JOIN_NO_TRAY = ("jhook", "conduit", "pipe", "busway", "busbar")


def check_ends(layout: Layout) -> list:
    """Tray ends that stop just short of another tray, as ``ictdesign.problems.Placed`` warnings of
    kind ``tray-near-miss``, each placed at the end.

    Two trays join where their centerlines meet, so an end drawn to the other tray's side, or a
    little off it, looks joined on a plan and isn't: it gets no tee, and no cable can pass from
    one to the other. An end is near when it points at a tray at its own level and service and
    the gap to that tray's centerline is no more than half the two widths together. An end that
    joins a tray at another level is left alone, and so are conduits, J-hooks, pipes and
    busways, which don't join trays.

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    list
        A warning for each place where two trays nearly meet, with the point to bring them to.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
    >>> hall = Layout(Floor("Hall", rect(0, 0, 9000, 9000)))
    >>> hall.pathways += [
    ...     Pathway("Main", ((1000, 1000), (1000, 8000)), 600),
    ...     Pathway("Row A", ((1300, 4000), (8000, 4000)), 300),
    ... ]
    >>> for p in check_ends(hall):
    ...     print(p.message)
    Row A stops 300 mm short of Main's centerline, so the two trays don't join: bring Row A to \
(1000, 4000).
    """
    from ..problems import Placed

    carriers = {w.name: carrier_of(w) for w in layout.pathways}
    ways = [w for w in layout.pathways if carriers[w.name][0] not in _JOIN_NO_TRAY]
    linked = [(k.point, k.ends) for k in _links(layout, carriers)]
    out, seen = [], set()
    for w in ways:
        for v, end, prev in ((0, w.points[0], w.points[1]),
                             (len(w.points) - 1, w.points[-1], w.points[-2])):  # fmt: skip
            if ((v == 0 and w.foot_mm is not None) or _meets_level(layout, carriers, w, end)
                    or any(o is w and math.dist(at, end) <= _EPS for at, o in linked)):  # fmt: skip
                continue
            near = [
                (gap, o, at, where)
                for o in ways
                if o is not w and joins(o.service) == joins(w.service)
                and abs(o.elevation_mm - w.elevation_mm) <= _EPS
                for gap, at, where in _ahead(end, _unit(prev, end), o,
                                             carriers[w.name][1].outer_mm / 2,
                                             carriers[o.name][1].outer_mm / 2)
            ]  # fmt: skip
            if not near:
                continue
            gap, o, at, where = min(near, key=lambda n: (n[0], n[1].name))
            pair = frozenset((w.name, o.name))
            if where != "side" and pair in seen:
                continue  # the same gap, from the other tray's end
            seen.add(pair)
            move = f"{w.name} and {o.name}" if where == "corner" else w.name
            mark = "centerline" if where == "side" else "end"
            out.append(Placed(
                "tray-near-miss",
                f"{w.name} stops {fmt(round(gap), 'mm')} short of {o.name}'s "
                f"{mark}, so the two trays don't join: bring {move} to "
                f"({at[0]:.0f}, {at[1]:.0f}).",
                (f"{w.name}:v{v}", w.name, o.name), "warning",
                at_mm=(end[0], end[1], w.elevation_mm)))  # fmt: skip
    return out


def _ahead(end, way, o: Pathway, half_mm: float, other_half_mm: float):
    """Where a tray that ends at ``end``, going ``way``, would meet tray ``o`` if it went on a
    little: the gap, the point, and whether that is at ``o``'s ``side``, at its ``end`` or at a
    ``corner`` that both must move to, for each of its runs within reach."""
    reach = half_mm + other_half_mm
    for a, b in pairwise(o.points):
        ux, uy = _unit(a, b)
        length = math.dist(a, b)
        dx, dy = a[0] - end[0], a[1] - end[1]
        den = way[0] * uy - way[1] * ux
        if abs(den) <= PARALLEL:  # in line with it, or beside it
            for p, first in ((a, True), (b, False)):
                facing = (ux * way[0] + uy * way[1] > 0) is first
                if not facing or p not in (o.points[0], o.points[-1]):
                    continue
                px, py = p[0] - end[0], p[1] - end[1]
                gap, off = px * way[0] + py * way[1], abs(px * way[1] - py * way[0])
                if -_EPS <= gap <= reach and off < min(half_mm, other_half_mm):
                    yield math.hypot(px, py), p, "end"
            continue
        gap = (dx * uy - dy * ux) / den
        t = (dx * way[1] - dy * way[0]) / den  # how far along the run, from a
        past = max(-t, t - length, 0.0)  # how far beyond the run's own end
        corner = (a if t < 0 else b) in (o.points[0], o.points[-1])
        if -_EPS <= gap <= reach and (past <= _EPS or (past <= half_mm and corner)):
            at = (end[0] + gap * way[0], end[1] + gap * way[1])
            yield math.hypot(gap, past), at, "corner" if past > _EPS else "side"


def _compass(x: float, y: float) -> str:
    """The plan direction of a unit vector, x east and y south."""
    if abs(x) >= abs(y):
        return "east" if x > 0 else "west"
    return "south" if y > 0 else "north"


def tray_load(c: Component) -> LoadInput:
    """How a segment of open tray or runway is rated, for ``pathways.tray``: its product's
    support span, with a maker's working load for channel (``pathways.tray.channel_rating``) and
    fiber raceway (``pathways.raceways.rating``), and
    the tray type's typical rating for the rest.

    Parameters
    ----------
    c
        The segment.

    Returns
    -------
    LoadInput
        The support span and rating, to give ``pathways.tray.calculate`` as ``load``.
    """
    from .tray import LoadInput, channel_rating

    if c.carrier == "channel":
        return channel_rating(c.width_mm, c.product.span_m)
    if c.carrier == "raceway":
        from .raceways import rating

        return rating(c.width_mm, c.depth_mm, c.product.span_m)
    return LoadInput(span_m=c.product.span_m)


def fill(
    c: Component, lines: Sequence[CableLine], *, standard: str = "tia"
) -> TrayFillResult | ConduitFillResult | None:
    """A segment's fill and load for the cables through it: a ``pathways.tray``
    ``TrayFillResult`` for open trays, runway and fiber raceway, a ``pathways.conduit`` result
    for conduit, and None for a wireway or J-hooks, which these modules do not size.

    Parameters
    ----------
    c
        The segment.
    lines
        The cables through it.
    standard
        The fill standard.

    Returns
    -------
    object
        The fill result, or None.
    """
    if c.kind != "segment" or not lines:
        return None
    if c.carrier in _TRAY_FILL:
        from .tray import calculate

        lined = any(accessories()[a].get("solid_bottom") for a in c.fitted)
        kind = "solid" if lined else _TRAY_FILL[c.carrier]
        return calculate(standard, kind, c.width_mm, c.depth_mm, list(lines),
                         load=tray_load(c))  # fmt: skip
    if c.carrier == "conduit" and c.product.conduit:
        from .conduit import calculate as conduit_fill

        return conduit_fill(c.product.conduit, c.product.size, list(lines))
    return None
