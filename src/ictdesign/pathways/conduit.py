"""Conduit fill calculations (NEC Chapter 9, Tables 1 and 4).

Cables are treated as circles of their outside diameter. Conduit internal areas are the
published NEC Table 4 values (in²), converted to mm² when this module loads. Sizes are keyed
by metric designator, 16 to 155 (``CONDUIT_SIZES``): ``pathways.sizes`` has each one's trade size.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

from ..cabling.cables import CableLine, Compartment, FillError, merge_lines
from ..precision import at_least, fmt, within
from ..units import in2_to_mm2, in_to_mm
from . import pull as pulling
from .sizes import TRADE_SIZES

CONDUIT_SIZES = (16, 21, 27, 35, 41, 53, 63, 78, 91, 103, 129, 155)  # metric designators
FLEXIBLE = ("ent", "fmc")  # bent by hand from the conduit itself, with no elbows


@dataclass(frozen=True, slots=True)
class ConduitType:
    """A conduit type: its label, the standard it comes from and its internal area at each
    metric designator."""

    label: str
    reference: str
    areas_mm2: dict[int, float]  # metric designator -> total internal area


def _areas(*sq_in: float) -> dict[int, float]:
    """NEC Table 4 total areas (100%), published in square inches, from the smallest size up."""
    return {size: in2_to_mm2(a) for size, a in zip(CONDUIT_SIZES, sq_in, strict=False)}


# ENT comes in sizes 16 to 41 here: no larger one has an outside diameter on file. The FMC and
# IMC areas agree with the bores Southwire and Wheatland list (needs validation, pending).
CONDUIT_TYPES = {
    "emt": ConduitType(
        "EMT",
        "NEC Art. 358",
        _areas(0.304, 0.533, 0.864, 1.496, 2.036, 3.356, 5.858, 8.846, 11.545, 14.753),
    ),
    "rmc": ConduitType(
        "Rigid metal conduit (RMC)",
        "NEC Art. 344",
        _areas(
            0.314, 0.549, 0.887, 1.526, 2.071, 3.408, 4.866, 7.499, 10.010, 12.882, 20.212, 29.158
        ),
    ),
    "pvc40": ConduitType(
        "PVC Schedule 40",
        "NEC Art. 352",
        _areas(
            0.285, 0.508, 0.832, 1.453, 1.986, 3.291, 4.695, 7.268, 9.737, 12.554, 19.761, 28.567
        ),
    ),
    "pvc80": ConduitType(
        "PVC Schedule 80",
        "NEC Art. 352",
        _areas(
            0.217, 0.409, 0.688, 1.237, 1.711, 2.874, 4.119, 6.442, 8.688, 11.258, 17.855, 25.598
        ),
    ),
    "imc": ConduitType(
        "Intermediate metal conduit (IMC)",
        "NEC Art. 342",
        _areas(0.342, 0.586, 0.959, 1.647, 2.225, 3.630, 5.135, 7.922, 10.584, 13.631),
    ),
    "ent": ConduitType(
        "Electrical nonmetallic tubing (ENT)",
        "NEC Art. 362",
        _areas(0.246, 0.454, 0.785, 1.410, 1.936),
    ),
    "fmc": ConduitType(
        "Flexible metal conduit (FMC)",
        "NEC Art. 348",
        _areas(0.317, 0.533, 0.817, 1.277, 1.858, 3.269, 4.909, 7.069, 9.621, 12.566),
    ),
}


# --- subducts (innerducts) ---------------------------------------------------------------------

DEFAULT_SUBDUCT_LIMIT = 40.0  # percent; configurable per subduct
MAX_SUBDUCTS = 12
_MIN_SUBDUCT_ID_MM, _MAX_SUBDUCT_OD_MM = in_to_mm(0.25), in_to_mm(6.0)
SubductKind = Literal["solid", "mesh"]
SOLID: SubductKind = "solid"
_MESH: SubductKind = "mesh"


@dataclass(frozen=True, slots=True)
class SubductType:
    """A subduct (innerduct) type: its label and inside and outside diameters."""

    label: str
    inner_mm: float
    outer_mm: float


def _hdpe(label: str, id_in: float, od_in: float) -> SubductType:
    return SubductType(label, in_to_mm(id_in), in_to_mm(od_in))


# Solid HDPE innerduct, ASTM F2160 SDR 13.5, nominal dimensions (published in inches) from a
# manufacturer table; real products vary within tolerance, so use custom sizes for exact values.
HDPE_SUBDUCTS = {
    "hdpe-1": _hdpe('HDPE 1" SDR 13.5', 1.101, 1.315),
    "hdpe-1.25": _hdpe('HDPE 1-1/4" SDR 13.5', 1.394, 1.660),
    "hdpe-1.5": _hdpe('HDPE 1-1/2" SDR 13.5', 1.598, 1.900),
    "hdpe-2": _hdpe('HDPE 2" SDR 13.5', 2.002, 2.375),
}
CUSTOM_SUBDUCTS = {SOLID: "Solid (polymer), custom size", _MESH: "Mesh fabric, custom size"}


@dataclass(frozen=True, slots=True)
class SubductSpec:
    """A subduct, modeled as a round tube of the given inside and outside diameters.

    Mesh fabric ducts (for example MaxCell) are flat when empty and open as cables are pulled
    in, so the inside diameter is the size the loaded duct is expected to open to; their
    wall is very thin, so the outside diameter defaults to the inside diameter. Make one with
    ``SubductSpec.preset`` or ``SubductSpec.custom``.
    """

    type_slug: str  # a key of HDPE_SUBDUCTS, or "solid" or "mesh"
    kind: SubductKind
    label: str
    inner_mm: float
    outer_mm: float
    limit_pct: float = DEFAULT_SUBDUCT_LIMIT
    name: str = ""  # optional name given by the user

    def __post_init__(self):
        if not (math.isfinite(self.limit_pct) and 1 <= self.limit_pct <= 100):
            raise FillError("A subduct’s fill limit must be between 1 and 100 percent.")
        if self.is_preset:
            return
        if not (
            at_least(self.inner_mm, _MIN_SUBDUCT_ID_MM)
            and within(self.inner_mm, _MAX_SUBDUCT_OD_MM)
        ):
            raise FillError(
                f"Subduct inside diameter must be between {_MIN_SUBDUCT_ID_MM:g} and "
                f"{_MAX_SUBDUCT_OD_MM:g} mm."
            )
        max_outer = _MAX_SUBDUCT_OD_MM + in_to_mm(1)
        if (self.outer_mm < self.inner_mm or (self.kind == SOLID and self.outer_mm <= self.inner_mm)
                or not within(self.outer_mm, max_outer)):  # fmt: skip
            raise FillError(
                "A subduct’s outside diameter must be larger than its inside diameter "
                f"(and at most {max_outer:g} mm)."
            )

    @classmethod
    def preset(cls, slug: str, limit_pct: float = DEFAULT_SUBDUCT_LIMIT,
               *, name: str = "") -> SubductSpec:  # fmt: skip
        sub = HDPE_SUBDUCTS.get(slug)
        if sub is None:
            raise FillError(
                f"“{slug}” is not a known subduct type; use solid, mesh or one of "
                f"{', '.join(HDPE_SUBDUCTS)}."
            )
        return cls(slug, SOLID, sub.label, sub.inner_mm, sub.outer_mm, limit_pct, name)

    @classmethod
    def custom(cls, kind: SubductKind, inner_mm: float, *, outer_mm: float | None = None,
               limit_pct: float = DEFAULT_SUBDUCT_LIMIT,
               name: str = "") -> SubductSpec:  # fmt: skip
        if kind not in CUSTOM_SUBDUCTS:
            raise FillError(f"“{kind}” is not a custom subduct kind; use solid or mesh.")
        if outer_mm is None:
            if kind == SOLID:
                raise FillError("Enter an outside diameter for each solid subduct.")
            outer_mm = inner_mm
        label = "Solid subduct" if kind == SOLID else "Mesh fabric subduct"
        return cls(kind, kind, label, inner_mm, outer_mm, limit_pct, name)

    @property
    def is_preset(self) -> bool:
        return self.type_slug in HDPE_SUBDUCTS

    @property
    def area_mm2(self) -> float:
        """Inside (cable-carrying) area."""
        return math.pi / 4 * self.inner_mm**2

    @property
    def outer_area_mm2(self) -> float:
        return math.pi / 4 * self.outer_mm**2


@dataclass(frozen=True, slots=True)
class Subduct:
    """A subduct in a conduit and the cables in it."""

    spec: SubductSpec
    lines: list[CableLine]


@dataclass(frozen=True, slots=True)
class ConduitFillResult:
    """A conduit's fill: the conduit and its size, the cables loose in it and in each subduct,
    the areas they take, and the fill against the NEC Chapter 9 limits."""

    conduit_slug: str
    conduit_label: str
    reference: str
    size: int  # metric designator
    conduit_area_mm2: float
    lines: list[CableLine]  # cables lying loose in the conduit
    subducts: list[Compartment]
    subduct_specs: list[SubductSpec]
    all_lines: list[CableLine]  # every cable, merged by type (for the legend)
    total_count: int  # all cables, including those inside subducts
    total_area_mm2: float  # cross-section of all cables
    occupied_area_mm2: float  # loose cables plus the outside of each subduct
    fill_pct: float  # occupied area / conduit area
    limit_pct: float
    outer_passes: bool
    passes: bool  # the conduit and every subduct are within their limits
    max_area_mm2: float
    remaining_area_mm2: float
    min_size: int | None  # smallest size of this conduit type that passes
    pull: pulling.PullSummary | None = None  # pulling tension, when a run was given

    def __str__(self) -> str:
        said = "within" if self.passes else "over"
        return (f"{self.conduit_label} {self.size}: {self.total_count} cables, "
                f"{fmt(self.fill_pct, 'fill_pct')} full, {said} the limits "
                f"({self.limit_pct:g} % here)")  # fmt: skip

    @property
    def trade_size(self) -> str:
        return TRADE_SIZES[self.size].trade

    @property
    def bar_pct(self) -> float:
        return min(self.fill_pct, 100.0)

    @property
    def bar_passes(self) -> bool:
        return self.outer_passes

    @property
    def container_area_mm2(self) -> float:
        return self.conduit_area_mm2

    @property
    def subduct_area_mm2(self) -> float:
        return sum(spec.outer_area_mm2 for spec in self.subduct_specs)

    @property
    def loose_count(self) -> int:
        return sum(line.count for line in self.lines)

    @property
    def bore_mm(self) -> float:
        """Diameter of a circle of the conduit's internal area."""
        return math.sqrt(4 * self.conduit_area_mm2 / math.pi)

    @property
    def note(self) -> str:
        text = (
            "Limits per NEC Chapter 9, Table 1 (53% for one cable, 31% for two, 40% for three "
            f"or more); conduit areas from Table 4 ({self.reference}). Cable diameters are "
            "typical nominal values, so use the manufacturer’s figure for final design, and "
            "confirm against the code edition your jurisdiction has adopted."
        )
        if self.subducts:
            text += (
                " Each subduct counts as one cable (its outside diameter) toward the conduit "
                "limit. Subduct fill limits are set by you, since no code limit was applied; "
                "follow the subduct manufacturer’s guidance. Mesh fabric ducts open as cables "
                "are pulled in, so the diagram shows them at their entered inside diameter."
            )
        return text

    @property
    def pull_passes(self) -> bool:
        return self.pull is None or self.pull.passes


def fill_limit(cable_count: int) -> float:
    """Maximum fill fraction per NEC Chapter 9, Table 1.

    Parameters
    ----------
    cable_count
        How many cables.

    Returns
    -------
    float
        The fill fraction.
    """
    if cable_count == 1:
        return 0.53
    if cable_count == 2:
        return 0.31
    return 0.40


def calculate(
    conduit_slug: str,
    size: int,
    lines: Sequence[CableLine],
    *,
    subducts: Sequence[Subduct] = (),
    run: pulling.Run | None = None,
) -> ConduitFillResult:
    """Fill of a conduit of ``size`` (metric designator) with loose cables or subducts.

    Parameters
    ----------
    conduit_slug
        The conduit type's slug.
    size
        The metric designator.
    lines
        The cables.
    subducts
        The subducts, instead of loose cables.
    run
        The run, to work out the pull.

    Returns
    -------
    ConduitFillResult
        The result.
    """
    conduit = CONDUIT_TYPES.get(conduit_slug)
    if conduit is None:
        raise FillError(f"“{conduit_slug}” is not a supported conduit type.")
    if size not in conduit.areas_mm2:
        raise FillError(f"“{size}” is not a supported metric designator.")
    if not lines and not any(sub.lines for sub in subducts):
        raise FillError("Add at least one cable.")
    if len(subducts) > MAX_SUBDUCTS:
        raise FillError(f"Use at most {MAX_SUBDUCTS} subducts.")

    conduit_area = conduit.areas_mm2[size]
    loose_count = sum(line.count for line in lines)
    loose_area = sum(line.area_total_mm2 for line in lines)
    # Each subduct is one "cable" (its outside diameter) as far as the conduit is concerned.
    outer_count = loose_count + len(subducts)
    occupied = loose_area + sum(sub.spec.outer_area_mm2 for sub in subducts)
    limit = fill_limit(outer_count)
    fill = occupied / conduit_area

    min_size = None
    for candidate, candidate_area in conduit.areas_mm2.items():
        if within(occupied / candidate_area, limit):
            min_size = candidate
            break

    compartments = [
        Compartment(
            label=sub.spec.name or f"Subduct {i}",
            lines=list(sub.lines),
            container_area_mm2=sub.spec.area_mm2,
            limit_pct=sub.spec.limit_pct,
            kind=sub.spec.kind,
            inner_mm=sub.spec.inner_mm,
            outer_mm=sub.spec.outer_mm,
        )
        for i, sub in enumerate(subducts, 1)
    ]
    merged, _ = merge_lines([lines, *(c.lines for c in compartments)])
    outer_passes = within(fill, limit)
    pulls = None
    if run is not None:
        bore = math.sqrt(4 * conduit_area / math.pi)
        groups = [("Cables in the conduit", list(lines), bore)] if lines else []
        groups += [(c.label, c.lines, c.inner_mm) for c in compartments if c.lines]
        pulls = pulling.PullSummary(run, [pulling.pull(*group, run) for group in groups])
    return ConduitFillResult(
        conduit_slug=conduit_slug,
        conduit_label=conduit.label,
        reference=conduit.reference,
        size=size,
        conduit_area_mm2=conduit_area,
        lines=list(lines),
        subducts=compartments,
        subduct_specs=[sub.spec for sub in subducts],
        all_lines=merged,
        total_count=sum(line.count for line in merged),
        total_area_mm2=sum(line.area_total_mm2 for line in merged),
        occupied_area_mm2=occupied,
        fill_pct=fill * 100,
        limit_pct=limit * 100,
        outer_passes=outer_passes,
        passes=outer_passes and all(c.passes for c in compartments),
        max_area_mm2=conduit_area * limit,
        remaining_area_mm2=conduit_area * limit - occupied,
        min_size=min_size,
        pull=pulls,
    )
