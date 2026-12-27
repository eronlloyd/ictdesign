"""The bends along a route as vertices: where each one is, how far it turns, the radius it
bends round, the margin it leaves the cable, the damage risk that margin gives, and for fiber
the most loss its macrobending can add.

``bends(route)`` lists them in order from the route's start. Each ``BendPoint`` sits at the
middle of its curve, on the cable, at ``distance_mm`` along the route, numbered ``B1``,
``B2``, … so a drawing, a schedule and a report can all name the same bend.

**Risk.** A bend's margin is its inside radius less the cable's least bend radius (the one
the route was found for, or the ``cable`` or ``bend_radius_mm`` given here):

* ``square``: a square turn (radius 0), over a tray's side or through a square junction;
* ``tight``: tighter than the cable allows;
* ``near``: within ``NEAR_FRACTION`` of the cable's radius, worth a look on site;
* ``ok``: comfortably round;
* ``free``: a bend in free air whose radius the layout does not set (up from under a raised
  floor), left to the installer.

**Loss.** For a fiber category (``optical.media.fiber``), a bend's loss is bounded by the
category's macrobending limit (``data/fibers.toml``, from ITU-T G.652 and G.657) at the
tightest specified radius that is not looser than the bend: the limit's loss per turn, times
the part of a turn the bend makes (a quarter for 90 degrees). A real bend at a larger radius
loses less, so the figure is an upper bound for a link budget. A bend tighter than every
radius the category specifies has no bound (None) and is ``tight`` for the fiber whatever
the cable's radius.

>>> from ictdesign.routing import build, shortest
>>> from ictdesign.routing.catalog import fixture
>>> f = fixture("G4")
>>> r = shortest(build(f.layout), f.a, f.b, bend_radius_mm=30)
>>> [(b.name, b.key, b.turn_deg, b.radius_mm, b.risk) for b in bends(r)]
[('B1', 'rack:A01', 90, 101, 'ok'), ('B2', 'rack:A01', 90, 152, 'ok'), \
('B3', 'fitting:Tray:v1', 90, 304, 'ok'), ('B4', 'rack:B01', 90, 152, 'ok'), \
('B5', 'rack:B01', 90, 101, 'ok')]
>>> [b.loss_db for b in bends(r, fiber="G.657.A1", nm=1550)]
[0.00625, 0.00625, 0.00625, 0.00625, 0.00625]
>>> round(loss_db(bends(r, fiber="G.657.A1", nm=1550)), 4)
0.0312

At each rack the cable sweeps off the run across the tray (B2, B4) and bends over the
waterfall (B1, B5); the sweep round the bend in the tray is B3.
"""

from dataclasses import dataclass
from typing import TYPE_CHECKING

from .graph import Point3i
from .search import Route

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..cabling.cables import CableLine


NEAR_FRACTION = 0.25  # a margin under a quarter of the cable's radius is near; a default, pending


@dataclass(frozen=True, slots=True)
class BendPoint:
    """One bend along a route: its ``name`` (``B1`` from the start), the ``key`` of what it
    bends in (a fitting, or the rack a drop serves), ``kind`` (``fitting`` or ``drop``), the
    vertex ``at`` the middle of its curve, how far it turns in which ``plane``, its inside
    ``radius_mm`` (None in free air), how far along the route it is, the cable's least radius
    ``need_mm``, the ``margin_mm`` left, the ``risk`` and, for fiber, the most ``loss_db`` it
    can add."""

    name: str
    key: str
    kind: str
    at: Point3i
    turn_deg: int
    plane: str
    radius_mm: int | None
    distance_mm: int
    need_mm: float
    margin_mm: float | None
    risk: str
    loss_db: float | None = None


def _risk(radius: int | None, need: float) -> tuple[float | None, str]:
    if radius is None:
        return None, "free"
    if radius == 0:
        return -need, "square"
    margin = radius - need
    if margin < 0:
        return margin, "tight"
    return margin, "near" if margin < NEAR_FRACTION * need else "ok"


def _loss(fib, radius: int | None, turn_deg: int, nm: float) -> tuple[float | None, bool]:
    """The most loss a bend can add, and whether it is tighter than the category allows."""
    if radius is None:
        return None, False
    limits = fib.bend_limits(radius)
    if not limits:
        return None, True
    at = [b for b in limits if b.nm >= nm] or list(limits)
    lim = min(at, key=lambda b: (b.nm, b.max_db / b.turns))
    return turn_deg / 360 * lim.max_db / lim.turns, False


def bends(
    route: Route,
    *,
    cable: "CableLine | None" = None,
    bend_radius_mm: float | None = None,
    fiber: str | None = None,
    nm: float = 1550.0,
) -> tuple[BendPoint, ...]:
    """The bends along ``route``, in order from its start.

    Parameters
    ----------
    route
        The route (``routing.shortest``).
    cable
        A cable (``cabling.cables.CableLine``) to judge the bends for, in place of the one the
        route was found for.
    bend_radius_mm
        The least radius to judge the bends against, in place of the cable's.
    fiber
        A fiber category (an ``optical.media.Fiber`` or its name) to bound each bend's loss.
    nm
        The wavelength the loss is bounded at.

    Returns
    -------
    tuple[BendPoint, ...]
        The bends.
    """
    need = bend_radius_mm
    if need is None and cable is not None:
        from ..pathways.routing import bend_radius

        need = bend_radius(cable)[0]
    need = route.bend_radius_mm if need is None else need
    fib = None
    if fiber is not None:
        from ..optical.media import fiber as by_name

        fib = by_name(fiber) if isinstance(fiber, str) else fiber
    out: list[BendPoint] = []
    walked = 0
    for here, e in zip(route.nodes, route.edges, strict=False):
        if e.turn_deg:
            pts = e.points if e.a == here else e.points[::-1]
            margin, risk = _risk(e.radius_mm, need)
            loss = None
            if fib is not None:
                loss, too_tight = _loss(fib, e.radius_mm, e.turn_deg, nm)
                if too_tight and risk in ("ok", "near"):
                    risk = "tight"
            out.append(BendPoint(f"B{len(out) + 1}", e.key, "drop" if e.kind == "drop"
                                 else "fitting", pts[len(pts) // 2], e.turn_deg, e.plane,
                                 e.radius_mm, walked + e.length_mm // 2, need, margin, risk,
                                 loss))  # fmt: skip
        walked += e.length_mm
    return tuple(out)


def loss_db(found: tuple[BendPoint, ...]) -> float:
    """The most loss the bends can add in all, from their bounds; a bend with no bound adds
    nothing here, so check for ``tight`` bends first."""
    return sum(b.loss_db or 0.0 for b in found)


__all__ = ["NEAR_FRACTION", "BendPoint", "bends", "loss_db"]
