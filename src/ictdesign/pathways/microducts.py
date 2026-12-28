"""Microducts for blown (jetted) fiber, and the micro cables that go in them.

A microduct is a small smooth tube. Fiber is blown through it with compressed air after the tube is
in place, so a tube left empty is a path for later. Microducts come alone or bundled in one jacket,
a tube cable, in HDPE for outdoors and in riser, plenum and low-smoke jackets for buildings. A tube
cable is laid in trays, conduit and raceway as any cable is: ``Product.line`` gives it as one.

>>> tube = Product.make("fp", 7, microduct="8.5-6", jacket="plenum")
>>> tube.label
'Plenum tube cable, 7-way 8.5/6 mm'
>>> line = tube.line(4)
>>> line.count, round(line.od_mm, 1)
(4, 26.9)

``check_jetting`` compares a cable with the tube it is blown into, by diameter:

>>> check_jetting(3.9, "8.5-6").status
'ok'

``pathways.blown_fiber`` follows paths through the couplers that join tubes, and
``pathways.microtrench`` lays them in a trench. Product data is Dura-Line's
(``data/duraline.toml``), published in inches, lb/ft and lb and converted here; every figure needs
validation. Dimensions are in mm, weights in kg/m and pull strengths in N.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .. import data
from .._compat import keywords
from ..cabling.cables import CableLine, FillError
from ..precision import at_least, within
from ..units import ft_to_m, in_to_mm, lb_per_ft_to_kg_per_m, lbf_to_n, mm_to_in


@dataclass(frozen=True, slots=True)
class MicroDuct:
    """A MicroDuct size: its outside diameter, nominal and least inside diameters."""

    od_mm: float
    id_mm: float  # nominal
    min_id_mm: float
    spec: Spec | None = None  # its published figures by itself, where its sheet gives them

    @property
    def label(self) -> str:
        return f"{self.od_mm:g}/{self.id_mm:g} mm"


@dataclass(frozen=True, slots=True)
class Spec:
    """Published figures for one bundle: nominal OD (or width), weight, bend radii, SWPS."""

    od_mm: float  # the width for flat bundles
    weight_kg_per_m: float
    bend_supported_mm: float  # post-installation
    bend_unsupported_mm: float  # during installation
    swps_n: float  # safe working pull strength
    height_mm: float | None = None  # flat and web bundles
    sheath_mm: float = 0.0  # its oversheath's thickness, with any armor's


def _spec(od_in: float, weight_lb_per_ft: float, bend_sup_in: float, bend_unsup_in: float,
          swps_lb: float, height_in: float | None = None, sheath_in: float = 0.0,
          ) -> Spec:  # fmt: skip
    """A bundle as published: inches, lb/ft and lb (force)."""
    return Spec(in_to_mm(od_in), lb_per_ft_to_kg_per_m(weight_lb_per_ft), in_to_mm(bend_sup_in),
                in_to_mm(bend_unsup_in), lbf_to_n(swps_lb),
                None if height_in is None else in_to_mm(height_in), in_to_mm(sheath_in),
                )  # fmt: skip


def _row_spec(row: dict[str, Any], od_key: str, height_in: float | None = None) -> Spec:
    return _spec(row[od_key], row["weight_lb_per_ft"], row["bend_supported_in"],
                 row["bend_unsupported_in"], row["swps_lb"], height_in,
                 row.get("oversheath_in", 0.0) + row.get("armor_in", 0.0))  # fmt: skip


MICRODUCTS = {
    r["slug"]: MicroDuct(r["od_mm"], r["id_mm"], in_to_mm(r["min_id_in"]),
                         _spec(mm_to_in(r["od_mm"]), r["weight_lb_per_ft"], r["bend_supported_in"],
                               r["bend_unsupported_in"], r["swps_lb"])
                         if "weight_lb_per_ft" in r else None)
    for r in data.rows("duraline", "microduct")
}  # fmt: skip
# Product data from data/duraline.toml (each row cites its data sheet).
# FuturePath round bundles, (ways, microduct) -> Spec.
ROUND = {(r["ways"], r["microduct"]): _row_spec(r, "od_in")
         for r in data.rows("duraline", "round")}  # fmt: skip
# Tube cables for indoors, and armored: (jacket, ways, microduct) -> Spec. One way is one tube.
INDOOR = {(r["jacket"], r["ways"], r["microduct"]): _row_spec(r, "od_in")
          for r in data.rows("duraline", "indoor")}  # fmt: skip
JACKETS = {
    "hdpe": "HDPE",
    "riser": "Riser",
    "plenum": "Plenum",
    "lszh": "Low-smoke, zero-halogen",
    "armored": "Armored",
}
# Flat bundles (microducts side by side in one row): the height is the microduct OD plus the
# oversheath twice.
FLAT = {
    (r["ways"], r["microduct"]): _row_spec(
        r, "width_in", mm_to_in(MICRODUCTS[r["microduct"]].od_mm) + 2 * r["oversheath_in"]
    )
    for r in data.rows("duraline", "flat")
}
# FuturePath Flex: microducts joined by an HDPE web.
FLEX = {(r["ways"], r["microduct"]): _row_spec(r, "width_in", r["height_in"])
        for r in data.rows("duraline", "flex")}  # fmt: skip
# FuturePath Hybrid 10-way: 2 x 1-1/2" TSDR 11 conduit + 8 x 18/14 mm.
_HY = data.load("duraline")["hybrid"]
HYBRID = _row_spec(_HY, "od_in", _HY["height_in"])
HYBRID_WIDTH_MM = in_to_mm(_HY["width_in"])
HYBRID_CONDUIT_MM = (
    in_to_mm(_HY["conduit_od_in"]),
    in_to_mm(_HY["conduit_min_id_in"]),
)  # OD, min ID

KINDS = {
    "md": "MicroDuct",
    "fp": "FuturePath",
    "flat": "FuturePath flat",
    "flex": "FuturePath Flex",
    "hybrid": "FuturePath Hybrid 10-way",
}
MAX_STACK = 6  # of one product


@dataclass(frozen=True, slots=True)
class Product:
    """One product, ``count`` of them stacked. Make one with ``Product.make`` to check that it
    is offered."""

    kind: str  # a key of KINDS
    ways: int
    microduct: str  # a key of MICRODUCTS ("18-14" for the hybrid)
    count: int = 1  # stacked one above another
    on_edge: bool = False  # flat and Flex bundles stood on their long side
    jacket: str = "hdpe"  # a key of JACKETS

    @classmethod
    @keywords("microduct", "count", "on_edge", "jacket")
    def make(cls, kind: str, ways: int = 1, *, microduct: str = "", count: int = 1,
             on_edge: bool = False, jacket: str = "hdpe") -> Product:  # fmt: skip
        if kind not in KINDS:
            raise FillError(f"“{kind}” is not a product; use {', '.join(KINDS)}.")
        if not 1 <= count <= MAX_STACK:
            raise FillError(f"Stack 1 to {MAX_STACK} of one product.")
        if on_edge and kind not in ("flat", "flex"):
            raise FillError("Only flat and Flex bundles can be stood on edge.")
        if jacket not in JACKETS:
            raise FillError(f"“{jacket}” is not a jacket; use {', '.join(JACKETS)}.")
        if jacket != "hdpe":
            return cls._indoor(kind, ways, microduct, count, jacket)
        if kind == "hybrid":
            return cls("hybrid", 10, "18-14", count)
        if kind == "md":
            if microduct not in MICRODUCTS:
                raise FillError(
                    f"Give a MicroDuct size: one of {', '.join(MICRODUCTS)} (OD-ID, mm)."
                )
            return cls("md", 1, microduct, count)
        sizes = options_for(kind)
        if microduct not in sizes.get(ways, []):
            offered = "; ".join(f"{w}-way: {', '.join(m)}" for w, m in sizes.items())
            raise FillError(
                f"{KINDS[kind]} does not come as {ways}-way {microduct}. Offered: {offered}."
            )
        return cls(kind, ways, microduct, count, on_edge)

    @classmethod
    def _indoor(cls, kind: str, ways: int, microduct: str, count: int, jacket: str) -> Product:
        ways = 1 if kind == "md" else ways
        if kind not in ("md", "fp") or (jacket, ways, microduct) not in INDOOR:
            offered = ", ".join(f"{w}-way {m}" for j, w, m in INDOOR if j == jacket)
            raise FillError(
                f"No {JACKETS[jacket]} tube cable is on file as {ways}-way {microduct} "
                f"{KINDS[kind]}. Offered: {offered}."
            )
        return cls("md" if ways == 1 else "fp", ways, microduct, count, jacket=jacket)

    @property
    def spec(self) -> Spec | None:
        """Published figures; None for a single MicroDuct whose sheet gives none."""
        if self.jacket != "hdpe":
            return INDOOR[(self.jacket, self.ways, self.microduct)]
        if self.kind == "md":
            return MICRODUCTS[self.microduct].spec
        if self.kind == "fp":
            return ROUND[(self.ways, self.microduct)]
        if self.kind == "flat":
            return FLAT[(self.ways, self.microduct)]
        if self.kind == "flex":
            return FLEX[(self.ways, self.microduct)]
        if self.kind == "hybrid":
            return HYBRID
        return None  # pragma: no cover - make() offers no other kind

    @property
    def label(self) -> str:
        md = MICRODUCTS[self.microduct].label
        if self.jacket != "hdpe":
            what = "microduct" if self.kind == "md" else f"tube cable, {self.ways}-way"
            return f"{JACKETS[self.jacket]} {what} {md}"
        if self.kind == "md":
            return f"MicroDuct {md}"
        if self.kind == "hybrid":
            return 'FuturePath Hybrid 10-way (2 × 1-1/2" TSDR 11 + 8 × 18/14 mm)'
        text = f"{KINDS[self.kind]} {self.ways}-way {md}"
        return text + (", on edge" if self.on_edge else "")

    @property
    def pathways(self) -> int:
        return 1 if self.kind == "md" else self.ways

    @property
    def microducts(self) -> int:
        """MicroDucts across all ``count`` stacked copies (the hybrid's conduits don't count)."""
        per = 8 if self.kind == "hybrid" else self.pathways
        return per * self.count

    @property
    def size_mm(self) -> tuple[float, float]:
        """Width and height as placed in the trench."""
        if self.kind == "md":
            d = MICRODUCTS[self.microduct].od_mm
            return d, d
        spec = self.spec
        assert spec is not None
        if self.kind == "fp":
            return spec.od_mm, spec.od_mm
        width = HYBRID_WIDTH_MM if self.kind == "hybrid" else spec.od_mm
        height = spec.height_mm or spec.od_mm
        return (height, width) if self.on_edge else (width, height)

    @property
    def area_mm2(self) -> float:
        """Cross-section it takes up, for the fill volume."""
        w, h = self.size_mm
        if self.kind in ("md", "fp", "hybrid"):  # the hybrid is roughly round
            return math.pi / 4 * w * h
        # a row of round ducts in a stadium-shaped sheath
        short, long = min(w, h), max(w, h)
        return short * (long - short) + math.pi / 4 * short**2

    @property
    def weight_kg_per_m(self) -> float | None:
        """One of it; None for a bare MicroDuct whose sheet gives none."""
        return self.spec.weight_kg_per_m if self.spec else None

    def line(self, count: int = 1, *, cable_kg_per_m: float = 0.0) -> CableLine:
        """``count`` of it as cables, for the fill, load and route of a tray, conduit or raceway:
        its outside diameter (the long side of a flat one), its weight with ``cable_kg_per_m`` of
        cables blown in, its safe pull and the bend radius it needs while it is pulled."""
        spec = self.spec
        weight = spec.weight_kg_per_m + cable_kg_per_m if spec else None
        return CableLine(self.label, max(self.size_mm), count, weight,
                         spec.swps_n if spec else None, None,
                         spec.bend_unsupported_mm if spec else None)  # fmt: skip


def options_for(kind: str) -> dict[int, list[str]]:
    """Ways → microduct sizes available for a bundle kind.

    Parameters
    ----------
    kind
        ``fp``, ``flat`` or ``flex``.

    Returns
    -------
    dict[int, list[str]]
        The microduct sizes, by ways.
    """
    table = {"fp": ROUND, "flat": FLAT, "flex": FLEX}.get(kind, {})
    out: dict[int, list[str]] = {}
    for ways, md in table:
        out.setdefault(ways, []).append(md)
    return out


def catalog() -> dict[str, dict[str, list[str]]]:
    """What each product kind comes in: kind -> {ways: [microducts]}."""
    out = {kind: {str(w): mds for w, mds in options_for(kind).items()}
           for kind in ("fp", "flat", "flex")}  # fmt: skip
    out["md"] = {"1": list(MICRODUCTS)}
    out["hybrid"] = {"10": ["18-14"]}
    return out


_JET = data.load("duraline")["jetting"]
JETTING_RATIO = (_JET["min_ratio"], _JET["max_ratio"])  # cable OD / MicroDuct ID
JETTING_SOURCE = _JET["source"]
_BLOW = data.load("duraline")["blowing"]
MAX_BLOWN_M = ft_to_m(_BLOW["max_length_ft"])
BLOWING_SOURCE = _BLOW["source"]


@dataclass(frozen=True, slots=True)
class MicroCableType:
    """A typical micro cable, from data/micro_cables.toml."""

    label: str
    fibers: int
    od_mm: float
    weight_kg_per_m: float
    max_tension_n: float  # short-term, installation
    source: str


MICRO_CABLES = {
    row["slug"]: MicroCableType(
        row["label"],
        int(row["fibers"]),
        data.required(row, "od", data.LENGTH_MM),
        data.required(row, "weight", data.WEIGHT_KG_PER_M),
        data.required(row, "max_tension", data.FORCE_N),
        row["source"],
    )
    for row in data.rows("micro_cables", "micro_cable")
}


@dataclass(frozen=True, slots=True)
class MicroCable:
    """A cable jetted into MicroDuct ``way`` (1, 2, …, across the stacked copies too) of the
    ``product``-th product (1, 2, … in input order)."""

    product: int
    way: int
    od_mm: float
    label: str = ""
    fibers: int | None = None
    cable_type: str | None = None  # a key of MICRO_CABLES, or None for a custom cable

    @classmethod
    def of(cls, product: int, way: int, cable_type: str) -> MicroCable:
        """A typical micro cable from MICRO_CABLES, in MicroDuct ``way`` of ``product``."""
        if cable_type not in MICRO_CABLES:
            raise FillError(f"“{cable_type}” is not a micro cable; use {', '.join(MICRO_CABLES)}.")
        t = MICRO_CABLES[cable_type]
        return cls(product, way, t.od_mm, t.label, t.fibers, cable_type)

    @property
    def type(self) -> MicroCableType | None:
        return MICRO_CABLES.get(self.cable_type) if self.cable_type else None

    @property
    def name(self) -> str:
        """For reports: the label, else the fiber count and OD."""
        if self.label:
            return self.label
        fibers = f"{self.fibers}F " if self.fibers else ""
        return f"{fibers}{self.od_mm:g} mm cable"

    @property
    def weight_kg_per_m(self) -> float | None:
        return self.type.weight_kg_per_m if self.type else None

    @property
    def max_tension_n(self) -> float | None:
        return self.type.max_tension_n if self.type else None

    def __post_init__(self) -> None:
        if self.cable_type is not None and self.cable_type not in MICRO_CABLES:
            raise FillError(
                f"“{self.cable_type}” is not a micro cable; use {', '.join(MICRO_CABLES)}."
            )
        if not (math.isfinite(self.od_mm) and 1.0 <= self.od_mm <= 30.0):
            raise FillError("A MicroDuct cable's OD must be between 1 and 30 mm.")
        if self.fibers is not None and not 1 <= self.fibers <= 1728:
            raise FillError("A fiber count must be between 1 and 1728.")


@dataclass(frozen=True, slots=True)
class JettingCheck:
    """A cable against the MicroDuct it is blown into: the ratio of the cable's OD to the duct's
    ID, and the area fill that follows."""

    cable: MicroCable
    microduct: str  # key of MICRODUCTS
    ratio: float  # cable OD / MicroDuct ID

    @property
    def id_mm(self) -> float:
        return MICRODUCTS[self.microduct].id_mm

    @property
    def area_ratio(self) -> float:
        """Cable area / MicroDuct inside area: the fill by area, (OD / ID)²."""
        return self.ratio**2

    @property
    def status(self) -> str:
        """The fill against the jetting ratio range: ``"low"``, ``"ok"`` or ``"high"``."""
        low, high = JETTING_RATIO
        if not at_least(self.ratio, low):
            return "low"
        return "high" if not within(self.ratio, high) else "ok"

    @property
    def passes(self) -> bool:
        return self.status == "ok"


@dataclass(frozen=True, slots=True)
class MicroDuctFill:
    """One MicroDuct of the trench and the cable in it, if any."""

    product: int  # 1, 2, … in input order
    way: int  # 1, 2, … across the product's stacked copies
    microduct: str  # key of MICRODUCTS
    check: JettingCheck | None  # None: empty, a spare

    @property
    def id_mm(self) -> float:
        return MICRODUCTS[self.microduct].id_mm

    @property
    def cable(self) -> MicroCable | None:
        return self.check.cable if self.check else None

    @property
    def status(self) -> str:
        """``"spare"``, or the jetting check's ``"low"``, ``"ok"`` or ``"high"``."""
        return self.check.status if self.check else "spare"


@dataclass(frozen=True, slots=True)
class MicroCableLine:
    """Identical cables in the trench, counted: an itemised line for a bill of materials."""

    cable: MicroCable  # the first of them; product and way are not meaningful here
    count: int

    @property
    def fibers_total(self) -> int | None:
        return self.cable.fibers * self.count if self.cable.fibers else None

    def weight_kg(self, length_m: float) -> float | None:
        w = self.cable.weight_kg_per_m
        return w * self.count * length_m if w is not None else None


def check_jetting(od_mm: float, microduct: str) -> JettingCheck:
    """Compare a cable of ``od_mm`` with the microduct it is blown into.

    Parameters
    ----------
    od_mm
        The cable's outside diameter.
    microduct
        A key of ``MICRODUCTS``, such as ``8.5-6``.

    Returns
    -------
    JettingCheck
        The ratio of the cable's diameter to the tube's, and whether it is in the range for
        jetting.
    """
    if microduct not in MICRODUCTS:
        raise FillError(f"Give a MicroDuct size: one of {', '.join(MICRODUCTS)} (OD-ID, mm).")
    return JettingCheck(MicroCable(1, 1, od_mm), microduct, od_mm / MICRODUCTS[microduct].id_mm)
