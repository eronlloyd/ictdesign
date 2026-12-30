"""How many cords a cable manager holds, and how big a manager a cabinet needs.

The vertical managers beside a cabinet are the last pathway a cord takes to its port, and in a
dense network rack they fill before the tray does: a leaf rack of 1,152 cords of 3.0 mm puts
576 down each side. A tray's fill is set by standards; a manager's is not. Makers publish
their own, borrowed from tray practice (``data/manager_fill.toml``): Leviton suggests 25 %
when installed, at most 30 % for patch cords in front and 35 % for cable at the rear, and 50 %
as an absolute limit that is impractical to work in; Chatsworth Products gives 25 % and 50 %.

Fill
    A manager's fill is its cords' area, each the circle of its outside diameter, over its
    inside width times depth: ``fill = n x pi/4 x OD^2 / (width x depth)``, as the makers
    count it.

Basis
    Each function takes the fill to plan to as ``basis``, a row's slug, or ``fill_fraction``
    to give one directly. The default, ``leviton-front-practical`` (30 %), is the patch-cord
    figure, since a manager's cords are mostly patch cords.

Cabinet
    The space a cabinet leaves beside its 19 in rails is its width less the 482.6 mm panel
    (EIA/ECA-310), split between the two sides: ``side_width_mm``. A manager that holds more
    in that width must be deeper: ``depth_needed_mm``.

>>> side = side_width_mm(600)
>>> round(side, 1), round(depth_needed_mm(576, 3.0, side))
(58.7, 231)
"""

import math
from dataclasses import dataclass

from .. import data
from .._compat import renamed_function
from ..cabling.cables import FillError
from ..precision import EPS

DEFAULT_BASIS = "leviton-front-practical"
FACES = ("front", "rear", "any")
STAGES = ("initial", "practical", "absolute")
PANEL_WIDTH_MM = data.by_slug("rack_rails", "dimension")["panel-width"]["mm"]


@dataclass(frozen=True, slots=True)
class FillBasis:
    """A maker's published fill for cable managers: the ``face`` of the cabinet it is for
    (``front``, ``rear`` or ``any``), its ``stage`` (``initial``, ``practical`` or
    ``absolute``) and the fill, as a fraction."""

    slug: str
    maker: str
    face: str
    stage: str
    fill_fraction: float
    source: str


def fill_bases(face: str | None = None) -> tuple[FillBasis, ...]:
    """The manager fills of ``data/manager_fill.toml``, lowest first; those for ``face`` (or
    for any face) when it is given.

    >>> [b.fill_fraction for b in fill_bases("rear")]
    [0.25, 0.25, 0.35, 0.5]
    """
    if face is not None and face not in FACES:
        raise FillError(f"face is one of {', '.join(FACES)}, not {face!r}.")
    out = [FillBasis(r["slug"], r["maker"], r["face"], r["stage"], r["fill_fraction"],
                     r["source"])
           for r in data.rows("manager_fill", "fill")]  # fmt: skip
    if face is not None:
        out = [b for b in out if b.face in (face, "any")]
    return tuple(sorted(out, key=lambda b: (b.fill_fraction, b.slug)))


def fill_fraction(basis: str = DEFAULT_BASIS) -> float:
    """The fill of the basis named ``basis``, as a fraction.

    >>> fill_fraction(), fill_fraction("leviton-rear-practical")
    (0.3, 0.35)

    Raises
    ------
    FillError
        No basis has that slug.
    """
    for b in fill_bases():
        if b.slug == basis:
            return b.fill_fraction
    raise FillError(f"No manager fill basis {basis!r}: one of "
                    f"{', '.join(b.slug for b in fill_bases())}.")  # fmt: skip


def _limit(basis: str, fraction: float | None) -> float:
    limit = fill_fraction(basis) if fraction is None else fraction
    if not 0 < limit <= 1:
        raise FillError("fill_fraction must be above 0 and at most 1.")
    return limit


def _cords_mm2(cords: int, od_mm: float) -> float:
    if cords < 0 or od_mm <= 0:
        raise FillError("cords must be 0 or more and od_mm above 0.")
    return cords * math.pi / 4 * od_mm**2


def _channel(width_mm: float, depth_mm: float) -> float:
    if width_mm <= 0 or depth_mm <= 0:
        raise FillError("width_mm and depth_mm must be above 0.")
    return width_mm * depth_mm


def manager_fill(cords: int, od_mm: float, width_mm: float, depth_mm: float) -> float:
    """The fill of a manager ``width_mm`` by ``depth_mm`` inside that holds ``cords`` cords of
    ``od_mm``, as a fraction.

    >>> round(manager_fill(144, 5.84, 120.6, 99.1), 3)  # Leviton's 144 cables in a 5 in manager
    0.323

    Raises
    ------
    FillError
        A count or size out of range.
    """
    return _cords_mm2(cords, od_mm) / _channel(width_mm, depth_mm)


def manager_capacity(
    od_mm: float,
    width_mm: float,
    depth_mm: float,
    *,
    basis: str = DEFAULT_BASIS,
    fill_fraction: float | None = None,
) -> int:
    """The most cords of ``od_mm`` a manager ``width_mm`` by ``depth_mm`` inside holds at the
    fill of ``basis`` (or ``fill_fraction``).

    >>> manager_capacity(5.84, 120.6, 99.1, basis="leviton-rear-practical")
    156

    Raises
    ------
    FillError
        A size or fill out of range, or an unknown basis.
    """
    limit = _limit(basis, fill_fraction)
    return math.floor(_channel(width_mm, depth_mm) * limit / _cords_mm2(1, od_mm) + EPS)


def area_needed_mm2(cords: int, od_mm: float, *, basis: str = DEFAULT_BASIS,
                    fill_fraction: float | None = None) -> float:  # fmt: skip
    """The inside area (width times depth) a manager needs to hold ``cords`` cords of ``od_mm``
    at the fill of ``basis`` (or ``fill_fraction``).

    >>> round(area_needed_mm2(576, 3.0))
    13572

    Raises
    ------
    FillError
        A count, size or fill out of range, or an unknown basis.
    """
    return _cords_mm2(cords, od_mm) / _limit(basis, fill_fraction)


def depth_needed_mm(cords: int, od_mm: float, width_mm: float, *, basis: str = DEFAULT_BASIS,
                    fill_fraction: float | None = None) -> float:  # fmt: skip
    """The inside depth a manager ``width_mm`` wide needs to hold ``cords`` cords of ``od_mm``
    at the fill of ``basis`` (or ``fill_fraction``).

    >>> round(depth_needed_mm(576, 3.0, side_width_mm(800)))
    86

    Raises
    ------
    FillError
        A count, size or fill out of range, or an unknown basis.
    """
    if width_mm <= 0:
        raise FillError("width_mm must be above 0.")
    return area_needed_mm2(cords, od_mm, basis=basis, fill_fraction=fill_fraction) / width_mm


def side_width_mm(cabinet_width_mm: float, panel_width_mm: float = PANEL_WIDTH_MM) -> float:
    """The width a cabinet ``cabinet_width_mm`` wide leaves for a manager on each side of its
    19 in panels (``panel_width_mm``), before the cabinet's own frame and doors take any.

    >>> round(side_width_mm(600), 1), round(side_width_mm(800), 1)
    (58.7, 158.7)

    Raises
    ------
    FillError
        The cabinet is not wider than the panel.
    """
    if cabinet_width_mm <= panel_width_mm:
        raise FillError(f"A {cabinet_width_mm:g} mm cabinet leaves no room beside a "
                        f"{panel_width_mm:g} mm panel.")  # fmt: skip
    return (cabinet_width_mm - panel_width_mm) / 2


@dataclass(frozen=True, slots=True)
class ManagerCheck:
    """A manager checked against a fill: the cords it holds, its fill and the limit, the most
    it holds at that limit, and whether it is within it."""

    cords: int
    od_mm: float
    width_mm: float
    depth_mm: float
    basis: str
    fill_fraction: float
    limit_fraction: float
    capacity: int

    @property
    def ok(self) -> bool:
        """Whether the cords are within the limit."""
        return self.cords <= self.capacity


def calculate(
    cords: int,
    od_mm: float,
    width_mm: float,
    depth_mm: float,
    *,
    basis: str = DEFAULT_BASIS,
    fill_fraction: float | None = None,
) -> ManagerCheck:
    """Check a manager ``width_mm`` by ``depth_mm`` inside, holding ``cords`` cords of
    ``od_mm``, against the fill of ``basis`` (or ``fill_fraction``).

    >>> c = calculate(576, 3.0, side_width_mm(600), 150)
    >>> c.ok, round(c.fill_fraction, 2), c.capacity
    (False, 0.46, 373)

    Raises
    ------
    FillError
        A count, size or fill out of range, or an unknown basis.
    """
    limit = _limit(basis, fill_fraction)
    return ManagerCheck(
        cords, od_mm, width_mm, depth_mm, basis if fill_fraction is None else "given",
        manager_fill(cords, od_mm, width_mm, depth_mm), limit,
        manager_capacity(od_mm, width_mm, depth_mm, fill_fraction=limit),
    )  # fmt: skip


check = renamed_function("check", calculate)  # the old name, until 0.8


__all__ = [
    "DEFAULT_BASIS",
    "FACES",
    "PANEL_WIDTH_MM",
    "STAGES",
    "FillBasis",
    "ManagerCheck",
    "area_needed_mm2",
    "calculate",
    "check",
    "depth_needed_mm",
    "fill_bases",
    "fill_fraction",
    "manager_capacity",
    "manager_fill",
    "side_width_mm",
]
