"""Optical fiber cables by construction and fiber count, from ``data/fiber_constructions.toml``:
loose tube, flat ribbon and rollable ribbon, each as its maker's data sheet gives it, with
how many fibers each fits in a square millimeter, and a cross-section drawing.

>>> c = cable("corning-altos-288")
>>> c.construction, c.fibers, c.od_mm, round(c.fibers_per_mm2, 2)
('loose-tube', 288, 18.2, 1.11)
>>> [x.fibers for x in cables("rollable-ribbon", maker="AFL")]
[864, 1728, 3456, 6912]

``cross_section(c)`` draws a cable's end, to scale in millimeters: the jacket at its
published outside diameter and, inside it, its tubes or subunits with their fibers. Where the
data sheet gives the tubes' size and count they are drawn so; what it doesn't give is worked
out and the drawing says so: rollable ribbon subunits are sized to hold their fibers packed
hexagonally, and the jacket's wall is drawn at a share of the diameter.
"""

import math
from dataclasses import dataclass
from functools import cache

from .._compat import keywords
from ..data import rows
from ..errors import ICTDesignError

CONSTRUCTIONS = {
    "loose-tube": "Loose tube",
    "flat-ribbon": "Flat ribbon",
    "rollable-ribbon": "Rollable ribbon",
}
OUTLINE = "#8f8e84"  # drawn round every tube and subunit, so a white one shows
JACKET_SHARE = 0.05  # of the outside diameter, drawn as the jacket's wall (schematic)


class ConstructionError(ICTDesignError, ValueError):
    """An unknown cable or construction."""


@dataclass(frozen=True, slots=True)
class CableConstruction:
    """One cable as its data sheet gives it. ``units`` are its buffer tubes or subunits (0
    when not given), each ``unit_mm`` across holding ``fibers_per_unit``; ``fiber_um`` is the
    coated fiber's diameter and ``ribbon_fibers`` a ribbon's fibers. ``listing`` is where it
    may be installed (``"outdoor"`` for outside plant; an NEC listing such as ``"OFNR"``
    indoors; empty when not given) and ``min_bend_radius_mm`` its installed bend radius (0 when
    not given)."""

    slug: str
    maker: str
    family: str
    construction: str
    fibers: int
    od_mm: float
    fiber_um: float
    source: str
    weight_kg_per_km: float = 0.0
    units: int = 0
    fibers_per_unit: int = 0
    unit_mm: float = 0.0
    ribbon_fibers: int = 0
    listing: str = ""
    min_bend_radius_mm: float = 0.0

    @property
    def label(self) -> str:
        """Maker, family and fiber count: "Corning ALTOS loose tube, gel-free, 288F"."""
        return f"{self.maker} {self.family}, {self.fibers}F"

    @property
    def area_mm2(self) -> float:
        """The cable's cross-section, from its outside diameter."""
        return math.pi * self.od_mm**2 / 4

    @property
    def fibers_per_mm2(self) -> float:
        """Fibers in each square millimeter of the cable's cross-section."""
        return self.fibers / self.area_mm2


@cache
def _all() -> dict[str, CableConstruction]:
    out = {}
    for r in rows("fiber_constructions", "cable"):
        c = CableConstruction(**r)
        if c.construction not in CONSTRUCTIONS:
            raise ConstructionError(f"{c.slug}: no construction {c.construction!r}.")
        out[c.slug] = c
    return out


def cables(construction: str = "", maker: str = "") -> list[CableConstruction]:
    """The cables of a ``construction`` and ``maker`` (all when not given), by construction,
    maker and fiber count.

    Parameters
    ----------
    construction
        A construction; all by default.
    maker
        A maker; all by default.

    Returns
    -------
    list[CableConstruction]
        The cables.
    """
    if construction and construction not in CONSTRUCTIONS:
        raise ConstructionError(f"No construction {construction!r}; use one of "
                                f"{', '.join(CONSTRUCTIONS)}.")  # fmt: skip
    found = [c for c in _all().values() if (not construction or c.construction == construction)
             and (not maker or c.maker.lower() == maker.lower())]  # fmt: skip
    order = list(CONSTRUCTIONS)
    return sorted(found, key=lambda c: (order.index(c.construction), c.maker, c.fibers))


def cable(slug: str) -> CableConstruction:
    """A cable by its slug.

    Parameters
    ----------
    slug
        The cable's slug.

    Returns
    -------
    CableConstruction
        The cable.
    """
    try:
        return _all()[slug]
    except KeyError:
        raise ConstructionError(f"No cable {slug!r} in fiber_constructions.toml.") from None


def sources(found: list[CableConstruction]) -> tuple[str, ...]:
    """The sources of the cables given, each once.

    Parameters
    ----------
    found
        The cables.

    Returns
    -------
    tuple[str, ...]
        The sources.
    """
    return tuple(dict.fromkeys(c.source for c in found))


# --- geometry ---------------------------------------------------------------------------------


def hex_points(n: int, pitch: float) -> list[tuple[float, float]]:
    """The ``n`` points of a hexagonal grid of ``pitch`` nearest its center, innermost first:
    where fibers packed as tightly as they go lie in a round bundle.

    Parameters
    ----------
    n
        How many points.
    pitch
        The distance between neighbors.

    Returns
    -------
    list[tuple[float, float]]
        The points, innermost first.
    """
    k = int(math.sqrt(n)) + 2
    pts = []
    for row in range(-k, k + 1):
        y = row * pitch * math.sqrt(3) / 2
        off = pitch / 2 if row % 2 else 0.0
        for col in range(-k - 1, k + 2):
            x = col * pitch + off
            pts.append((round(x, 9), round(y, 9)))
    pts.sort(key=lambda p: (round(math.hypot(*p), 9), math.atan2(p[1], p[0])))
    return pts[:n]


def bundle_mm(n: int, fiber_mm: float) -> float:
    """The diameter of a round bundle of ``n`` fibers of ``fiber_mm`` packed hexagonally.

    Parameters
    ----------
    n
        How many fibers.
    fiber_mm
        Each fiber's diameter.

    Returns
    -------
    float
        The bundle's diameter, in mm.
    """
    pts = hex_points(n, fiber_mm)
    return 2 * max(math.hypot(x, y) for x, y in pts) + fiber_mm


def rings(count: int, unit_mm: float) -> list[tuple[float, int]]:
    """How ``count`` units of ``unit_mm`` lie round a center: (radius, units) for each ring,
    one ring when it fits twelve or fewer, else an inner and an outer ring split to keep the
    outer one smallest.

    Parameters
    ----------
    count
        How many units.
    unit_mm
        Each unit's diameter.

    Returns
    -------
    list[tuple[float, int]]
        (radius, units) for each ring.
    """

    def one(n: int) -> float:
        return unit_mm / (2 * math.sin(math.pi / n)) if n > 1 else 0.0

    if count <= 12:
        return [(max(one(count), unit_mm / 2 if count > 1 else 0.0), count)]
    best: tuple[float, int] | None = None
    for inner in range(3, count - 2):
        r1 = max(one(inner), unit_mm)
        r2 = max(r1 + unit_mm, one(count - inner))
        if best is None or r2 < best[0] - 1e-9:
            best = (r2, inner)
    assert best is not None
    r2, inner = best
    r1 = max(one(inner), unit_mm)
    return [(r1, inner), (r2, count - inner)]


# --- drawing ----------------------------------------------------------------------------------


@keywords("y")
def cross_section(c: CableConstruction, x: float = 0.0, *, y: float = 0.0) -> list:
    """The cable's end centered on (x, y), to scale in millimeters: the jacket at its outside
    diameter, and its tubes and fibers (loose tube), its stack of ribbons in one tube (flat
    ribbon) or its subunits of fibers bundled (rollable ribbon), in TIA-598 colors.

    Parameters
    ----------
    c
        The cable.
    x
        The center's x, in mm.
    y
        The center's y, in mm.

    Returns
    -------
    list
        The shapes.
    """
    from ..draw import Circle, Rect
    from .splices import colors

    hexes = [h for _, _, h in colors()]
    r = c.od_mm / 2
    wall = c.od_mm * JACKET_SHARE
    fiber = c.fiber_um / 1000
    out: list = [Circle(x, y, r, fill="#2b2a27", stroke="#1d1c1a", width=0.05),
                 Circle(x, y, r - wall, fill="#f3f2ee", stroke="#8f8e84", width=0.03)]  # fmt: skip
    if c.construction == "loose-tube":
        u = c.unit_mm or 2.5
        lay = rings(c.units, u)
        core = lay[0][0] - u / 2
        if core > 0.05:
            out.append(Circle(x, y, core - 0.05, fill="#c9c8c2", stroke="#8f8e84", width=0.03))
        placed = 0
        lit = -(-c.fibers // (c.fibers_per_unit or 12))
        for radius, n in lay:
            for j in range(n):
                a = 2 * math.pi * j / n - math.pi / 2
                tx, ty = x + radius * math.cos(a), y + radius * math.sin(a)
                if placed >= lit:  # a filler rod in an unused position
                    out.append(Circle(tx, ty, u / 2 - 0.05, fill="#d6d5cf", stroke="#8f8e84",
                                      width=0.03))  # fmt: skip
                else:
                    color = hexes[placed % 12]
                    out.append(Circle(tx, ty, u / 2 - 0.05, fill="#fbfaf6", stroke=OUTLINE,
                                      width=0.33))  # fmt: skip
                    out.append(Circle(tx, ty, u / 2 - 0.05, fill="none", stroke=color,
                                      width=0.25))  # fmt: skip
                    for k, (fx, fy) in enumerate(hex_points(c.fibers_per_unit or 12, fiber)):
                        out.append(Circle(tx + fx, ty + fy, fiber / 2 * 0.9, fill=hexes[k % 12],
                                          stroke=hexes[k % 12],
                                          width=0.01))  # fmt: skip
                placed += 1
        return out
    if c.construction == "flat-ribbon":
        per = c.ribbon_fibers or 12
        count = -(-c.fibers // per)
        w, t = per * fiber, fiber * 1.25
        tube = c.unit_mm or math.hypot(w, count * t) + 1.0
        out.append(Circle(x, y, tube / 2, fill="#fbfaf6", stroke="#8f8e84", width=0.15))
        top = y - count * t / 2
        for k in range(count):  # each ribbon: its fibers edge to edge in their colors
            out.append(Rect(x - w / 2, top + k * t, w, t * 0.92, fill="#e4e2da",
                            stroke=OUTLINE, width=0.02))  # fmt: skip
            for i in range(per):
                fx = x - w / 2 + (i + 0.5) * fiber
                out.append(Circle(fx, top + k * t + t * 0.46, fiber / 2 * 0.9,
                                  fill=hexes[i % 12], stroke=hexes[i % 12],
                                  width=0.01))  # fmt: skip
        return out
    # Rollable ribbon: subunits of rolled-up ribbons, each a round bundle of its fibers. The
    # subunits fill the core, as they do in the cable, and each one's fibers spread over it.
    n = c.units or 1
    per_unit = c.fibers_per_unit or c.fibers
    core = r - wall - 0.3
    d = unit_fill_mm(n, core)
    packed = bundle_mm(per_unit, fiber)
    spread = max(1.0, (d - 0.5) / packed)
    pts = [(fx * spread, fy * spread) for fx, fy in hex_points(per_unit, fiber)]
    for j, (radius, count) in enumerate(_unit_rings(n, d)):
        for i in range(count):
            a = 2 * math.pi * i / count - math.pi / 2
            ux, uy = x + radius * math.cos(a), y + radius * math.sin(a)
            k = sum(m for _, m in _unit_rings(n, d)[:j]) + i
            color = hexes[k % 12] if c.units else "#7d8a8d"  # no subunits given: one bundle
            out.append(Circle(ux, uy, d / 2, fill="#fbfaf6", stroke=OUTLINE, width=0.28))
            out.append(Circle(ux, uy, d / 2, fill="none", stroke=color, width=0.2))
            for fx, fy in pts:
                out.append(Circle(ux + fx, uy + fy, fiber / 2 * 0.9, fill=color, stroke=color,
                                  width=0.01))  # fmt: skip
    return out


def unit_fill_mm(n: int, core_mm: float) -> float:
    """The largest diameter ``n`` round units can have and still lie, in the rings ``rings``
    gives, inside a core of radius ``core_mm``.

    Parameters
    ----------
    n
        How many units.
    core_mm
        The core's radius.

    Returns
    -------
    float
        The largest unit diameter, in mm.

    Examples
    --------
    >>> round(unit_fill_mm(1, 5.0), 3), round(unit_fill_mm(6, 5.0), 3)
    (10.0, 3.333)
    """
    if n == 1:
        return 2 * core_mm
    lo, hi = 0.0, core_mm
    for _ in range(60):
        mid = (lo + hi) / 2
        if rings(n, mid)[-1][0] + mid / 2 <= core_mm:
            lo = mid
        else:
            hi = mid
    return lo


def _unit_rings(n: int, d: float) -> list[tuple[float, int]]:
    return [(0.0, 1)] if n == 1 else rings(n, d)


def fits(c: CableConstruction) -> bool:
    """Whether the drawn tubes or subunits fit inside the jacket (they are worked out where the
    data sheet gives no size, so a misfit shows the working is off). The 432-fiber ALTOS's 36
    tubes of 2.5 mm don't fit its 21.2 mm in two rings: its construction needs checking.

    Parameters
    ----------
    c
        The cable.

    Returns
    -------
    bool
        Whether the tubes or subunits fit.

    Examples
    --------
    >>> [c.slug for c in cables() if not fits(c)]
    ['corning-altos-432']
    """
    from ..draw import Circle, Drawing

    inner = c.od_mm / 2 * (1 - 2 * JACKET_SHARE)
    shapes = cross_section(c)[2:]
    d = Drawing(items=[s for s in shapes if isinstance(s, Circle)])
    b = d.bounds()
    if b is None:
        return True
    return max(abs(b[0]), abs(b[1]), abs(b[2]), abs(b[3])) <= inner + 1e-6


__all__ = [
    "CONSTRUCTIONS", "JACKET_SHARE", "CableConstruction", "ConstructionError", "bundle_mm",
    "cable", "cables", "cross_section", "fits", "hex_points", "rings", "sources", "unit_fill_mm",
]  # fmt: skip
