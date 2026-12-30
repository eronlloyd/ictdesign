"""Pulling grips on pre-terminated fiber trunks, and the fill they leave room for.

A cable that is *placed* in an open tray is laid in from above, and the tray can be filled to
its design fill. A pre-terminated trunk that must be *pulled* through a tray (past hangers,
over a tray below, through a covered run, a fitting or a sleeve) drags its connectors inside a
pulling grip, which is several times the cable's diameter: a 144-fiber MPO trunk of 10.7 mm
pulls a grip of about 51 mm. The last trunk pulled has to pass over every cable already in the
tray, so a pulled tray is sized for the grip's clearance, not only for the cables' area. Fill
tables leave this out, as they leave out abandoned cable and slack coils.

Grip size
    A maker's published grip (``data/pulling_grips.toml``, ``published_grips``) wins. Where
    there is none, ``grip_od_mm`` estimates one from the connectors the grip holds:

    ``area = cable area + (connectors / stations) x connector area / packing``

    ``OD = max(sqrt(4 area / pi) + 2 x wall, floor)``

    with an MPO body's 13 x 8 mm envelope (104 mm²), packing 0.75, a 2 mm grip wall and a
    41 mm floor (the smallest grip a maker publishes on a 12-fiber MTP trunk). ``stations`` is
    the number of steps the legs are staggered in; the estimate takes no credit for stagger
    unless it is given, so it is at or above every published grip. It matches Leviton's
    unstaggered 144-fiber trunk (51.3 mm against 50.8 mm published).

Clearance
    Makers publish the smallest duct a grip is pulled through: 1.32 to 1.56 times the grip's
    outside diameter (Corning). ``CLEARANCE_RATIO`` takes 4/3, near the least of those, as the clear
    height (or diameter) a grip needs.

Tray
    A tray at 50 % fill is taken as full to its usable depth, the voids between round cables
    taking the rest, so the pile rises in proportion to the fill. The grip must pass between
    the top of the pile and the rail (plus any ``headroom_mm`` above the rail, under the tray
    or structure over it): ``pulled_fill`` is the most fill that leaves it room.

Sleeve
    In a sleeve or conduit the grip needs a clear circle of the clearance times its diameter:
    ``sleeve_fill`` is the most fill that leaves one.
"""

import math
from dataclasses import dataclass

from .. import data
from ..cabling.cables import FillError

CONNECTOR_MM2 = 104.0  # an MPO body's 13 x 8 mm envelope
_PACKING_FRACTION = 0.75  # how closely connectors pack inside a grip
WALL_MM = 2.0  # the grip's mesh or shell
FLOOR_MM = 41.0  # the smallest grip a maker publishes on an MTP trunk (Corning EDGE 12F)
_CONNECTOR_FIBERS = 12  # MPO-12
CLEARANCE_RATIO = 4 / 3  # near the least ratio of minimum duct to grip OD makers publish (1.32)
FULL_FILL_FRACTION = 0.5  # the fill at which a tray is taken as full to its usable depth
_MAX_FIBERS = 6912


@dataclass(frozen=True, slots=True)
class Grip:
    """A pulling grip a maker publishes for a band of trunk fiber counts (``fibers_min`` to
    ``fibers_max``): its outside diameter, whether its legs are staggered, and where given
    the trunk cable's outside diameter and the smallest duct it is pulled through."""

    slug: str
    maker: str
    family: str
    fibers_min: int
    fibers_max: int
    grip_od_mm: float
    staggered: bool
    cable_od_mm: float | None
    min_duct_mm: float | None
    source: str

    @property
    def clearance_ratio(self) -> float | None:
        """The maker's minimum duct over the grip's outside diameter, where given."""
        return self.min_duct_mm / self.grip_od_mm if self.min_duct_mm else None


def published_grips(fibers: int | None = None) -> tuple[Grip, ...]:
    """The pulling grips of ``data/pulling_grips.toml``, smallest first; those whose band
    covers ``fibers`` when it is given.

    >>> [g.grip_od_mm for g in published_grips(144)]
    [50.8, 63.5]
    """
    out = [Grip(r["slug"], r["maker"], r["family"], r["fibers_min"], r["fibers_max"],
                r["grip_od_mm"], r["staggered"], r.get("cable_od_mm"), r.get("min_duct_mm"),
                r["source"])
           for r in data.rows("pulling_grips", "grip")]  # fmt: skip
    if fibers is not None:
        out = [g for g in out if g.fibers_min <= fibers <= g.fibers_max]
    return tuple(sorted(out, key=lambda g: (g.grip_od_mm, g.slug)))


def grip_od_mm(fibers: int, cable_od_mm: float, *, connector_fibers: int = _CONNECTOR_FIBERS,
               stations: int = 1, connector_mm2: float = CONNECTOR_MM2,
               packing_fraction: float = _PACKING_FRACTION, wall_mm: float = WALL_MM,
               floor_mm: float = FLOOR_MM) -> float:  # fmt: skip
    """An estimate of the pulling grip's outside diameter on a pre-terminated trunk of
    ``fibers`` fibers and ``cable_od_mm``, from the connectors inside it. Conservative: at or
    above every grip makers publish unless ``stations`` credits a stagger.

    >>> round(grip_od_mm(144, 10.7), 1), grip_od_mm(12, 4.5)
    (51.3, 41.0)

    Parameters
    ----------
    fibers
        The trunk's fibers.
    cable_od_mm
        The trunk cable's outside diameter.
    connector_fibers
        The fibers on each connector (12 for MPO-12, 8 for an 8-fiber MPO).
    stations
        The steps the legs are staggered in (1: no stagger, every connector side by side).
    connector_mm2
        One connector's cross-section.
    packing_fraction
        How closely the connectors pack, 0 to 1.
    wall_mm
        The grip's wall.
    floor_mm
        The smallest grip counted.

    Returns
    -------
    float
        The grip's outside diameter, in mm.

    Raises
    ------
    FillError
        A count, size or packing out of range.
    """
    if not 1 <= fibers <= _MAX_FIBERS or connector_fibers < 1 or stations < 1:
        raise FillError(f"fibers must be 1 to {_MAX_FIBERS}, connector_fibers and stations 1 or "
                        "more.")  # fmt: skip
    if cable_od_mm <= 0 or connector_mm2 <= 0 or wall_mm < 0 or floor_mm < 0:
        raise FillError("cable_od_mm and connector_mm2 must be above 0, wall_mm and floor_mm "
                        "0 or more.")  # fmt: skip
    if not 0 < packing_fraction <= 1:
        raise FillError("packing_fraction must be above 0 and at most 1.")
    connectors = math.ceil(fibers / connector_fibers)
    area = math.pi / 4 * cable_od_mm**2 + connectors / stations * connector_mm2 / packing_fraction
    return round(max(math.sqrt(4 * area / math.pi) + 2 * wall_mm, floor_mm), 2)


def pulled_fill(depth_mm: float, grip_mm: float, *, headroom_mm: float = 0.0,
                clearance_ratio: float = CLEARANCE_RATIO) -> float:  # fmt: skip
    """The most fill a tray of usable ``depth_mm`` can take and still let a ``grip_mm`` grip be
    pulled over its cables, with ``headroom_mm`` clear above the rail: 0 when it can't pass
    an empty tray, at most ``FULL_FILL_FRACTION``.

    >>> round(pulled_fill(101.6, 51.3), 3), round(pulled_fill(152.4, 51.3), 3)
    (0.163, 0.276)

    Parameters
    ----------
    depth_mm
        The tray's usable depth.
    grip_mm
        The grip's outside diameter.
    headroom_mm
        Clear height above the rail the grip may ride in.
    clearance_ratio
        The clear height a grip needs, over its outside diameter.

    Returns
    -------
    float
        The fill, 0 to 0.5.

    Raises
    ------
    FillError
        A size out of range.
    """
    if depth_mm <= 0 or grip_mm <= 0 or headroom_mm < 0 or clearance_ratio < 1:
        raise FillError("depth_mm and grip_mm must be above 0, headroom_mm 0 or more and "
                        "clearance 1 or more.")  # fmt: skip
    room = depth_mm + headroom_mm - clearance_ratio * grip_mm
    return max(0.0, min(FULL_FILL_FRACTION, FULL_FILL_FRACTION * room / depth_mm))


def sleeve_fill(
    inner_mm: float, grip_mm: float, *, clearance_ratio: float = CLEARANCE_RATIO
) -> float:
    """The most fill a sleeve or conduit of ``inner_mm`` can take and still leave a clear
    circle for a ``grip_mm`` grip: 0 when the grip can't pass an empty one.

    >>> round(sleeve_fill(101.6, 51.3), 3)
    0.547

    Parameters
    ----------
    inner_mm
        The sleeve's inside diameter.
    grip_mm
        The grip's outside diameter.
    clearance_ratio
        The clear diameter a grip needs, over its outside diameter.

    Returns
    -------
    float
        The fill, 0 to 1.

    Raises
    ------
    FillError
        A size out of range.
    """
    if inner_mm <= 0 or grip_mm <= 0 or clearance_ratio < 1:
        raise FillError("inner_mm and grip_mm must be above 0 and clearance_ratio 1 or more.")
    return max(0.0, 1 - (clearance_ratio * grip_mm / inner_mm) ** 2)
