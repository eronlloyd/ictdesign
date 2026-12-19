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

**Its load.** ``check()`` adds up the IT gear on the busbar against the shelves, and works
out each node's current, and the busbar's, at the bottom of the window. A node's current must
stay within its input connector's 100 A:

>>> from ictdesign.power.circuits import Load
>>> nodes = [Load(f"GPU-{i}", 4200) for i in range(1, 7)]
>>> result = check(r, nodes)
>>> result.load_w, result.busbar_a, result.passes
(25200, 547.83, True)
>>> for problem in check(r, nodes + [Load("GPU-7", 5000)]).failures:
...     print(problem)
A07 draws 30200 W; its 2 shelves give 30000 W with one rectifier each out.
GPU-7 draws 108.7 A at 46 V; an ORv3 IT gear connector carries 100 A.

The busbar's own rating comes from its maker: give it as ``busbar_a`` to have it checked.
Battery backup units, and the AC circuits that feed the shelves, are not modeled here yet.
"""

from dataclasses import dataclass
from functools import cache

from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import fmt
from .circuits import Load

__all__ = ["OcpError", "BusWindow", "Shelf", "bus_window", "shelf", "Rack48", "RackResult",
           "check", "Load"]  # fmt: skip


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


def check(rack: Rack48, loads: list[Load]) -> RackResult:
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
