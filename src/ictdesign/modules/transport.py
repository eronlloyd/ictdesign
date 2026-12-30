"""Transport and rigging: whether a prefab module ships by road and reaches its place.

A prefab module (a power block, a skid, a hall block) is built in a factory and trucked to
site, so its size and weight decide how it ships: within a route's legal envelope, or on an
oversize or overweight permit, or not as one piece at all. ``transport`` lays the module on
each trailer in turn, longer side along the deck, and reports the first that carries it
without a permit, or the one that needs the fewest. ``openings`` and ``pick_kg`` check the
last part of the trip: the doors and corridors it rolls through, and the crane or gantry that
lifts it.

The limits are data (``data/transport.toml``): the US federal envelope first (FHWA: 102 in
wide, 80,000 lb gross; no federal height limit, so the lowest common state limit, 13 ft 6 in),
and typical US trailers. Other countries come as more ``[[route]]`` rows.

>>> from ictdesign.modules import Module, Supply, transport
>>> block = Module("pb-2mw", "2 MW power block", kind="power", size_mm=(2440, 12190),
...                supplies=(Supply("power_kw", 2000, "A"),))
>>> haul = transport(block, height_mm=2900, weight_kg=19000)
>>> haul.trailer.slug, haul.road_height_mm, haul.legal
('step-deck-53', 3916.0, True)

On a flatbed the same block would stand 4,424 mm above the road, over the 4,115 mm limit; the
step deck carries it lower. A taller block needs a permit: the gooseneck's low well is too
short for it, so it goes on the step deck as an oversize load:

>>> tall = transport(block, height_mm=3300, weight_kg=19000)
>>> tall.trailer.slug, tall.permits
('step-deck-53', ('oversize height',))
>>> wide = transport(Module("hb", "Hall block", size_mm=(3660, 12190)), height_mm=2900,
...                  weight_kg=18000)
>>> wide.permits, wide.trailer.slug
(('oversize width',), 'step-deck-53')
>>> print(wide.problems[0].message)
3,660 mm wide over the 2,591 mm allowed on US National Network (federal limits): \
an oversize permit from each state on the route.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cache

from .. import data
from .._frozen import read_only
from ..units import ft_to_m, in_to_mm, lb_to_kg
from .checks import Problem
from .rollup import rollup
from .stamps import Module, ModuleError

__all__ = ["Route", "Trailer", "Opening", "Haul", "routes", "trailers", "transport"]

_LENGTH = {"mm": 1.0, "in": in_to_mm(1), "ft": ft_to_m(1) * 1000}
_MASS = {"kg": 1.0, "lb": lb_to_kg(1)}
_PERMITS = {"width": "oversize width", "height": "oversize height", "weight": "overweight"}


@dataclass(frozen=True, slots=True)
class Route:
    """A road network's legal envelope for a load on its trailer: overall width and height
    above the road, and gross vehicle weight."""

    slug: str
    name: str
    width_mm: float
    height_mm: float
    gross_kg: float
    source: str = ""


@dataclass(frozen=True, slots=True)
class Trailer:
    """A trailer type: the deck length a load sits on, the deck height above the road and the
    payload it carries within the route's gross weight."""

    slug: str
    name: str
    deck_length_mm: float
    deck_height_mm: float
    payload_kg: float
    source: str = ""


@dataclass(frozen=True, slots=True)
class Opening:
    """A door, corridor or shaft on the way in, by its clear width and height."""

    name: str
    width_mm: float
    height_mm: float


@dataclass(frozen=True, slots=True)
class Haul:
    """How a module ships: its size and weight, the ``trailer`` chosen, its height above the
    road on that trailer, the permits it needs and every problem found. ``legal`` is True
    when it ships without a permit and reaches its place."""

    module: str
    width_mm: float
    length_mm: float
    height_mm: float
    weight_kg: float
    route: Route
    trailer: Trailer
    road_height_mm: float
    problems: tuple[Problem, ...] = field(default=())

    @property
    def permits(self) -> tuple[str, ...]:
        """The permits the haul needs: ``oversize width``, ``oversize height``,
        ``overweight``."""
        return tuple(_PERMITS[p.kind] for p in self.problems if p.kind in _PERMITS)

    @property
    def legal(self) -> bool:
        """True when there is no problem at all."""
        return not self.problems


def _mm(row: dict, quantity: str) -> float:
    return round(data.required(row, quantity, _LENGTH), 1)


def _kg(row: dict, quantity: str) -> float:
    return round(data.required(row, quantity, _MASS), 1)


@cache
@read_only
def routes() -> dict[str, Route]:
    """The routes in ``data/transport.toml``, by slug."""
    return {r["slug"]: Route(r["slug"], r["name"], _mm(r, "width"), _mm(r, "height"),
                             _kg(r, "gross"), r["source"])
            for r in data.rows("transport", "route")}  # fmt: skip


@cache
@read_only
def trailers() -> dict[str, Trailer]:
    """The trailers in ``data/transport.toml``, by slug, lightest-duty first."""
    return {r["slug"]: Trailer(r["slug"], r["name"], _mm(r, "deck_length"),
                               _mm(r, "deck_height"), _kg(r, "payload"), r["source"])
            for r in data.rows("transport", "trailer")}  # fmt: skip


def _on(trailer: Trailer, route: Route, name: str, width: float, length: float,
        height: float, weight: float) -> list[Problem]:  # fmt: skip
    found = []
    if width > route.width_mm:
        found.append(Problem("width", f"{width:,.0f} mm wide over the {route.width_mm:,.0f} mm "
                             f"allowed on {route.name}: an oversize permit from each state on "
                             "the route.", (name,), "warning", route.source))  # fmt: skip
    if length > trailer.deck_length_mm:
        found.append(Problem("length", f"{length:,.0f} mm long over the {trailer.name}'s "
                             f"{trailer.deck_length_mm:,.0f} mm deck: ship it in sections or "
                             "on a longer trailer.", (name, trailer.slug),
                             source=trailer.source))  # fmt: skip
    road = height + trailer.deck_height_mm
    if road > route.height_mm:
        found.append(Problem("height", f"{road:,.0f} mm above the road on a {trailer.name}, over "
                             f"the {route.height_mm:,.0f} mm allowed on {route.name}: a lower "
                             "deck, or an oversize permit and a surveyed route.",
                             (name, trailer.slug), "warning", route.source))  # fmt: skip
    if weight > trailer.payload_kg:
        found.append(Problem("weight", f"{weight:,.0f} kg over the {trailer.name}'s "
                             f"{trailer.payload_kg:,.0f} kg legal payload: an overweight "
                             "permit, more axles, or a lighter shipping split.",
                             (name, trailer.slug), "warning", trailer.source))  # fmt: skip
    return found


def transport(module: Module, *, height_mm: float, weight_kg: float | None = None,
              tare_kg: float = 0.0, route: str = "us-national-network",
              trailer_slugs: Sequence[str] | None = None, openings: Sequence[Opening] = (),
              skate_mm: float = 0.0, pick_kg: float | None = None) -> Haul:  # fmt: skip
    """Check that a module ships by road as one piece and reaches its place.

    Parameters
    ----------
    module
        The module, with its ``size_mm`` (the outline it ships in).
    height_mm
        Its shipping height, from the bottom of its skid to its highest point.
    weight_kg
        Its shipping weight; by default its racks' weight from the roll-up (``RackProfile``
        ``weight_kg``) plus ``tare_kg``.
    tare_kg
        The skid, enclosure and plant that the racks' weight leaves out; added only when
        ``weight_kg`` is not given.
    route
        The route's slug in ``data/transport.toml``.
    trailer_slugs
        The trailers to try, in order of preference; by default every trailer in the data.
    openings
        Doors, corridors and shafts on the way in: the module rolls through on its narrow side,
        ``skate_mm`` above the floor.
    skate_mm
        The height of the skates or dollies it rolls on.
    pick_kg
        The rated capacity of the crane or gantry that lifts it, with its rigging, if any.

    Returns
    -------
    Haul
        The first trailer, in the order tried, that carries it without a problem; else the
        one with the fewest problems (an error, a load that does not fit the deck, counting
        before a permit), the lowest deck on a tie; and the problems.

    Raises
    ------
    ModuleError
        The module has no ``size_mm``, or the route or a trailer is unknown.
    """
    if module.size_mm is None:
        raise ModuleError(f"{module.slug}: give size_mm, the outline it ships in.")
    if route not in routes():
        raise ModuleError(f"Unknown route {route!r}; known: {', '.join(routes())}.")
    road = routes()[route]
    slugs = list(trailers()) if trailer_slugs is None else list(trailer_slugs)
    unknown = [s for s in slugs if s not in trailers()]
    if unknown or not slugs:
        raise ModuleError(f"Unknown trailer {unknown}; known: {', '.join(trailers())}.")
    width, length = sorted(float(v) for v in module.size_mm)
    weight = weight_kg if weight_kg is not None else rollup(module).weight_kg + tare_kg
    name = module.slug
    tried = [(t, _on(t, road, name, width, length, height_mm, weight))
             for t in (trailers()[s] for s in slugs)]  # fmt: skip
    best, problems = next(((t, p) for t, p in tried if not p), None) or min(
        tried, key=lambda tp: (sum(p.is_error for p in tp[1]), len(tp[1]),
                               tp[0].deck_height_mm))  # fmt: skip
    problems = list(problems)
    if weight_kg is None and weight <= 0:
        problems.append(
            Problem(
                "weight",
                "No shipping weight: give weight_kg, or weight_kg "
                "on the racks' profiles and tare_kg.",
                (name,),
                "warning",
            )
        )
    for o in openings:
        if width > o.width_mm or height_mm + skate_mm > o.height_mm:
            problems.append(
                Problem(
                    "opening",
                    f"{width:,.0f} × {height_mm + skate_mm:,.0f} mm "
                    f"on its skates does not pass {o.name} ({o.width_mm:,.0f} "
                    f"× {o.height_mm:,.0f} mm clear).",
                    (name, o.name),
                )
            )
    if pick_kg is not None and weight > pick_kg:
        problems.append(Problem("pick", f"{weight:,.0f} kg over the {pick_kg:,.0f} kg the lift "
                                "is rated for.", (name,)))  # fmt: skip
    return Haul(name, width, length, float(height_mm), round(weight, 3), road, best,
                round(height_mm + best.deck_height_mm, 1), tuple(problems))  # fmt: skip
