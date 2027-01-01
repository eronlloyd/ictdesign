"""OCP Open Rack V3 (ORv3): the 48 V busbar down the back of a rack, the power shelves that
feed it, and the IT gear that takes power from it (#324). Data from ``data/ocp.toml``.

**The rack.** A ``Rack48`` is its power shelves, on one busbar, at one of the base
specification's voltage options. Each 15 kW shelf has six 3 kW rectifiers and carries its
rating with one of them out (N+1):

>>> r = Rack48("A07", shelves=2)
>>> s = shelf()
>>> s.rectifiers, s.redundant_w, r.capacity_w
(6, 15000, 30000)
>>> bus_window()
BusWindow(slug='orv3-51v', name='ORv3 51 V', nominal_v=51, min_v=46, max_v=52, source=...)

**Its load.** ``calculate()`` adds up the IT gear on the busbar against the shelves, and works
out each node's current, and the busbar's, at the bottom of the window. A node's current must
stay within its input connector's 100 A:

>>> from ictdesign.power.circuits import Load
>>> nodes = [Load(f"GPU-{i}", 4200) for i in range(1, 7)]
>>> result = calculate(r, nodes)
>>> result.load_w, result.busbar_a, result.passes
(25200, 547.83, True)
>>> for problem in calculate(r, nodes + [Load("GPU-7", 5000)]).failures:
...     print(problem)
A07 draws 30200 W; its 2 shelves give 30000 W with one rectifier each out.
GPU-7 draws 108.7 A at 46 V; an ORv3 IT gear connector carries 100 A.

The busbar's own rating comes from its maker: give it as ``busbar_a`` to have it checked.
Battery backup units, and the AC circuits that feed the shelves, are not modeled here yet.

**The DC tier of an AI hall** (#936). A disaggregated power rack stands beside the IT racks
it feeds and sends them ±400 V or 800 V DC by cables of a fixed power. ``feed()`` counts the
cables each IT rack needs and checks the total against the power rack:

>>> pr = power_rack()
>>> pr.max_kw, pr.cable_kw
(1100, (50, 100))
>>> f = feed(pr, {"IT-1": 240, "IT-2": 240, "IT-3": 240, "IT-4": 240})
>>> f.load_kw, f.cables, f.passes
(960, {'IT-1': 3, 'IT-2': 3, 'IT-3': 3, 'IT-4': 3}, True)
>>> feed(pr, {"IT-1": 600, "IT-2": 600}).failures
('mt-diablo carries 1200 kW; it gives up to 1100 kW.',)

A rack spot fed by several feeds must keep its load with the spare ones lost. In the
Deschutes 4-feed spot, 3 feeds carry 90 kW, so each must carry 30 kW:

>>> s = spot_check(80)
>>> s.per_feed_kw, s.passes
(26.67, True)
>>> spot_check(95).failures
('95 kW is more than the 90 kW a deschutes-4-feed rack spot keeps with 1 feed lost.',)

A medium-voltage solid state transformer takes the utility's voltage and gives 800 V DC.
``mv_feed()`` shares a hall's DC loads among as many as they need, each load whole on one source,
and adds the spare ones. What you leave out is assumed, and listed:

>>> mv_source("sst-34.5kv").ratings_mw
(5, 10)
>>> pods = {"Pod 1": 3840, "Pod 2": 3840, "Pod 3": 3840}
>>> hall = mv_feed(mv_source("sst-34.5kv"), pods, rating_mw=10)
>>> [(b.name, tuple(b.loads_kw), b.used_pct, b.input_a) for b in hall.blocks]
[('SST-1', ('Pod 1', 'Pod 2'), 76.8, 133.8), ('SST-2', ('Pod 3',), 38.4, 66.9)]
>>> hall.count, hall.passes
(3, True)
>>> for value in hall.assumed:
...     print(value)
1 spare source
Below half load, sources as efficient as from half load up (98 %)

``schematic.models.from_mv_feed`` draws it as a single line.
"""

import math
from dataclasses import dataclass
from functools import cache

from .._compat import renamed_function
from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import fmt, within
from .circuits import Load

__all__ = ["OcpError", "BusWindow", "Shelf", "bus_window", "shelf", "Rack48", "RackResult",
           "calculate", "check", "Load", "PowerRack", "power_rack", "FeedResult", "feed",
           "SpotFeed", "spot_feed", "SpotResult", "spot_check", "MvSource",
           "mv_source", "MvBlock", "MvFeed", "mv_feed"]  # fmt: skip


class OcpError(ICTDesignError):
    """An Open Rack that cannot be worked out as given."""


@dataclass(frozen=True, slots=True)
class BusWindow:
    """The voltage the IT gear must accept from an ORv3 busbar."""

    slug: str
    name: str
    nominal_v: float
    min_v: float
    max_v: float
    source: str = ""

    def __repr__(self) -> str:
        return (f"BusWindow(slug={self.slug!r}, name={self.name!r}, nominal_v={self.nominal_v}, "
                f"min_v={self.min_v}, max_v={self.max_v}, source=...)")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Shelf:
    """An ORv3 power shelf: its rectifiers and their power, its output with one spare, and
    its AC input."""

    slug: str
    name: str
    rectifiers: int
    rectifier_w: float
    redundant_w: float
    ac_v: str
    source: str


@cache
def _table(name: str) -> dict[str, dict]:
    return by_slug("ocp", name)


def bus_window(slug: str = "orv3-51v") -> BusWindow:
    """A busbar voltage option: ``"orv3-51v"`` (46 to 52 V) or ``"orv3-54v"`` (52 to 56 V).

    Parameters
    ----------
    slug
        ``orv3-51v`` or ``orv3-54v``.

    Returns
    -------
    BusWindow
        The window.

    Raises
    ------
    OcpError
        The slug is not one of those.
    """
    found = _table("bus_window").get(slug)
    if found is None:
        raise OcpError(f"“{slug}” is not a busbar voltage (use {', '.join(_table('bus_window'))}).")
    return BusWindow(**found)


def shelf(slug: str = "orv3-15kw") -> Shelf:
    """A power shelf by its slug: ``"orv3-15kw"``.

    Parameters
    ----------
    slug
        The shelf's slug.

    Returns
    -------
    Shelf
        The shelf.

    Raises
    ------
    OcpError
        No shelf has that slug.
    """
    found = _table("shelf").get(slug)
    if found is None:
        raise OcpError(f"“{slug}” is not a power shelf (use {', '.join(_table('shelf'))}).")
    return Shelf(**found)


def _rule(slug: str) -> float:
    return _table("rule")[slug]["value"]


@dataclass(frozen=True, slots=True)
class Rack48:
    """An ORv3 rack: ``shelves`` power shelves of ``shelf`` on one busbar at ``window``, and
    the busbar's rating (``busbar_a``) if known."""

    name: str
    shelves: int = 1
    shelf: str = "orv3-15kw"
    window: str = "orv3-51v"
    busbar_a: float | None = None

    def __post_init__(self):
        if self.shelves < 1:
            raise OcpError(f"{self.name}: give at least one power shelf.")
        if self.busbar_a is not None and self.busbar_a <= 0:
            raise OcpError(f"{self.name}: a busbar rating is above 0 A.")
        shelf(self.shelf)
        bus_window(self.window)

    @property
    def capacity_w(self) -> float:
        """What the shelves give with one rectifier out in each."""
        return self.shelves * shelf(self.shelf).redundant_w


@dataclass(frozen=True, slots=True)
class RackResult:
    """A rack against its IT gear."""

    rack: Rack48
    load_w: float
    busbar_a: float  # at the bottom of the window
    node_a: dict[str, float]
    problems: tuple[str, ...]

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


def calculate(rack: Rack48, loads: list[Load]) -> RackResult:
    """The IT gear on ``rack``'s busbar against its shelves (one rectifier out in each), each
    node's input connector and, if given, the busbar's rating, at the window's lowest
    voltage.

    Parameters
    ----------
    rack
        The 48 V rack.
    loads
        The IT gear on its busbar.

    Returns
    -------
    RackResult
        The rack's result.
    """
    w = bus_window(rack.window)
    load = round(sum(ld.draw_w for ld in loads), 2)
    node_a = {ld.name: round(ld.draw_w / w.min_v, 2) for ld in loads}
    bus_a = round(load / w.min_v, 2)
    problems = []
    if load > rack.capacity_w:
        n = rack.shelves
        problems.append(f"{rack.name} draws {fmt(load, 'load_w')}; its {n} "
                        f"shel{'ves' if n > 1 else 'f'} "
                        f"give {rack.capacity_w:g} W with one rectifier each out.")  # fmt: skip
    limit = _rule("it-gear-connector-a")
    for name, a in node_a.items():
        if a > limit:
            problems.append(f"{name} draws {fmt(a, 'draw_a')} at {w.min_v:g} V; an ORv3 IT gear "
                            f"connector "
                            f"carries {limit:g} A.")  # fmt: skip
    if rack.busbar_a is not None and bus_a > rack.busbar_a:
        problems.append(f"{rack.name}'s busbar carries {fmt(bus_a, 'bus_a')} at {w.min_v:g} V; "
                        f"it is "
                        f"rated {rack.busbar_a:g} A.")  # fmt: skip
    for ld in loads:
        if ld.min_v and ld.min_v > w.min_v:
            problems.append(f"{ld.name} needs {ld.min_v:g} V; the {w.name} busbar may fall to "
                            f"{w.min_v:g} V.")  # fmt: skip
    return RackResult(rack, load, bus_a, node_a, tuple(problems))


check = renamed_function("check", calculate)  # the old name, until 0.8


@dataclass(frozen=True, slots=True)
class PowerRack:
    """A disaggregated power rack: its frame (``width_mm`` and ``depth_mm`` are the makers'
    options), its DC output, the most it gives and the power of each output cable."""

    slug: str
    name: str
    height_mm: float
    tall_height_mm: float
    width_mm: tuple[float, ...]
    depth_mm: tuple[float, ...]
    target_load_lb: float
    output: str
    max_kw: float
    cable_kw: tuple[float, ...]
    source: str

    @property
    def target_load_kg(self) -> float:
        """The target load in kilograms."""
        return round(self.target_load_lb * 0.45359237, 1)


def _row(table: str, slug: str, what: str) -> dict:
    found = _table(table).get(slug)
    if found is None:
        raise OcpError(f"“{slug}” is not a {what} (use {', '.join(_table(table))}).")
    return {k: tuple(v) if isinstance(v, list) else v for k, v in found.items()}


def power_rack(slug: str = "mt-diablo") -> PowerRack:
    """A disaggregated power rack by its slug: ``"mt-diablo"``.

    Raises
    ------
    OcpError
        No power rack has that slug.
    """
    return PowerRack(**_row("power_rack", slug, "power rack"))


@dataclass(frozen=True, slots=True)
class FeedResult:
    """A power rack against the IT racks it feeds: the total and each rack's cables."""

    rack: PowerRack
    load_kw: float
    cable_kw: float
    cables: dict[str, int]
    problems: tuple[str, ...]

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


def feed(rack: PowerRack, loads_kw: dict[str, float], *, cable_kw: float = 100) -> FeedResult:
    """The IT racks ``rack`` feeds, by name and load, against its output, and the cables of
    ``cable_kw`` each IT rack needs.

    Parameters
    ----------
    rack
        The power rack.
    loads_kw
        Each IT rack's load.
    cable_kw
        One of the rack's cable options.

    Returns
    -------
    FeedResult
        The total, the cables per IT rack and what fails.

    Raises
    ------
    OcpError
        The cable size is not one of the rack's, or a load is negative.
    """
    if cable_kw not in rack.cable_kw:
        raise OcpError(f"{rack.slug} feeds by cables of "
                       f"{' or '.join(f'{c:g}' for c in rack.cable_kw)} kW.")  # fmt: skip
    if any(kw < 0 for kw in loads_kw.values()):
        raise OcpError("An IT rack's load is 0 kW or more.")
    load = round(sum(loads_kw.values()), 2)
    cables = {name: math.ceil(round(kw / cable_kw, 9)) for name, kw in loads_kw.items()}
    problems = []
    if load > rack.max_kw:
        problems.append(f"{rack.slug} carries {fmt(load, 'load_kw')}; it gives up to "
                        f"{fmt(rack.max_kw, 'load_kw')}.")  # fmt: skip
    return FeedResult(rack, load, cable_kw, cables, tuple(problems))


@dataclass(frozen=True, slots=True)
class SpotFeed:
    """How the facility feeds one rack spot."""

    slug: str
    name: str
    feeds: int
    spare_feeds: int
    outlets_per_feed: int
    spot_kw: float
    source: str


def spot_feed(slug: str = "deschutes-4-feed") -> SpotFeed:
    """A rack-spot feed arrangement by its slug: ``"deschutes-4-feed"``.

    Raises
    ------
    OcpError
        No arrangement has that slug.
    """
    return SpotFeed(**_row("spot_feed", slug, "rack-spot feed"))


@dataclass(frozen=True, slots=True)
class SpotResult:
    """A rack spot's load against its feeds, with the spare feeds lost."""

    spot: SpotFeed
    load_kw: float
    per_feed_kw: float
    problems: tuple[str, ...]

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


def spot_check(load_kw: float, spot: SpotFeed | None = None) -> SpotResult:
    """A rack spot's ``load_kw`` with its spare feeds lost: what each live feed carries, and
    whether the spot keeps the load.

    Raises
    ------
    OcpError
        The load is negative.
    """
    spot = spot or spot_feed()
    if load_kw < 0:
        raise OcpError("A rack spot's load is 0 kW or more.")
    live = spot.feeds - spot.spare_feeds
    problems = []
    if load_kw > spot.spot_kw:
        lost = spot.spare_feeds
        problems.append(f"{fmt(load_kw, 'load_kw')} is more than the "
                        f"{fmt(spot.spot_kw, 'load_kw')} a {spot.slug} rack spot keeps with "
                        f"{lost} feed{'s' if lost > 1 else ''} lost.")  # fmt: skip
    return SpotResult(spot, load_kw, round(load_kw / live, 2), tuple(problems))


@dataclass(frozen=True, slots=True)
class MvSource:
    """A medium-voltage source of the DC tier, for a single-line drawing's source block.
    ``ratings_mw`` is the DC power it comes rated for. ``min_efficiency_pct`` is its power train's
    from half load up, and ``min_power_factor`` its input's from 20 % load up. ``length_mm``,
    ``depth_mm`` and ``height_mm`` are the largest outline its specification allows."""

    slug: str
    name: str
    input_kv: float
    output_v: float
    ratings_mw: tuple[float, ...]
    min_efficiency_pct: float
    min_power_factor: float
    length_mm: float
    depth_mm: float
    height_mm: float
    source: str


def mv_source(slug: str = "sst-13.8kv") -> MvSource:
    """A medium-voltage source by its slug: ``"sst-13.8kv"`` or ``"sst-34.5kv"``.

    Raises
    ------
    OcpError
        No source has that slug.
    """
    return MvSource(**_row("mv_source", slug, "medium-voltage source"))


@dataclass(frozen=True, slots=True)
class MvBlock:
    """One medium-voltage source in use: the loads on it, how much of its rating they take, and the
    current it draws from the medium-voltage side."""

    name: str
    loads_kw: dict[str, float]
    load_kw: float
    used_pct: float
    input_a: float


@dataclass(frozen=True, slots=True)
class MvFeed:
    """The medium-voltage sources of a hall: the ``blocks`` that carry its loads and the ``spare``
    ones, all of ``rating_mw``, and what was ``assumed`` and is still to be confirmed."""

    source: MvSource
    rating_mw: float
    blocks: tuple[MvBlock, ...]
    spare: int
    assumed: tuple[str, ...]
    problems: tuple[str, ...]

    @property
    def count(self) -> int:
        """The sources to place, spares included."""
        return len(self.blocks) + self.spare

    @property
    def load_kw(self) -> float:
        """The DC load of all of them."""
        return round(sum(b.load_kw for b in self.blocks), 2)

    @property
    def failures(self) -> tuple[str, ...]:
        return self.problems

    @property
    def passes(self) -> bool:
        return not self.problems


def mv_feed(source: MvSource, loads_kw: dict[str, float], *, rating_mw: float | None = None,
            spare: int | None = None) -> MvFeed:  # fmt: skip
    """Share DC loads, such as a hall's pods, among medium-voltage sources.

    The loads are taken in order. Each goes whole on one source, and a new source starts when the
    next load doesn't fit. Loads are as the racks draw them: add the loss of the DC run yourself.
    The input current is at the source's nominal voltage, with its least efficiency and power
    factor, without its fans and controls.

    Parameters
    ----------
    source
        The source, from ``mv_source``.
    loads_kw
        The DC load of each pod, row or rack, by name.
    rating_mw
        One of the source's ratings. Left out, the smallest that carries the largest load.
    spare
        How many sources stand by to take over from any other. Left out, 1.

    Returns
    -------
    MvFeed
        The sources and their loads, what was assumed, and the loads that are over the rating.

    Raises
    ------
    OcpError
        There is no load, one isn't above 0 kW, the rating isn't one of the source's, or ``spare``
        is below 0.
    """
    if not loads_kw or any(kw <= 0 for kw in loads_kw.values()):
        raise OcpError("Give the sources at least one load, each above 0 kW.")
    if spare is not None and spare < 0:
        raise OcpError("A number of spare sources is 0 or more.")
    assumed = []
    if rating_mw is None:
        most = max(loads_kw.values())
        rating_mw = next((r for r in sorted(source.ratings_mw) if within(most, r * 1000)),
                         max(source.ratings_mw))  # fmt: skip
        if len(source.ratings_mw) > 1:
            assumed.append(f"Sources of {rating_mw:g} MW")
    elif rating_mw not in source.ratings_mw:
        raise OcpError(f"{source.slug} comes rated for "
                       f"{' or '.join(f'{r:g}' for r in source.ratings_mw)} MW.")  # fmt: skip
    if spare is None:
        spare = 1
        assumed.append("1 spare source")
    groups: list[dict[str, float]] = []
    for name, kw in loads_kw.items():
        if not groups or not within(sum(groups[-1].values()) + kw, rating_mw * 1000):
            groups.append({})
        groups[-1][name] = kw
    blocks, problems = [], []
    per_a = (math.sqrt(3) * source.input_kv * source.min_power_factor
             * source.min_efficiency_pct / 100)  # fmt: skip
    for i, loads in enumerate(groups, 1):
        load = round(sum(loads.values()), 2)
        used = round(load / rating_mw / 10, 1)
        blocks.append(MvBlock(f"SST-{i}", loads, load, used, round(load / per_a, 1)))
        if not within(load, rating_mw * 1000):
            problems.append(f"{next(iter(loads))} draws {fmt(load, 'load_kw')}; one {source.slug} "
                            f"source gives up to {rating_mw * 1000:g} kW.")  # fmt: skip
    if any(b.used_pct < 50 for b in blocks):
        assumed.append("Below half load, sources as efficient as from half load up "
                       f"({source.min_efficiency_pct:g} %)")  # fmt: skip
    return MvFeed(source, rating_mw, tuple(blocks), spare, tuple(assumed), tuple(problems))
