"""Blown fiber paths: microducts joined end to end, the cables blown through them and the spares.

A path starts at a distribution point, runs through one microduct of a tube cable, passes a coupler
into the next, and ends at a cabinet or an outlet. The fiber is one piece from end to end, with no
splice where the tubes meet. A network is its tube cables, the couplers between them and the cables
blown in:

>>> from ictdesign.pathways.microducts import Product
>>> trunk = Tube("T1", Product.make("fp", 7, microduct="8.5-6", jacket="riser"), "MDA", "TR-1", 60)
>>> drop = Tube("T2", Product.make("md", microduct="8.5-6", jacket="riser"), "TR-1", "A01", 25)
>>> net = Network((trunk, drop), (Join("TR-1", ("T1", 1), ("T2", 1)),),
...               (Blown("F-01", 3.9, "MDA", "A01", ("T1", 1), fibers=24),))
>>> found = path(net, ("T1", 1))
>>> found.places, found.length_m
(('MDA', 'TR-1', 'A01'), 85.0)
>>> check(net)
[]

The other six tubes of the trunk are its growth:

>>> len(spares(net))
6

``Tube.along`` measures a tube cable along a route the routing engine found for it, and
``Product.line`` counts it against a tray, a conduit or a raceway. The checks are the size of each
cable in its tube, the distance blown, tubes that don't meet, the bend of each tube cable, its
jacket against the space it runs in, and the gas block where a path comes in from outdoors. Places
are names: the module knows nothing of what is between them. It doesn't model the blowing itself, so
turns are counted and not judged.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS, fmt
from ..problems import Problem
from .microducts import (
    BLOWING_SOURCE,
    JETTING_SOURCE,
    KINDS,
    MAX_BLOWN_M,
    MICRODUCTS,
    Product,
    check_jetting,
)

if TYPE_CHECKING:
    from ..routing.search import Route

__all__ = ["BlownFiberError", "Stop", "Tube", "Join", "Blown", "Network", "Path", "path", "paths",
           "spares", "check", "schedule", "SCHEDULE_HEADER", "bom"]  # fmt: skip

_JACKET_WORDS = {"hdpe": "HDPE", "lszh": "low-smoke"}  # the others go by their slug

Way = tuple[str, int]  # a tube cable's name and one of its microducts, 1 for the first


class BlownFiberError(ICTDesignError, ValueError):
    """A network that can't be read: a name used twice, or a microduct that isn't there."""


@cache
def _spaces() -> dict[str, dict[str, Any]]:
    return {r["slug"]: r for r in data.rows("microducts", "space")}


@cache
def _parts() -> dict[str, dict[str, Any]]:
    return {r["slug"]: r for r in data.rows("microducts", "part")}


@dataclass(frozen=True, slots=True)
class Stop:
    """A place a tube cable passes on its way, where its jacket is opened and some of its
    microducts may leave it: how far it is from the tube cable's start, and its turns so far."""

    place: str
    at_m: float
    turns_deg: float = 0.0


@dataclass(frozen=True, slots=True)
class Tube:
    """A tube cable, or a microduct by itself, from place ``a`` to place ``b``: its ``product``,
    its length, how far it turns in all and round what least radius, and the ``space`` it runs in
    (``outdoor``, ``general``, ``riser`` or ``plenum``). ``stops`` are the places between, in
    order, where it is opened. A microduct joined at one is cut there and leaves; the others go by
    whole."""

    name: str
    product: Product
    a: str
    b: str
    length_m: float
    space: str = "general"
    turns_deg: float = 0.0
    tightest_mm: float | None = None  # the least inside radius it turns round; None when unknown
    stops: tuple[Stop, ...] = ()

    def __post_init__(self) -> None:
        if self.length_m <= 0:
            raise BlownFiberError(f"{self.name}: give a length over 0 m.")
        if self.space not in _spaces():
            raise BlownFiberError(f"{self.name}: use a space of {', '.join(_spaces())}.")
        if self.a == self.b:
            raise BlownFiberError(f"{self.name} has to run between two places.")
        if self.product.count != 1:
            raise BlownFiberError(f"{self.name}: name each of the {self.product.count} by itself.")
        at = [0.0, *(s.at_m for s in self.stops), self.length_m]
        if any(b - a < EPS for a, b in pairwise(at)):
            raise BlownFiberError(f"{self.name}: give its stops in order, each between its ends.")
        if len({self.a, self.b, *(s.place for s in self.stops)}) < len(at):
            raise BlownFiberError(f"{self.name} passes each place once.")

    @classmethod
    def along(cls, name: str, product: Product, route: Route, *, a: str = "", b: str = "",
              space: str = "general") -> Tube:  # fmt: skip
        """A tube cable laid along a route the routing engine found (``routing.assign``), with its
        length, its turns and its tightest bend.

        Parameters
        ----------
        name
            The tube cable's name.
        product
            What it is.
        route
            The route.
        a, b
            The places at its ends; the route's own by default.
        space
            The space it runs in.

        Returns
        -------
        Tube
            The tube cable.
        """
        return cls(name, product, a or route.a.removeprefix("rack:"),
                   b or route.b.removeprefix("rack:"), route.length_mm / 1000, space,
                   float(sum(abs(deg) for _, deg, _ in route.turns)),
                   route.tightest_mm)  # fmt: skip

    @property
    def places(self) -> tuple[str, ...]:
        """The places it reaches, in order."""
        return self.a, *(s.place for s in self.stops), self.b

    @property
    def ways(self) -> range:
        """Its microducts' numbers, from 1."""
        return range(1, self.product.microducts + 1)


@dataclass(frozen=True, slots=True)
class Join:
    """Two microducts joined at a place, each by its tube cable's name and its number. ``part`` is
    a slug of ``data/microducts.toml``: a ``coupler``, or a ``gas-block``."""

    place: str
    a: Way
    b: Way
    part: str = "coupler"


@dataclass(frozen=True, slots=True)
class Blown:
    """A cable blown from place ``a`` to place ``b``, into the microduct ``way`` and on through the
    couplers after it."""

    name: str
    od_mm: float
    a: str
    b: str
    way: Way
    fibers: int | None = None


@dataclass(frozen=True, slots=True)
class Network:
    """Tube cables, the joins between their microducts and the cables blown through them."""

    tubes: tuple[Tube, ...]
    joins: tuple[Join, ...] = ()
    cables: tuple[Blown, ...] = ()

    def __post_init__(self) -> None:
        for what, names in (("tube cable", [t.name for t in self.tubes]),
                            ("cable", [c.name for c in self.cables])):  # fmt: skip
            twice = sorted({n for n in names if names.count(n) > 1})
            if twice:
                raise BlownFiberError(f"Give each {what} a name of its own: {', '.join(twice)}.")
        by_name = {t.name: t for t in self.tubes}
        for j in self.joins:
            if not _parts().get(j.part, {}).get("joins"):
                able = ", ".join(s for s, p in _parts().items() if p["joins"])
                raise BlownFiberError(f"“{j.part}” doesn't join microducts; use {able}.")
            for name, way in (j.a, j.b):
                self._has(by_name, name, way)
                if j.place not in by_name[name].places:
                    raise BlownFiberError(f"{name} doesn't reach {j.place}: it runs from "
                                          f"{' to '.join(by_name[name].places)}.")  # fmt: skip
        for c in self.cables:
            self._has(by_name, *c.way)

    @staticmethod
    def _has(by_name: dict[str, Tube], name: str, way: int) -> None:
        if name not in by_name:
            raise BlownFiberError(f"No tube cable named {name}.")
        if way not in by_name[name].ways:
            n = len(by_name[name].ways)
            raise BlownFiberError(f"{name} has microducts 1 to {n}; there is no {way}.")


@dataclass(frozen=True, slots=True)
class Path:
    """One way through a network, end to end: the microducts it takes in order, the places it
    passes, the joins between, its length and its turns."""

    ways: tuple[Way, ...]
    places: tuple[str, ...]
    joins: tuple[Join, ...]
    length_m: float
    turns_deg: float

    @property
    def label(self) -> str:
        """Its microducts in order, such as ``T1:3 > T2:1``."""
        return " > ".join(f"{name}:{way}" for name, way in self.ways)


def path(network: Network, way: Way) -> Path:
    """The path through a microduct, followed both ways to its ends.

    Parameters
    ----------
    network
        The network.
    way
        A tube cable's name and the number of one of its microducts.

    Returns
    -------
    Path
        The path, from the end nearest the first tube cable's start.
    """
    tubes = {t.name: t for t in network.tubes}
    network._has(tubes, *way)
    met: dict[tuple[str, Way], list[tuple[Way, Join]]] = {}
    for j in network.joins:
        met.setdefault((j.place, j.a), []).append((j.b, j))
        met.setdefault((j.place, j.b), []).append((j.a, j))

    cut = _cuts(network)

    def follow(at: Way, place: str, seen: set[Way]) -> Iterator[tuple[Way, str, Join]]:
        while True:
            onward = next(((w, j) for w, j in met.get((place, at), ()) if w not in seen), None)
            if onward is None:
                return
            at, join = onward
            seen.add(at)
            t = tubes[at[0]]
            place = cut[at].place if place == t.a else t.a
            yield at, place, join

    seen = {way}
    t = tubes[way[0]]
    after = list(follow(way, cut[way].place, seen))
    before = list(follow(way, t.a, seen))[::-1]
    ways = (*(w for w, _, _ in before), way, *(w for w, _, _ in after))
    places = (*(p for _, p, _ in before), t.a, cut[way].place, *(p for _, p, _ in after))
    joins = (*(j for _, _, j in before), *(j for _, _, j in after))
    return Path(ways, places, joins, float(sum(cut[w].at_m for w in ways)),
                sum(cut[w].turns_deg for w in ways))  # fmt: skip


def _cuts(network: Network) -> dict[Way, Stop]:
    """Where each microduct ends: the first stop it is joined at, or else its tube cable's end."""
    met = {(j.place, w) for j in network.joins for w in (j.a, j.b)}
    return {(t.name, n): next((s for s in t.stops if (s.place, (t.name, n)) in met),
                              Stop(t.b, t.length_m, t.turns_deg))
            for t in network.tubes for n in t.ways}  # fmt: skip


def paths(network: Network) -> list[Path]:
    """Every path of a network, each once, in the order of its tube cables.

    Parameters
    ----------
    network
        The network.

    Returns
    -------
    list[Path]
        The paths, empty microducts too.
    """
    out: list[Path] = []
    done: set[Way] = set()
    for t in network.tubes:
        for n in t.ways:
            if (t.name, n) not in done:
                found = path(network, (t.name, n))
                done.update(found.ways)
                out.append(found)
    return out


def _in(network: Network, p: Path) -> list[Blown]:
    return [c for c in network.cables if c.way in p.ways]


def spares(network: Network) -> list[Path]:
    """The paths with no cable in them, kept for growth.

    Parameters
    ----------
    network
        The network.

    Returns
    -------
    list[Path]
        The empty paths.
    """
    return [p for p in paths(network) if not _in(network, p)]


def check(network: Network) -> list[Problem]:
    """What would stop the cables, or the tubes, from going in.

    Parameters
    ----------
    network
        The network.

    Returns
    -------
    list[Problem]
        Of these kinds: ``tube-size``, ``tube-joined-twice``, ``tube-cut``, ``tube-jacket``,
        ``tube-bend``, ``gas-block``, ``tube-occupied``, ``path-broken``, ``jetting-fill`` and
        ``blown-length``.
    """
    out: list[Problem] = []
    tubes = {t.name: t for t in network.tubes}
    for t in network.tubes:
        out += _tube(t)
    used: dict[tuple[str, Way], int] = {}
    for j in network.joins:
        out += _join(j, tubes)
        for w in (j.a, j.b):
            used[(j.place, w)] = used.get((j.place, w), 0) + 1
    out += [Problem("tube-joined-twice", f"{_w(w)} is joined {n} times at {place}: a microduct "
                    "goes on into one other.", (w[0],))
            for (place, w), n in used.items() if n > 1]  # fmt: skip
    cut = _cuts(network)
    out += [Problem("tube-cut", f"{_w(w)} is cut at {cut[w].place}, so it can't be joined at "
                    f"{place} after it: join another microduct there.", (w[0],))
            for place, w in used if place not in (tubes[w[0]].a, cut[w].place)]  # fmt: skip
    for p in paths(network):
        held = _in(network, p)
        if len(held) > 1:
            names = ", ".join(c.name for c in held)
            out.append(Problem("tube-occupied", f"{names} are in one path, {p.label}: a microduct "
                               "takes one cable.", tuple(c.name for c in held)))  # fmt: skip
        for c in held:
            out += _cable(c, p, tubes)
    return out


def _w(way: Way) -> str:
    return f"{way[0]}, microduct {way[1]}"


def _tube(t: Tube) -> list[Problem]:
    out = []
    space = _spaces()[t.space]
    if t.product.jacket not in space["jackets"]:
        able = " or ".join(_JACKET_WORDS.get(j, j) for j in space["jackets"])
        has = _JACKET_WORDS.get(t.product.jacket, t.product.jacket)
        out.append(Problem("tube-jacket", f"{t.name} runs through {space['name']}, and its jacket "
                           f"is {has}: use {able}.", (t.name,),
                           source=space["source"]))  # fmt: skip
    spec = t.product.spec
    if spec and t.tightest_mm is not None and t.tightest_mm < spec.bend_supported_mm - EPS:
        out.append(Problem("tube-bend", f"{t.name} turns round {fmt(t.tightest_mm, 'mm')}, tighter "
                           f"than the {fmt(spec.bend_supported_mm, 'mm')} it may be held to: use "
                           "wider fittings, or fewer microducts in each tube cable.",
                           (t.name,)))  # fmt: skip
    return out


def _join(j: Join, tubes: dict[str, Tube]) -> list[Problem]:
    out = []
    a, b = tubes[j.a[0]], tubes[j.b[0]]
    if a.product.microduct != b.product.microduct:
        one, two = (MICRODUCTS[t.product.microduct].label for t in (a, b))
        out.append(Problem("tube-size", f"{_w(j.a)} is {one} and {_w(j.b)} is {two}: join tubes of "
                           "one size, so nothing catches the cable's tip.",
                           (a.name, b.name)))  # fmt: skip
    if {a.space, b.space} > {"outdoor"} and not _parts()[j.part]["blocks_gas"]:
        out.append(Problem("gas-block", f"{_w(j.a)} and {_w(j.b)} meet at {j.place}, where the "
                           "path comes in from outdoors: use a gas block there, not a "
                           f"{_parts()[j.part]['name'].lower()}.", (a.name, b.name),
                           source=_parts()["gas-block"]["source"]))  # fmt: skip
    return out


def _cable(c: Blown, p: Path, tubes: dict[str, Tube]) -> list[Problem]:
    out = []
    ends = (p.places[0], p.places[-1])
    if {c.a, c.b} != set(ends):
        out.append(Problem("path-broken", f"{c.name} goes from {c.a} to {c.b}, and its path runs "
                           f"from {ends[0]} to {ends[1]}: join the microducts between, or cut the "
                           "path there.", (c.name,)))  # fmt: skip
    for size in dict.fromkeys(tubes[n].product.microduct for n, _ in p.ways):
        found = check_jetting(c.od_mm, size)
        if not found.passes:
            why = ("too large for the air to carry it: use a larger microduct or a smaller cable"
                   if found.status == "high" else
                   "loose enough to buckle: use a smaller microduct")  # fmt: skip
            out.append(Problem("jetting-fill", f"{c.name} takes "
                               f"{fmt(found.ratio * 100, 'fill_pct')} of the diameter of its "
                               f"{MICRODUCTS[size].label} microduct, {why}.",
                               (c.name,), source=JETTING_SOURCE))  # fmt: skip
    if p.length_m > MAX_BLOWN_M + EPS:
        out.append(Problem("blown-length", f"{c.name} is {fmt(p.length_m, 'm')} long, over the "
                           f"{fmt(MAX_BLOWN_M, 'm')} typically blown in one go: ask the maker, or "
                           "blow it both ways from a point between.", (c.name,), "warning",
                           BLOWING_SOURCE))  # fmt: skip
    return out


SCHEDULE_HEADER = ("Path", "From", "To", "Length (m)", "Turns (deg)", "Cable", "Fibers")


def schedule(network: Network) -> list[tuple[str, str, str, float, int, str, int | None]]:
    """The tube assignment schedule, one row for each path, as ``SCHEDULE_HEADER`` names them: what
    the crew labels, and what is still empty.

    Parameters
    ----------
    network
        The network.

    Returns
    -------
    list[tuple]
        The rows. A path with no cable is a ``spare``.
    """
    out = []
    for p in paths(network):
        held = _in(network, p)
        out.append((p.label, p.places[0], p.places[-1], round(p.length_m, 1),
                    round(p.turns_deg), ", ".join(c.name for c in held) or "spare",
                    sum(c.fibers or 0 for c in held) or None))  # fmt: skip
    return out


def bom(network: Network) -> list[tuple[float, str, str, str, str]]:
    """The parts of a network, as ``parts.assembly.bom`` gives them: (quantity, unit, slug, name,
    level). Tube cables and blown cables are by the meter; every empty path is capped at both ends.

    Parameters
    ----------
    network
        The network.

    Returns
    -------
    list[tuple]
        The lines, tube cables first.
    """
    rows: dict[tuple[str, str, str, str], float] = {}

    def add(n: float, unit: str, slug: str, name: str, level: str) -> None:
        key = (unit, slug, name, level)
        rows[key] = rows.get(key, 0) + n

    for t in network.tubes:
        p = t.product
        slug = f"{p.kind}-{p.jacket}-{p.ways}x{p.microduct}"
        add(t.length_m, "m", slug, p.label if p.kind in KINDS else slug, "element")
    for c in network.cables:
        add(path(network, c.way).length_m, "m", f"blown-{c.fibers or 'x'}f-{c.od_mm:g}",
            f"Micro cable, {f'{c.fibers} fibers, ' if c.fibers else ''}{c.od_mm:g} mm",
            "element")  # fmt: skip
    for what, count in _fittings(network):
        part = _parts()[what[0]]
        add(count, "each", f"{what[0]}-{what[1]}",
            f"{part['name']}, {MICRODUCTS[what[1]].label}", "accessory")  # fmt: skip
    return [(round(n, 1), *key) for key, n in rows.items()]


def _fittings(network: Network) -> Sequence[tuple[tuple[str, str], int]]:
    """Each join's part and the caps on empty paths, by the size of microduct."""
    tubes = {t.name: t for t in network.tubes}
    out: list[tuple[tuple[str, str], int]] = []
    out += [((j.part, tubes[j.a[0]].product.microduct), 1) for j in network.joins]
    for p in spares(network):
        out += [(("end-cap", tubes[w[0]].product.microduct), 1) for w in (p.ways[0], p.ways[-1])]
    return out
