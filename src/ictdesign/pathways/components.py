"""The pieces a contractor installs for a layout's pathways: straight segments, fittings,
supports, J-hooks and waterfalls, worked out from each pathway's centerline.

A ``spaces.floor.Pathway`` is a centerline with a width, depth and elevation. Give it a
``carrier`` (``ladder``, ``ventilated``, ``solid``, ``basket``, ``channel``, ``runway`` for
ladder rack, ``wireway``, ``conduit`` or ``jhook``) or a ``product`` from a catalog
(``generic:ladder-12x4``, from ``data/pathway_components.toml``; conduit as
``conduit:emt-27``, a type of ``pathways.conduit`` and its metric designator).
``components(layout)`` then gives, in a fixed order:

* ``segment``: a straight length, cut at every fitting and short of it by half the fitting's
  size, so the pieces meet;
* fittings where runs meet: ``bend`` (two runs at an angle), ``tee`` (three), ``cross``
  (four), ``connector`` (two runs in line, ``reducer`` when their widths differ), at a turn of
  one pathway or where pathways at the same elevation meet or cross;
* ``support`` under each segment, at most one support span apart (a trapeze hung from the
  ceiling over the floor, a stand on the slab under a raised floor);
* ``jhook`` along a J-hook pathway, at its spacing and at each turn, instead of segments;
* ``waterfall`` on an open tray's edge over each rack that drops out of it, one a rack
  (``spaces.routes.drops``).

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
>>> [(c.kind, c.key) for c in parts if c.kind != "support"]
[('segment', 'pathway:Runway:1'), ('segment', 'pathway:Runway:2'), ('bend', 'fitting:Runway:v1')]
>>> round(parts[0].length_mm), parts[0].width_mm
(4848, 304.8)
>>> sum(c.kind == "support" for c in parts)
6

``fill(component, lines)`` gives a segment's fill and load through ``pathways.tray`` or
``pathways.conduit``, for the cables routed through it.
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING

from .. import data
from .._compat import keywords
from ..errors import ICTDesignError
from ..units import ft_to_m, in_to_mm

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from collections.abc import Sequence

    from ..cabling.cables import CableLine
    from ..spaces.floor import Layout, Pathway

__all__ = ["CARRIERS", "MATERIALS", "OPEN_TRAYS", "Product", "Component", "ComponentError",
           "Material", "along", "products", "product", "carrier_of", "components", "fill",
           "material_of", "fitting_radius", "rods", "check_supports"]  # fmt: skip

Point3 = tuple[float, float, float]

CARRIERS = ("ladder", "ventilated", "solid", "basket", "channel", "runway", "wireway",
            "conduit", "jhook")  # fmt: skip
OPEN_TRAYS = ("ladder", "ventilated", "solid", "basket", "channel", "runway")
_TRAY_FILL = {"ladder": "ladder", "ventilated": "ladder", "runway": "ladder", "channel": "ladder",
              "basket": "basket", "solid": "solid"}  # fmt: skip  # pathways.tray types
CONDUIT_SPAN_M = 3.0  # NEC 358.30(A) and 344.30(B): EMT and RMC supported at most every 3 m
CONDUIT_WALL_MM = 1.5  # a nominal wall, for drawing only: NEC Table 4 gives the inside
_EPS = 1.0  # mm: points this close are the same point, heights this close the same level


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

    @property
    def name(self) -> str:
        return f"{self.catalog}:{self.slug}"

    @property
    def outer_mm(self) -> float:
        """A conduit's outside diameter, for drawing (the inside plus a nominal wall)."""
        return self.width_mm + 2 * CONDUIT_WALL_MM if self.carrier == "conduit" else self.width_mm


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
}
# The finish a carrier is usually bought in, when its product names none: a design default.
USUAL_MATERIAL = {"basket": "electro-zinc-steel", "wireway": "painted-steel",
                  "runway": "painted-steel"}  # fmt: skip


def material_of(prod: Product) -> Material:
    """A product's material: its own, else the usual one for its carrier (pre-galvanized steel
    for tray and the rest)."""
    return MATERIALS[prod.material or USUAL_MATERIAL.get(prod.carrier, "pregalvanized-steel")]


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
    return data.value(row, "radius", data.LENGTH_MM), row["source"]


@cache
def products() -> dict[str, Product]:
    """Every product of every catalog in ``data/pathway_components.toml``, by name."""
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
                        radius_mm=data.value(r, "radius", data.LENGTH_MM))  # fmt: skip
            out[p.name] = p
    return out


def _conduit(slug: str) -> Product:
    from .conduit import CONDUIT_TYPES

    kind, _, size = slug.rpartition("-")
    ct = CONDUIT_TYPES.get(kind)
    if ct is None or not size.isdigit() or int(size) not in ct.areas_mm2:
        raise ComponentError(f"“conduit:{slug}” is not a conduit type and metric designator "
                             f"such as conduit:emt-27.")  # fmt: skip
    bore = math.sqrt(4 * ct.areas_mm2[int(size)] / math.pi)
    return Product("conduit", slug, "conduit", round(bore, 1), round(bore, 1), CONDUIT_SPAN_M,
                   f"{ct.label}, NEC Chapter 9 Table 4 inside area ({ct.reference}); NEC "
                   "358.30(A) support spacing", kind, int(size))  # fmt: skip


def product(name: str) -> Product:
    """A product by its name: ``generic:ladder-12x4``, or ``conduit:emt-27`` for conduit.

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
        "jhook": 1.2192,
        "conduit": CONDUIT_SPAN_M,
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
        return p.carrier, p
    carrier = w.carrier or "ladder"
    if carrier not in CARRIERS:
        raise ComponentError(f"{w.name}: “{carrier}” is not a carrier; use one of "
                             f"{', '.join(CARRIERS)}.")  # fmt: skip
    return carrier, _generic(w, carrier)


@dataclass(frozen=True, slots=True)
class Component:
    """One installed piece of a pathway. ``points`` are (x, y, z) in plan coordinates with z
    above the finished floor: a segment's two ends on its centerline at the underside, a
    fitting's or support's center, a support's top and bottom. ``arms`` are the plan
    directions of the runs that meet at a fitting; ``angle_deg`` is a bend's turn."""

    key: str
    kind: str  # segment, bend, tee, cross, connector, reducer, support, jhook, waterfall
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

    @property
    def length_mm(self) -> float:
        """A segment's length; 0 for other pieces."""
        if self.kind != "segment":
            return 0.0
        (x0, y0, _), (x1, y1, _) = self.points[:2]
        return math.hypot(x1 - x0, y1 - y0)


# --- geometry ---------------------------------------------------------------------------------


def _unit(a, b) -> tuple[float, float]:
    d = math.hypot(b[0] - a[0], b[1] - a[1])
    return ((b[0] - a[0]) / d, (b[1] - a[1]) / d) if d else (0.0, 0.0)


def along(a, b, p) -> float | None:
    """How far, in mm, plan point ``p`` lies along the straight run ``a`` to ``b``.

    None when ``p`` is off the run (more than 1 mm from it, or past either end).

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
    return t if off <= _EPS and -_EPS <= t <= length + _EPS else None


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

    def add(self, name: str, arm, w: Pathway, cp: tuple[str, Product]) -> None:
        if name not in self.names:
            self.names.append(name)
        self.arms.append(arm)
        self.widths.append(cp[1].outer_mm)
        self.depths.append(cp[1].depth_mm)
        if w.name not in self.pathways:
            self.pathways.append(w.name)
        self.carriers.append(cp)

    @property
    def half(self) -> float:
        return max(self.widths) / 2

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


def _nodes(layout: Layout, carriers) -> dict[tuple, _Node]:
    """Every point where runs meet: turns, ends that touch, tees and crossings."""
    nodes: dict[tuple, _Node] = {}
    ways = [w for w in layout.pathways if carriers[w.name][0] != "jhook"]

    def node(p, w: Pathway) -> _Node:
        k = (round(p[0]), round(p[1]), round(w.elevation_mm), w.service)
        for key, n in nodes.items():
            if (key[3] == w.service and abs(key[2] - w.elevation_mm) <= _EPS
                    and math.hypot(n.point[0] - p[0], n.point[1] - p[1]) <= _EPS):  # fmt: skip
                return n
        nodes[k] = _Node((float(p[0]), float(p[1])), w.elevation_mm, w.service)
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
                if o is w or o.service != w.service or abs(o.elevation_mm - w.elevation_mm) > _EPS:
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
            if o.service != w.service or abs(o.elevation_mm - w.elevation_mm) > _EPS:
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


def _run_name(o: Pathway, r: int, a, b, t: float) -> str:
    length = math.hypot(b[0] - a[0], b[1] - a[1])
    if t <= _EPS:
        return f"{o.name}:v{r - 1}"
    if t >= length - _EPS:
        return f"{o.name}:v{r}"
    return f"{o.name}:r{r}"


# --- the pieces ---------------------------------------------------------------------------------


def _supports(seg: Component, w: Pathway, layout: Layout, carrier: str, prod: Product,
              top_z: float) -> list[Component]:  # fmt: skip
    (x0, y0, z), (x1, y1, _) = seg.points
    length = seg.length_mm
    span = prod.span_m * 1000
    n = max(1, math.ceil(length / span - 1e-9))
    mount = "trapeze" if w.kind == "overhead" else "stand"
    out = []
    for i in range(n):
        f = (i + 0.5) / n
        x, y = x0 + (x1 - x0) * f, y0 + (y1 - y0) * f
        if mount == "trapeze":
            ends = (_pt(x, y, top_z), _pt(x, y, z))
        else:
            slab = -(layout.floor.structure.raised_floor_mm or abs(z) + seg.depth_mm)
            ends = (_pt(x, y, z), _pt(x, y, min(slab, z)))
        out.append(Component(f"{seg.key}:support:{i + 1}", "support", w.name, carrier, prod,
                             ends, seg.width_mm, seg.depth_mm, w.service,
                             arms=(_unit((x0, y0), (x1, y1)),), mount=mount))  # fmt: skip
    return out


def _jhooks(w: Pathway, prod: Product, top_z: float) -> list[Component]:
    spacing = (prod.spacing_m or prod.span_m) * 1000
    out: list[Component] = []
    pts = w.points
    for r, (a, b) in enumerate(pairwise(pts), 1):
        length = math.hypot(b[0] - a[0], b[1] - a[1])
        n = max(1, math.ceil(length / spacing - 1e-9))
        first = 0 if r == 1 else 1
        for i in range(first, n + 1):
            f = i / n
            x, y = a[0] + (b[0] - a[0]) * f, a[1] + (b[1] - a[1]) * f
            out.append(Component(f"{w.name and 'pathway:' + w.name}:hook:{len(out) + 1}",
                                 "jhook", w.name, "jhook", prod,
                                 (_pt(x, y, w.elevation_mm), _pt(x, y, top_z)), prod.width_mm,
                                 prod.depth_mm, w.service, arms=(_unit(a, b),)))  # fmt: skip
    return out


def _ceiling(layout: Layout, p) -> float:
    for s in layout.spaces:
        if s.ceiling_mm and s.holds((p[0] - 1, p[1] - 1, p[0] + 1, p[1] + 1)):
            return s.ceiling_mm
    return layout.floor.ceiling_mm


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
    from ..spaces.keys import rack_key, run_key
    from ..spaces.routes import drops

    carriers = {w.name: carrier_of(w) for w in layout.pathways}
    nodes = _nodes(layout, carriers)
    out: list[Component] = []
    for w in layout.pathways:
        carrier, prod = carriers[w.name]
        if carrier == "jhook":
            out += _jhooks(w, prod, _ceiling(layout, w.points[0]))
            continue
        size = prod.outer_mm
        for r, (a, b) in enumerate(pairwise(w.points), 1):
            ux, uy = _unit(a, b)
            length = math.hypot(b[0] - a[0], b[1] - a[1])
            cuts: list[tuple[float, _Node | None]] = [(0.0, None), (length, None)]
            for n in nodes.values():
                if n.service != w.service or abs(n.z - w.elevation_mm) > _EPS:
                    continue
                t = along(a, b, n.point)
                if t is not None:
                    cuts.append((min(max(t, 0.0), length), n))
            cuts.sort(key=lambda c: (c[0], c[1] is None))
            merged: list[tuple[float, _Node | None]] = []
            for t, m in cuts:
                if merged and abs(merged[-1][0] - t) <= _EPS:
                    merged[-1] = (merged[-1][0], merged[-1][1] or m)
                else:
                    merged.append((t, m))
            pieces = list(pairwise(merged))
            for k, ((t0, n0), (t1, n1)) in enumerate(pieces, 1):
                s0 = t0 + (n0.half if n0 else 0.0)
                s1 = t1 - (n1.half if n1 else 0.0)
                if s1 - s0 <= _EPS:
                    continue
                key = run_key(w, r) if len(pieces) == 1 else f"{run_key(w, r)}:{k}"
                seg = Component(key, "segment", w.name, carrier, prod,
                                (_pt(a[0] + ux * s0, a[1] + uy * s0, w.elevation_mm),
                                 _pt(a[0] + ux * s1, a[1] + uy * s1, w.elevation_mm)),
                                size, prod.depth_mm, w.service, arms=((ux, uy),))  # fmt: skip
                out.append(seg)
                out += _supports(seg, w, layout, carrier, prod, _ceiling(layout, a))
    for n in sorted(nodes.values(), key=lambda n: sorted(n.names)):
        kind, angle = n.kind()
        carrier, prod = max(n.carriers, key=lambda cp: cp[1].outer_mm)
        out.append(Component("fitting:" + "+".join(sorted(n.names)), kind, n.pathways[0],
                             carrier, prod, (_pt(n.point[0], n.point[1], n.z),), max(n.widths),
                             max(n.depths), n.service, tuple(_distinct(n.arms)), angle,
                             pathways=tuple(sorted(n.pathways))))  # fmt: skip
    served: set[int] = set()
    for d in drops(layout):  # one waterfall a rack, on the first open tray over it
        w = layout.pathways[d.index]
        carrier, prod = carriers[w.name]
        if carrier not in OPEN_TRAYS or w.kind != "overhead" or d.rack in served:
            continue
        served.add(d.rack)
        p = layout.racks[d.rack]
        x0, y0, x1, y1 = p.box_mm
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        run = next(((a, b) for a, b in pairwise(w.points)
                    if along(a, b, d.point) is not None), (w.points[0], w.points[1]))  # fmt: skip
        ux, uy = _unit(*run)
        nx, ny = -uy, ux  # a normal; point it at the rack, or its front when right over it
        side = (cx - d.point[0]) * nx + (cy - d.point[1]) * ny
        if abs(side) <= _EPS:
            from ..spaces.floor import FACINGS

            fx, fy = FACINGS[p.facing]
            side = fx * nx + fy * ny
        if side < 0:
            nx, ny = -nx, -ny
        h = prod.outer_mm / 2
        rk = rack_key(layout, p)
        out.append(Component(f"waterfall:{rk.removeprefix('rack:')}:{w.name}", "waterfall",
                             w.name, carrier, prod,
                             (_pt(d.point[0] + nx * h, d.point[1] + ny * h, w.elevation_mm),),
                             min(prod.outer_mm, 300.0), prod.depth_mm, w.service,
                             arms=((nx + 0.0, ny + 0.0),), mount=rk))  # fmt: skip
    return out


TRAPEZE_OVERHANG_MM = 75.0  # how far a trapeze bar reaches past the tray each side, typical
ROD_INSET_MM = 30.0  # a hanger rod's distance in from the bar's end, typical
FITTING_SUPPORT_MM = 609.6  # a support within 2 ft of each side of a fitting (pending)
FITTING_SUPPORT_SOURCE = ("NEMA VE 2, Cable Tray Installation Guidelines: supports within 2 ft "
                          "of each side of a fitting (needs validation, pending)")  # fmt: skip


def rods(c: Component) -> list[tuple[float, float]]:
    """Where a trapeze support's two hanger rods are, in plan; none for a stand."""
    if c.kind != "support" or c.mount != "trapeze":
        return []
    p = c.points[0][:2]
    u = c.arms[0] if c.arms else (1.0, 0.0)
    n = (u[1], -u[0])
    reach = c.width_mm / 2 + TRAPEZE_OVERHANG_MM - ROD_INSET_MM
    return [(p[0] + n[0] * reach, p[1] + n[1] * reach), (p[0] - n[0] * reach, p[1] - n[1] * reach)]


def check_supports(layout: Layout, parts: Sequence[Component] | None = None) -> list:
    """Supports that clash or are missing, as ``ictdesign.problems.Problem`` warnings.

    Two kinds:

    * ``support-clash``: a trapeze's hanger rod that runs through an overhead keepout (a light,
      a sprinkler head, a duct, a beam) or through another pathway above the tray it holds,
      between the tray and the ceiling;
    * ``support-fitting``: an overhead bend, tee or cross with no support within
      ``FITTING_SUPPORT_MM`` of the fitting on one of its runs.

    Parameters
    ----------
    layout
        The floor layout.
    parts
        Its pathway components; ``components(layout)`` by default.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    from ..geometry.plan import inside
    from ..problems import Problem

    parts = components(layout) if parts is None else list(parts)
    ways = {w.name: w for w in layout.pathways}
    out = []
    for c in parts:
        if c.kind != "support" or c.mount != "trapeze":
            continue
        top, bottom = c.points[0][2], c.points[1][2]  # the ceiling and the tray's underside
        lo = bottom + c.depth_mm
        for q in rods(c):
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
                if w.name == c.pathway or w.kind != "overhead":
                    continue
                if not lo + _EPS < w.elevation_mm < top - _EPS:
                    continue
                if any(b[0] <= q[0] <= b[2] and b[1] <= q[1] <= b[3] for b in w.boxes()):
                    out.append(Problem("support-clash", f"A hanger rod of {c.key} runs through "
                                       f"{w.name} above {c.pathway}: move the support, or hang "
                                       "both from one multi-tier trapeze.", (c.key, w.name),
                                       "warning"))  # fmt: skip
    sup = [c for c in parts if c.kind == "support"]
    for c in parts:
        if c.kind not in ("bend", "tee", "cross") or c.carrier in ("conduit", "jhook"):
            continue
        if not any(ways[n].kind == "overhead" for n in c.pathways if n in ways):
            continue
        p = c.points[0][:2]
        h = c.width_mm / 2
        bare = []
        for ax, ay in c.arms:
            near = False
            for s in sup:
                if s.pathway not in c.pathways:
                    continue
                q = s.points[0][:2]
                t = (q[0] - p[0]) * ax + (q[1] - p[1]) * ay
                off = abs(-(q[0] - p[0]) * ay + (q[1] - p[1]) * ax)
                if off <= _EPS + 1 and 0 < t <= h + FITTING_SUPPORT_MM + _EPS:
                    near = True
                    break
            if not near:
                bare.append(_compass(ax, ay))
        if bare:
            out.append(Problem("support-fitting", f"{c.key} ({c.kind}) has no support within "
                               f"{FITTING_SUPPORT_MM:.0f} mm on its {', '.join(bare)} run"
                               f"{'s' if len(bare) > 1 else ''}: add one on each side.",
                               (c.key,), "warning", FITTING_SUPPORT_SOURCE))  # fmt: skip
    return out


def _compass(x: float, y: float) -> str:
    """The plan direction of a unit vector, x east and y south."""
    if abs(x) >= abs(y):
        return "east" if x > 0 else "west"
    return "south" if y > 0 else "north"


@keywords("standard")
def fill(c: Component, lines: Sequence[CableLine], *, standard: str = "tia"):
    """A segment's fill and load for the cables through it: a ``pathways.tray``
    ``TrayFillResult`` for open trays and runway, a ``pathways.conduit`` result for conduit,
    and None for a wireway or J-hooks, which these modules do not size.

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

        span = c.product.span_m
        from .tray import LoadInput

        return calculate(standard, _TRAY_FILL[c.carrier], c.width_mm, c.depth_mm, list(lines),
                         load=LoadInput(span_m=span))  # fmt: skip
    if c.carrier == "conduit" and c.product.conduit:
        from .conduit import calculate as conduit_fill

        return conduit_fill(c.product.conduit, c.product.size, list(lines))
    return None
