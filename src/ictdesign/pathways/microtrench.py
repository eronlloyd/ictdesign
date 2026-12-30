"""Microtrench layout: Dura-Line MicroDucts and FuturePath bundles in a narrow saw-cut trench.

A microtrench is a narrow cut (typically 0.5–2.25 in, about 13–57 mm, wide and 8–16 in, about
200–400 mm, deep, per Dura-Line's MicroTrench installation guidance) with the ducts laid at the
bottom on optional sand bedding, backfilled (flowable fill or grout) and sealed at the surface
with a cap. Products are stacked from the bottom of the trench up.

Dimensions are in mm, weights in kg/m, pull strengths in N and quantities in m³ and liters.
Product data is from Dura-Line's FuturePath (DL.FP-10.22), FuturePath Flex 2-way and FuturePath
Hybrid 10-way data sheets; the bundle figures are published in inches, lb/ft and lb, and are
converted when they are read (``pathways.microducts``, which has the products themselves).
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field

from .. import data
from ..cabling.cables import FillError
from ..precision import at_least, fmt, within
from ..units import in_to_mm
from .microducts import (  # noqa: F401 (the names this module had before pathways.microducts)
    FLAT,
    FLEX,
    HYBRID,
    HYBRID_CONDUIT_MM,
    HYBRID_WIDTH_MM,
    JETTING_RATIO,
    JETTING_SOURCE,
    KINDS,
    MAX_STACK,
    MICRO_CABLES,
    MICRODUCTS,
    ROUND,
    JettingCheck,
    MicroCable,
    MicroCableLine,
    MicroCableType,
    MicroDuct,
    MicroDuctFill,
    Product,
    Spec,
    catalog,
    options_for,
)

MAX_ITEMS = 8


# --- trench ------------------------------------------------------------------------------------

FILLS = {
    "flowable": "Flowable fill (CLSM)",
    "grout": "Cementitious grout",
    "sand": "Clean sand, compacted",
}
DEFAULT_FILL = "flowable"
DEFAULT_BED_MM, DEFAULT_CAP_MM, DEFAULT_COVER_MM = in_to_mm(0.5), in_to_mm(2.0), in_to_mm(6.0)
TYPICAL_WIDTH_MM = (in_to_mm(0.5), in_to_mm(2.25))  # Dura-Line MicroTrench guidance
TYPICAL_DEPTH_MM = (in_to_mm(8.0), in_to_mm(16.0))
_MIN_WIDTH_MM, _MAX_WIDTH_MM = in_to_mm(0.25), in_to_mm(6.0)
_MIN_DEPTH_MM, MAX_DEPTH_MM = in_to_mm(2.0), in_to_mm(36.0)
_MAX_LAYER_MM = in_to_mm(24.0)  # bed, cap and cover
_MIN_COVER_MM = in_to_mm(1.0)
SIDE_CLEARANCE_MM = in_to_mm(0.0625)  # each side, so a product can be pushed to the bottom


# Cover presets, from data/microtrench_cover.toml (examples from published standards).
@dataclass(frozen=True, slots=True)
class CoverRequirement:
    """A minimum cover over the ducts in a microtrench, with the rule it comes from."""

    label: str
    min_cover_mm: float
    source: str


COVER_REQUIREMENTS = {
    row["slug"]: CoverRequirement(
        row["label"], data.required(row, "min_cover", data.LENGTH_MM), row["source"]
    )  # fmt: skip
    for row in data.rows("microtrench_cover", "cover")
}


def _check(value: float, what: str, low: float, high: float) -> None:
    if not (math.isfinite(value) and (at_least(value, low) and within(value, high))):
        raise FillError(f"The {what} must be between {low:g} and {high:g} mm.")


@dataclass(frozen=True, slots=True)
class TrenchInput:
    """A microtrench to lay out: its width and depth, the products stacked in it from the bottom,
    the bedding, cap, fill and cover, the cover rule, and the cables in the MicroDucts."""

    width_mm: float
    depth_mm: float
    products: tuple[Product, ...]
    bed_mm: float = DEFAULT_BED_MM
    cap_mm: float = DEFAULT_CAP_MM
    cover_mm: float = DEFAULT_COVER_MM  # minimum, surface to top of the ducts
    fill: str = DEFAULT_FILL
    cover_requirement: str | None = None  # a key of COVER_REQUIREMENTS; None: cover_mm
    cables: tuple[MicroCable, ...] = ()  # at most one in each MicroDuct

    @property
    def required_cover_mm(self) -> float:
        if self.cover_requirement is None:
            return self.cover_mm
        return COVER_REQUIREMENTS[self.cover_requirement].min_cover_mm

    @property
    def cover_source(self) -> str:
        if self.cover_requirement is None:
            return "As entered"
        return COVER_REQUIREMENTS[self.cover_requirement].source

    def __post_init__(self):
        _check(self.width_mm, "trench width", _MIN_WIDTH_MM, _MAX_WIDTH_MM)
        _check(self.depth_mm, "trench depth", _MIN_DEPTH_MM, MAX_DEPTH_MM)
        _check(self.bed_mm, "bedding depth", 0, _MAX_LAYER_MM)
        _check(self.cap_mm, "surface cap", 0, _MAX_LAYER_MM)
        _check(self.cover_mm, "minimum cover", _MIN_COVER_MM, _MAX_LAYER_MM)
        if self.fill not in FILLS:
            raise FillError(f"“{self.fill}” is not a backfill; use {', '.join(FILLS)}.")
        if not self.products:
            raise FillError("Add at least one product to the trench.")
        if len(self.products) > MAX_ITEMS:
            raise FillError(f"Use at most {MAX_ITEMS} products.")
        if self.cover_requirement is not None and self.cover_requirement not in COVER_REQUIREMENTS:
            raise FillError(
                f"“{self.cover_requirement}” is not a cover requirement; use "
                f"{', '.join(COVER_REQUIREMENTS)}."
            )
        seen = set()
        for cable in self.cables:
            if not 1 <= cable.product <= len(self.products):
                raise FillError(f"There is no product {cable.product} to put a cable in.")
            ways = self.products[cable.product - 1].microducts
            if not 1 <= cable.way <= ways:
                raise FillError(
                    f"Product {cable.product} has MicroDucts 1 to {ways}; there is no {cable.way}."
                )
            if (cable.product, cable.way) in seen:
                raise FillError(
                    f"Product {cable.product}, MicroDuct {cable.way} already has a cable; "
                    "one cable per MicroDuct."
                )
            seen.add((cable.product, cable.way))


@dataclass(frozen=True, slots=True)
class Placed:
    """A product placed in the trench: its center from the trench's left wall and below the
    surface, and its size."""

    product: Product
    x_mm: float  # center, from the trench's left wall
    y_mm: float  # center, below the surface
    width_mm: float
    height_mm: float


@dataclass(frozen=True, slots=True)
class TooWide:
    """A product wider than the trench leaves room for, and its width."""

    product: Product
    width_mm: float


@dataclass(frozen=True)
class TrenchResult:
    """A microtrench laid out: each product placed, the stack's height, the widest product and
    those too wide for the trench, with the cover and checks as properties."""

    inp: TrenchInput
    placed: list[Placed]
    stack_height_mm: float
    widest_mm: float
    too_wide: list[TooWide] = field(default_factory=list)

    @property
    def fill_label(self) -> str:
        label = FILLS[self.inp.fill]
        return label[0].lower() + label[1:]

    @property
    def pathways(self) -> int:
        return sum(p.pathways * p.count for p in self.inp.products)

    @property
    def top_of_ducts_mm(self) -> float:
        """Depth from the surface to the top of the highest duct."""
        return self.inp.depth_mm - self.inp.bed_mm - self.stack_height_mm

    @property
    def fill_depth_mm(self) -> float:
        """Backfill from the top of the ducts up to the underside of the cap."""
        return self.top_of_ducts_mm - self.inp.cap_mm

    @property
    def usable_width_mm(self) -> float:
        return self.inp.width_mm - 2 * SIDE_CLEARANCE_MM

    @property
    def cover_short(self) -> bool:
        return not at_least(self.top_of_ducts_mm, self.inp.required_cover_mm)

    @property
    def bottom_of_trench_mm(self) -> float:
        return self.inp.depth_mm

    @property
    def jetting(self) -> list[JettingCheck]:
        """Each cable's fill ratio in its MicroDuct (Dura-Line: 50–75% by diameter)."""
        out = []
        for c in self.inp.cables:
            md = self.inp.products[c.product - 1].microduct
            out.append(JettingCheck(c, md, c.od_mm / MICRODUCTS[md].id_mm))
        return out

    @property
    def microduct_fills(self) -> list[MicroDuctFill]:
        """Every MicroDuct in the trench, product by product, with its cable or as a spare."""
        checks = {(j.cable.product, j.cable.way): j for j in self.jetting}
        out = []
        for i, p in enumerate(self.inp.products, 1):
            for way in range(1, p.microducts + 1):
                out.append(MicroDuctFill(i, way, p.microduct, checks.get((i, way))))
        return out

    @property
    def cable_lines(self) -> list[MicroCableLine]:
        """The cables, counted by kind (type, or OD, fibers and label), in input order."""
        counts: dict[tuple, list] = {}
        for c in self.inp.cables:
            key = (c.cable_type, c.od_mm, c.fibers, c.label)
            counts.setdefault(key, [c, 0])[1] += 1
        return [MicroCableLine(c, n) for c, n in counts.values()]

    @property
    def fibers_total(self) -> int:
        return sum(c.fibers or 0 for c in self.inp.cables)

    @property
    def spares(self) -> int:
        """MicroDucts with no cable."""
        return sum(1 for f in self.microduct_fills if f.check is None)

    @property
    def into_cap(self) -> bool:
        return within(self.top_of_ducts_mm, self.inp.cap_mm)

    @property
    def width_typical(self) -> bool:
        return at_least(self.inp.width_mm, TYPICAL_WIDTH_MM[0]) and within(
            self.inp.width_mm, TYPICAL_WIDTH_MM[1]
        )

    @property
    def depth_typical(self) -> bool:
        return at_least(self.inp.depth_mm, TYPICAL_DEPTH_MM[0]) and within(
            self.inp.depth_mm, TYPICAL_DEPTH_MM[1]
        )

    @property
    def has_hybrid(self) -> bool:
        return any(p.kind == "hybrid" for p in self.inp.products)

    @property
    def passes(self) -> bool:
        return not (self.too_wide or self.cover_short or self.into_cap) and all(
            j.passes for j in self.jetting
        )

    @property
    def issues(self) -> list[str]:
        out = []
        for item in self.too_wide:
            p = item.product
            edge = p.kind in ("flat", "flex") and not p.on_edge
            hint = " Stand it on edge, or widen the trench." if edge else " Widen the trench."
            out.append(
                f"{p.label} is {fmt(item.width_mm, 'mm')} wide; the {self.inp.width_mm:g} mm "
                f"trench leaves {fmt(self.usable_width_mm, 'mm')} after {SIDE_CLEARANCE_MM:g} mm "
                f"each side.{hint}"
            )
        if self.cover_short:
            out.append(
                f"The top duct is {fmt(max(self.top_of_ducts_mm, 0), 'mm')} below the surface, "
                f"less than the {self.inp.required_cover_mm:g} mm minimum cover. Deepen the trench "
                "or place fewer products."
            )
        if self.into_cap:
            out.append("The ducts reach into the surface cap; deepen the trench.")
        low, high = JETTING_RATIO
        for j in self.jetting:
            if j.passes:
                continue
            name = j.cable.label or f"The {j.cable.od_mm:g} mm cable"
            advice = "a smaller MicroDuct" if j.status == "low" else "a larger MicroDuct"
            out.append(
                f"{name} fills {j.ratio:.0%} of its {j.id_mm:g} mm MicroDuct by diameter, outside "
                f"the {low:.0%}–{high:.0%} jetting range; use {advice}."
            )
        return out

    # quantities for a length of trench
    def spoil_m3(self, length_m: float) -> float:
        return self.inp.width_mm * self.inp.depth_mm / 1e6 * length_m

    def bed_m3(self, length_m: float) -> float:
        return self.inp.width_mm * self.inp.bed_mm / 1e6 * length_m

    @property
    def duct_area_mm2(self) -> float:
        return sum(p.area_mm2 * p.count for p in self.inp.products)

    def fill_m3(self, length_m: float) -> float:
        """Backfill around and over the ducts, up to the cap."""
        inp = self.inp
        area = inp.width_mm * (inp.depth_mm - inp.bed_mm - inp.cap_mm) - self.duct_area_mm2
        return max(area, 0.0) / 1e6 * length_m

    def cap_l(self, length_m: float) -> float:
        """Liters of surface sealant or cap material."""
        return self.inp.width_mm * self.inp.cap_mm / 1e6 * length_m * 1000

    def product_weights_kg(self, length_m: float) -> list[tuple[Product, float | None]]:
        """Each product with its weight in ``length_m`` of trench, if published."""
        return [(p, p.weight_kg_per_m * p.count * length_m if p.weight_kg_per_m else None)
                for p in self.inp.products]  # fmt: skip


def calculate(inp: TrenchInput) -> TrenchResult:
    """Stack the products in a microtrench and check it.

    Parameters
    ----------
    inp
        The trench and its products.

    Returns
    -------
    TrenchResult
    """
    placed = []
    too_wide = []
    y = inp.depth_mm - inp.bed_mm  # bottom of the next product
    widest = 0.0
    for product in inp.products:
        w, h = product.size_mm
        widest = max(widest, w)
        for _ in range(product.count):
            placed.append(Placed(product, inp.width_mm / 2, y - h / 2, w, h))
            y -= h
        if not within(w, inp.width_mm - 2 * SIDE_CLEARANCE_MM):
            too_wide.append(TooWide(product, w))
    stack = inp.depth_mm - inp.bed_mm - y
    return TrenchResult(inp, placed, stack, widest, too_wide)
