"""The approved geometric test catalog (#534): small layouts, each built to test one thing
the routing engine must get right, with the request to route and the result expected.

Each fixture is a ``Fixture``: its catalog ``id`` (``G1``), a ``title``, the ``expected``
result in words, as approved, a ``layout`` and the two racks to route between. The tests
(``tests/test_routing.py``) check each one exactly, and ``routing.plan`` and ``routing.iso``
draw them for review. Fixtures from later phases join as each phase lands.

>>> f = fixture("G1")
>>> f.title, f.a, f.b
('One straight tray, one cable, ends at both racks', 'rack:A01', 'rack:A02')
>>> ids()[:3]
('G1', 'G2', 'G3')
"""

import random
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Any

from ..errors import ICTDesignError
from ..spaces.floor import Floor, Keepout, Layout, PlacedRack, rect
from ..spaces.floor import Pathway as Way
from ..spaces.racks import Rack, rack_type

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .horizontal import Horizontal
    from .rules import Rules


CABINET = "generic-cabinet-42u-600x1070"
LADDER = "generic:ladder-12x4"
_LIP_TO_CENTER_MM = 304.8 / 2 + 100  # a 12 in tray's half width and its waterfall's lip


@dataclass(frozen=True)
class Fixture:
    """One scenario of the catalog: route from rack ``a`` to rack ``b`` in ``layout``, with
    ``slack_mm`` at each end."""

    id: str
    title: str
    expected: str
    layout: Layout
    a: str
    b: str
    slack_mm: int = 0
    rules: dict = field(default_factory=dict)  # routing.rules.Rules arguments, for S fixtures
    requests: tuple = ()  # routing.assign.Request, for F fixtures: many cables at once
    options: dict = field(default_factory=dict)  # routing.assign arguments, for F fixtures
    zones: tuple = ()  # routing.horizontal.CeilingZone, for H fixtures
    hook_runs: tuple = ()  # routing.horizontal.HookRun, for H fixtures

    def horizontal(self, **kw: Any) -> "Horizontal":
        """The fixture's ``routing.horizontal.route`` result, its arguments updated by ``kw``."""
        from .horizontal import route

        return route(self.layout, kw.pop("zones", self.zones), kw.pop("runs", self.hook_runs),
                     **kw)  # fmt: skip

    def make_rules(self, **kw: Any) -> "Rules":
        """The fixture's ``routing.rules.Rules``, its arguments updated by ``kw``."""
        from .rules import Rules

        return Rules(self.layout, **{**self.rules, **kw})


def _room(width_mm: float = 12000, depth_mm: float = 8000) -> Layout:
    return Layout(Floor("Test room", rect(0, 0, width_mm, depth_mm), ceiling_mm=3600))


def _cab(lay: Layout, name: str, x: float, y: float, facing: str = "south") -> PlacedRack:
    p = lay.place(Rack(rack_type(CABINET)), x, y, facing=facing)
    p.facility_id = name
    return p


def _tray(name: str, pts, z: float, **kw) -> Way:
    return Way(name, tuple(pts), elevation_mm=z, product=kw.pop("product", LADDER), **kw)


def hall(rows: int, per: int, pitch_mm: float = 700, seed: int = 0) -> Layout:
    """A data hall of ``rows`` rows of ``per`` cabinets ``pitch_mm`` apart, each row under a
    ladder tray that tees into a spine along the west wall: the layout the property tests and
    the benchmarks (``scripts/bench_routing.py``) route on. Cabinets are named ``R<row><k>``
    (``R0003`` is row 0, cabinet 3) and, like the pathways, added in an order shuffled by
    ``seed``, which changes nothing a route depends on.

    >>> lay = hall(2, 3)
    >>> len(lay.racks), sorted(p.name for p in lay.pathways)
    (6, ['Row 0', 'Row 1', 'Spine'])
    """
    lay = _room(per * pitch_mm + 3000, rows * 3000 + 3000)
    rng = random.Random(seed)
    cabs = [(f"R{r}{k:03d}" if per > 99 else f"R{r}{k:02d}", 1500 + k * pitch_mm, 1500 + r * 3000)
            for r in range(rows) for k in range(per)]  # fmt: skip
    rng.shuffle(cabs)
    for name, x, y in cabs:
        _cab(lay, name, x, y)
    ways = [_tray(f"Row {r}", ((1000, 1700 + r * 3000), (1800 + per * pitch_mm, 1700 + r * 3000)),
                  2400) for r in range(rows)]  # fmt: skip
    ways.append(_tray("Spine", ((1000, 1200), (1000, 1700 + (rows - 1) * 3000)), 2400))
    rng.shuffle(ways)
    lay.pathways += ways
    return lay


_TURNED = {"north": "west", "west": "north", "south": "east", "east": "south"}


def _swap(points) -> tuple:
    return tuple((y, x) for x, y in points)


def turned(f: Fixture) -> Fixture:
    """A rack-to-rack fixture mirrored and rotated by 90 degrees (its x and y swapped): racks,
    pathways, keepouts, rooms, and the walls and plenums of its rules. Routes in it must have
    the same lengths, turns and findings as in ``f`` (row M1).

    >>> f = turned(fixture("G1"))
    >>> f.layout.pathways[0].points, f.layout.racks[0].facing
    (((1200, 500), (1200, 7500)), 'east')

    Parameters
    ----------
    f
        The fixture; one of horizontal cabling (its ``zones`` or ``hook_runs``) is refused.

    Returns
    -------
    Fixture
        The turned fixture, with the same id and request.

    Raises
    ------
    ICTDesignError
        The fixture is one of horizontal cabling.
    """
    if f.zones or f.hook_runs:
        raise ICTDesignError(f"Fixture {f.id} is horizontal cabling; turn a rack-to-rack one.")
    was = f.layout
    floor = replace(
        was.floor,
        outline=_swap(was.floor.outline),
        keepouts=[replace(k, outline=_swap(k.outline)) for k in was.floor.keepouts],
    )
    lay = replace(
        was, floor=floor,
        spaces=[replace(s, outline=_swap(s.outline)) for s in was.spaces],
        racks=[replace(p, x_mm=p.y_mm, y_mm=p.x_mm, facing=_TURNED[p.facing]) for p in was.racks],
        pathways=[replace(w, points=_swap(w.points)) for w in was.pathways])  # fmt: skip
    rules = dict(f.rules)
    if "barriers" in rules:
        rules["barriers"] = tuple(replace(b, points=_swap(b.points), sleeves=_swap(b.sleeves))
                                  for b in rules["barriers"])  # fmt: skip
    if "plenums" in rules:
        rules["plenums"] = tuple(replace(p, outline=_swap(p.outline)) for p in rules["plenums"])
    return replace(f, layout=lay, rules=rules)


def _g1() -> Fixture:
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "A02", 6000, 1000)
    lay.pathways.append(_tray("Tray", ((500, 1200), (7500, 1200)), 2400))
    return Fixture("G1", "One straight tray, one cable, ends at both racks",
                   "Single path; length = run + two drops + slack", lay, "rack:A01", "rack:A02",
                   3000)  # fmt: skip


def _crossing(tee: bool, radius_mm: float | None = None) -> Layout:
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "B01", 8700, 6000)
    lay.pathways.append(_tray("Tray X", ((500, 1200), (11500, 1200)), 2400,
                              bend_radius_mm=radius_mm))  # fmt: skip
    end = 1200 if tee else 500
    lay.pathways.append(_tray("Tray Y", ((9000, 7500), (9000, end)), 3300,
                              bend_radius_mm=radius_mm))  # fmt: skip
    return lay


def _g2() -> Fixture:
    return Fixture("G2", "Two trays crossing in plan at different heights, no fitting",
                   "No route through the crossing; the narrative says the trays don't connect",
                   _crossing(False), "rack:A01", "rack:B01")  # fmt: skip


def _g3() -> Fixture:
    return Fixture("G3", "Same crossing with a vertical tee",
                   "Route uses the tee; rise counted in length", _crossing(True), "rack:A01",
                   "rack:B01")  # fmt: skip


def _g4() -> Fixture:
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "B01", 8700, 6000)
    lay.pathways.append(_tray("Tray", ((500, 1200), (9000, 1200), (9000, 7500)), 2400))
    return Fixture("G4", "L-shaped run with a 90 degree horizontal sweep",
                   "Length follows the sweep arc, not the corner", lay, "rack:A01",
                   "rack:B01")  # fmt: skip


def _g5() -> Fixture:
    lay = _room()
    _cab(lay, "A01", 1000, 1000)  # front faces south, at y = 2070
    _cab(lay, "B01", 1000, 4000)
    lay.pathways.append(_tray("Tray", ((1300, 7500), (1300, 2190)), 2400))  # 120 mm short
    return Fixture("G5", "Tray end stops 120 mm short of a cabinet",
                   "Drop at the end with an end waterfall", lay, "rack:A01",
                   "rack:B01")  # fmt: skip


def _g6() -> Fixture:
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "A02", 6000, 1000)
    lay.pathways.append(_tray("Power", ((500, 1200), (7500, 1200)), 3100, service="power"))
    lay.pathways.append(_tray("Data", ((500, 1200), (7500, 1200)), 2400))
    return Fixture("G6", "Stacked tiers over one aisle (power above, data below)",
                   "Cables stay on their own tier", lay, "rack:A01", "rack:A02")  # fmt: skip


def _g7() -> Fixture:
    lay = _room()
    _cab(lay, "A01", 1000, 3000)
    _cab(lay, "A02", 8000, 3000)
    lay.pathways.append(_tray("Overhead", ((1300, 3200), (1300, 1000), (8300, 1000),
                                           (8300, 3200)), 2400))  # fmt: skip
    lay.pathways.append(Way("Underfloor", ((500, 3500), (9500, 3500)), width_mm=300,
                            depth_mm=100, elevation_mm=-300, kind="underfloor",
                            carrier="basket"))  # fmt: skip
    return Fixture("G7", "Raised floor plus overhead tray to the same rack",
                   "Picks the cheaper by the cost tuple; alternative shown with why it lost",
                   lay, "rack:A01", "rack:A02")  # fmt: skip


def _b1() -> Fixture:
    return Fixture("B1", "Vertical bend tighter than a fiber cable's minimum radius",
                   "Turn blocked for that cable, allowed for copper",
                   _crossing(True, radius_mm=76.2), "rack:A01", "rack:B01")  # fmt: skip


def _gap(gap_mm: float) -> Layout:
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "B01", 8000, 1000)
    lay.pathways.append(_tray("Tray A", ((500, 1200), (5000, 1200)), 2400))
    lay.pathways.append(_tray("Tray B", ((5000 + gap_mm, 1200), (9500, 1200)), 2400))
    return lay


def _g9() -> Fixture:
    return Fixture("G9", "A 0.1 mm gap between two tray ends",
                   "Treated as connected within SNAP_MM; a 2 mm gap is not", _gap(0.1),
                   "rack:A01", "rack:B01")  # fmt: skip


def _g9b() -> Fixture:
    return Fixture("G9b", "A 2 mm gap between two tray ends", "Not connected: no route",
                   _gap(2.0), "rack:A01", "rack:B01")  # fmt: skip


def _x(shuffled: bool, moved_mm: float = 0.0) -> Layout:
    """A small hall used by the determinism fixtures: two rows, a spine, a riser tee."""
    lay = _room(14000, 9000)
    names: list[tuple[str, float, float]] = [
        ("A0" + str(i), 1000 + 600 * i, 1000) for i in range(1, 5)
    ]
    names += [("B0" + str(i), 1000 + 600 * i, 6000) for i in range(1, 5)]
    names[0] = (names[0][0], names[0][1] + moved_mm, names[0][2])
    ya, yb = 2070 - _LIP_TO_CENTER_MM, 6000 + _LIP_TO_CENTER_MM  # lips at the cabinet fronts
    ways = [_tray("Row A", ((1300, ya), (4300, ya)), 2400),
            _tray("Row B", ((1300, yb), (4300, yb)), 2400),
            _tray("Spine", ((4300, ya), (4300, yb)), 2400),
            _tray("Feed", ((11500, 4000), (4300, 4000)), 3300)]  # fmt: skip
    if shuffled:
        names, ways = names[::-1], [ways[2], ways[3], ways[0], ways[1]]
    for name, x, y in names:
        _cab(lay, name, x, y, facing="south" if name.startswith("A") else "north")
    _cab(lay, "MDA", 11000, 3700, facing="west")
    lay.pathways.extend(ways)
    return lay


def _x3() -> Fixture:
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "A02", 8000, 1000)
    north, south = 1535 - 800, 1535 + 800  # the same way round either side
    lay.pathways += [_tray("West", ((1300, north), (1300, south)), 2400),
                     _tray("East", ((8300, north), (8300, south)), 2400),
                     _tray("North", ((1300, north), (8300, north)), 2400),
                     _tray("South", ((1300, south), (8300, south)), 2400)]  # fmt: skip
    return Fixture("X3", "Two equal-cost paths",
                   "The same one wins every time, by the stated tie order", lay, "rack:A01",
                   "rack:A02")  # fmt: skip


def _x1() -> Fixture:
    return Fixture("X1", "Shuffle the input order", "Byte-identical routes, narrative and stamp",
                   _x(True), "rack:A01", "rack:MDA")  # fmt: skip


def _x2() -> Fixture:
    return Fixture("X2", "Move one rack by 0.1 mm", "Same routes; stamp changes",
                   _x(False, 0.1), "rack:A01", "rack:MDA")  # fmt: skip


def _x0() -> Fixture:
    return Fixture("X0", "The determinism hall, in its first order", "The baseline for X1 to X4",
                   _x(False), "rack:A01", "rack:MDA")  # fmt: skip


def _m1() -> Fixture:
    return replace(turned(_x0()), id="M1", title="The determinism hall, mirrored and turned",
                   expected="Same lengths, turns and findings as X0")  # fmt: skip


def _m2() -> Fixture:
    lay = _x(False)
    lay.pathways.append(_tray("Island", ((8000, 7800), (12000, 7800)), 2400))
    return Fixture("M2", "The determinism hall with an unreachable tray added",
                   "Routes unchanged from X0; stamp changes", lay, "rack:A01",
                   "rack:MDA")  # fmt: skip


def _loop(south_mm: float = 1600, **north) -> Layout:
    """A01 and A02 with two ways between them: North, 800 mm north of their centers, and South,
    ``south_mm`` south; ``north`` goes to the North tray."""
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "A02", 8000, 1000)
    n, s = 1535 - 800, 1535 + south_mm
    lay.pathways += [_tray("West", ((1300, n), (1300, s)), 2400),
                     _tray("East", ((8300, n), (8300, s)), 2400),
                     _tray("North", ((1300, n), (8300, n)), 2400, **north),
                     _tray("South", ((1300, s), (8300, s)), 2400)]  # fmt: skip
    return lay


def _s1() -> Fixture:
    return Fixture("S1", "Data shares a run with power, no divider",
                   "Infeasible there; with a divider allowed", _loop(service="shared"),
                   "rack:A01", "rack:A02")  # fmt: skip


def _s2() -> Fixture:
    lay = _loop()
    lay.pathways.append(_tray("Busway", ((1300, 735 - 350), (8300, 735 - 350)), 2400,
                              service="power"))  # fmt: skip
    return Fixture("S2", "Data parallel to power under separation",
                   "Penalty and report row", lay, "rack:A01", "rack:A02")  # fmt: skip


def _s3() -> Fixture:
    lay = _loop()
    lay.floor.keepouts.append(Keepout("Duct D1", rect(4600, 400, 400, 700), "duct", 2300, 2900))
    return Fixture("S3", "Duct or beam keep-out across the shortest path", "Route goes around",
                   lay, "rack:A01", "rack:A02")  # fmt: skip


def _s4() -> Fixture:
    f = _g1()
    f.layout.floor.keepouts.append(Keepout("Sprinkler SP1", rect(3900, 1100, 200, 200),
                                           "sprinkler", 2700, 2750))  # fmt: skip
    return Fixture("S4", "Sprinkler keep-out above a tray", "Clearance problem", f.layout,
                   f.a, f.b)  # fmt: skip


def _s5() -> Fixture:
    from .rules import Barrier

    f = _g1()
    wall = Barrier("Wall W1", ((4000, 0), (4000, 8000)), 2.0)
    return Fixture("S5", "Rated wall without a sleeve", "Firestop problem", f.layout, f.a, f.b,
                   rules={"barriers": (wall,)})  # fmt: skip


def _s6() -> Fixture:
    from .rules import Barrier

    f = _x3()
    wall = Barrier("Wall W1", ((4800, 1900), (4800, 2700)), 1.0, sleeves=((4800, 2335),))
    return Fixture("S6", "Two routes could share a penetration", "Fewer penetrations preferred",
                   f.layout, f.a, f.b, rules={"barriers": (wall,)})  # fmt: skip


def _s7() -> Fixture:
    from .rules import Plenum

    plenum = Plenum("Ceiling plenum", rect(2000, 0, 5000, 1200), 2200, 3600)
    return Fixture("S7", "Non-plenum cable through plenum", "Infeasible for that type",
                   _loop(), "rack:A01", "rack:A02",
                   rules={"plenums": (plenum,), "cable_listing": "cmr"})  # fmt: skip


def _s8() -> Fixture:
    lay = _room(30000)
    _cab(lay, "ER1", 1000, 1000)
    _cab(lay, "MDA", 21000, 1000)
    lay.pathways.append(_tray("Tray", ((500, 1200), (22000, 1200)), 2400))
    return Fixture("S8", "OSP cable 20 m inside", "Entrance length problem", lay, "rack:ER1",
                   "rack:MDA", rules={"cable_listing": "osp"})  # fmt: skip


def _requests(n: int, a: str, b: str, kind: str = "cat6a", prefix: str = "C") -> tuple:
    from ..cabling.cables import CableLine
    from .assign import Request

    return tuple(Request(f"{prefix}{k}", a, b, CableLine.of(kind, 1)) for k in range(1, n + 1))


def _baskets(south_small: bool) -> Layout:
    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "A02", 8000, 1000)
    n, s = 1535 - 800, 1535 + 1600
    small = {"product": "", "carrier": "basket", "width_mm": 152.4, "depth_mm": 50.8}
    lay.pathways += [_tray("West", ((1300, n), (1300, s)), 2400),
                     _tray("East", ((8300, n), (8300, s)), 2400),
                     _tray("North", ((1300, n), (8300, n)), 2400, **small),
                     _tray("South", ((1300, s), (8300, s)), 2400,
                           **(small if south_small else {}))]  # fmt: skip
    return lay


def _f1() -> Fixture:
    return Fixture("F1", "Parallel trays, first at its limit", "Spill to the second tray",
                   _baskets(False), "rack:A01", "rack:A02",
                   requests=_requests(90, "rack:A01", "rack:A02"),
                   options={"congestion_factor": 0})  # fmt: skip


def _f2() -> Fixture:
    f = _g1()
    w = f.layout.pathways[0]
    f.layout.pathways[0] = Way(w.name, w.points, width_mm=101.6, depth_mm=203.2,
                               elevation_mm=w.elevation_mm, carrier="basket")  # fmt: skip
    return Fixture("F2", "Fill under limit, stacking depth over", "Infeasible, depth named",
                   f.layout, f.a, f.b, requests=_requests(210, f.a, f.b),
                   options={"fill_limit_pct": 70})  # fmt: skip


def _f3() -> Fixture:
    from ..spaces.floor import Pathway

    lay = _room()
    _cab(lay, "A01", 1000, 1000)
    _cab(lay, "A02", 8000, 1000)
    lay.pathways += [_tray("Tray A", ((500, 1200), (3000, 1200)), 2400),
                     Pathway("C1", ((3000, 1200), (6000, 1200)), width_mm=35, depth_mm=35,
                             elevation_mm=2400, carrier="conduit"),
                     _tray("Tray B", ((6000, 1200), (9000, 1200)), 2400)]  # fmt: skip
    return Fixture("F3", "Six versus seven Cat 6A in one conduit", "Six fit; seven fail", lay,
                   "rack:A01", "rack:A02", requests=_requests(7, "rack:A01", "rack:A02"),
                   options={"conduits": {"C1": ("pvc80", 35)}})  # fmt: skip


def _f4() -> Fixture:
    f = _x3()
    return Fixture("F4", "200 cables through one corridor",
                   "Fill balanced within a stated spread", f.layout, f.a, f.b,
                   requests=_requests(200, f.a, f.b))  # fmt: skip


def _f5() -> Fixture:
    from .rules import Plenum

    plenum = Plenum("Ceiling plenum", rect(2000, 0, 5000, 1000), 2200, 3600)
    return Fixture("F5", "Nothing fits", "Infeasible with an irreducible conflicting rule set",
                   _baskets(True), "rack:A01", "rack:A02",
                   rules={"plenums": (plenum,), "cable_listing": "cmr"},
                   requests=_requests(90, "rack:A01", "rack:A02"),
                   options={"congestion_factor": 0})  # fmt: skip


# --- horizontal distribution (phase 3h) --------------------------------------------------------


def _office(width_mm: float = 30000, depth_mm: float = 12000, *rooms) -> Layout:
    from ..spaces.floor import Space

    spaces = [Space("telecommunications-room", n, rect(x, y, 3000, 3000)) for n, x, y in
              (rooms or (("TR-2", 0, 0),))]  # fmt: skip
    return Layout(Floor("Level 2", rect(0, 0, width_mm, depth_mm)), spaces=spaces)


def _outlet(tag: str, x: float, y: float, jacks: int = 2, served_from: str = "TR-2"):
    from ..cabling.horizontal import Jack, Outlet

    links = tuple(Jack(link=f"2TR.A01-35:{n:02d}") for n in range(1, jacks + 1))
    plate = "2-port-wall" if jacks <= 2 else "4-port-wall"
    return Outlet(tag, x, y, faceplate=plate, served_from=served_from, jacks=links)


def _zone(name: str = "Office ceiling", outline=None, **values):
    from .horizontal import CeilingZone

    return CeilingZone(name, outline or rect(0, 0, 30000, 12000), values)


def _hook(name: str, a, b, product: str = "generic:jhook-4"):
    from .horizontal import HookRun

    return HookRun(name, a, b, product)


def _h1_layout(width_mm: float = 30000, x_mm: float = 20000, *rooms) -> Layout:
    lay = _office(width_mm, 12000, *rooms)
    lay.pathways.append(Way("Tray", ((1500, 1500), (1500, 6000)), elevation_mm=2900))
    lay.outlets.append(_outlet("201-A", x_mm, 11900))
    return lay


def _h1() -> Fixture:
    return Fixture("H1", "One TO: tray, a J-hook run by its ends, a drop in a wall",
                   "Hooks within the spacing limit, one at each turn; length = runs + drop + "
                   "slack", _h1_layout(), "", "", zones=(_zone(),),
                   hook_runs=(_hook("JH-1", (1500, 6000), (20000, 6000)),))  # fmt: skip


def _h2() -> Fixture:
    lay = _h1_layout()
    lay.floor.keepouts.append(Keepout("Duct D-1", rect(9000, 4500, 1500, 3000), kind="duct",
                                      z_min_mm=2800, z_max_mm=3400))  # fmt: skip
    return Fixture("H2", "A duct between a J-hook run's start and end",
                   "Round it on the orthogonal grid; detour and extra hooks stated", lay, "", "",
                   zones=(_zone(),),
                   hook_runs=(_hook("JH-1", (1500, 6000), (20000, 6000)),))  # fmt: skip


def _h3() -> Fixture:
    lay = _office()
    lay.outlets.append(_outlet("201-A", 20000, 6000))
    zones = (_zone("West", rect(0, 0, 10000, 12000)),
             _zone("Lobby", rect(10000, 0, 2000, 12000), access="hard-lid"),
             _zone("East", rect(12000, 0, 18000, 12000)))  # fmt: skip
    return Fixture("H3", "A hard-lid ceiling across the shortest way",
                   "Routed round it, or refused if no other way; the access assumption named",
                   lay, "", "", zones=zones)  # fmt: skip


def _h4() -> Fixture:
    lay = _h1_layout(100000, 79400, ("TR-2", 0, 0), ("TR-3", 97000, 0))
    return Fixture("H4", "A TO 95 m from its TR by routed length",
                   "Link length violation by 5 m; nearest TR that serves it named", lay, "", "",
                   zones=(_zone(outline=rect(0, 0, 100000, 12000)),),
                   hook_runs=(_hook("JH-1", (1500, 6000), (79400, 6000)),))  # fmt: skip


def _h5_outlets(order: int = 1) -> list:
    tags = [(f"2-{c}{r}", 4000 + c * 4000, 2000 + r * 2400) for c in range(8) for r in range(6)]
    return [_outlet(t, x, y, served_from="") for t, x, y in tags[::order]]


def _h5(order: int = 1) -> Fixture:
    lay = _office(40000, 16000, ("TR-W", 0, 6000), ("TR-E", 37000, 6000))
    lay.outlets += _h5_outlets(order)
    return Fixture("H5", "48 TOs, two TRs, no served_by",
                   "Each TO to the TR with the shorter link; ties by id; the same split under "
                   "shuffled input", lay, "", "",
                   zones=(_zone(outline=rect(0, 0, 40000, 16000)),))  # fmt: skip


def _h7() -> Fixture:
    lay = _h1_layout()
    lay.outlets[:] = [_outlet(f"2-{k:02d}", 20000, 7000 + k * 600, jacks=4) for k in range(8)]
    return Fixture("H7", "More cables on a J-hook run than its hooks are rated for",
                   "A problem naming the cable count and the hooks' rating", lay, "", "",
                   zones=(_zone(),),
                   hook_runs=(_hook("JH-1", (1500, 6000), (20000, 6000),
                                    "generic:jhook-2"),))  # fmt: skip


def _h8(wall: bool = False) -> Fixture:
    lay = _h1_layout()
    box = rect(0, 5700, 30000, 600) if wall else rect(9000, 5700, 1200, 600)
    lay.floor.keepouts.append(Keepout("Light L-1", box, kind="lighting", z_min_mm=2600,
                                      z_max_mm=2743))  # fmt: skip
    return Fixture("H8", "A J-hook run passing close to a light fixture",
                   "Moved to keep the clearance, or a penalty and a report row", lay, "", "",
                   zones=(_zone(),),
                   hook_runs=(_hook("JH-1", (1500, 6000), (20000, 6000)),))  # fmt: skip


def _h11() -> Fixture:
    f = _h1()
    return Fixture("H11", "A route through an assumed plenum",
                   "Narrative lists every assumption it relies on, with its status; changing "
                   "one changes the stamp", f.layout, "", "", zones=f.zones,
                   hook_runs=f.hook_runs)  # fmt: skip


def _h13() -> Fixture:
    f = _h5(-1)
    return Fixture("H13", "Shuffled TOs and zones",
                   "Identical assignment, hook positions, lengths and stamp (as X1)", f.layout,
                   "", "", zones=f.zones)  # fmt: skip


def _rooms(lay: Layout, *rooms) -> Layout:
    from ..spaces.floor import Space

    for kind, name, outline in rooms:
        lay.spaces.append(Space(kind, name, outline))
    return lay


def _two_ways(south_mm: float = 7000) -> Layout:
    """FEED in the west room and CORE in the east one, each under two trays: the north tray
    detours through the north corridor, the south tray through the south corridor."""
    lay = _rooms(_room(12000, 8000), ("entrance-room", "West room", rect(0, 0, 3000, 8000)),
                 ("computer-room", "North corridor", rect(3000, 0, 6000, 4000)),
                 ("computer-room", "South corridor", rect(3000, 4000, 6000, 4000)),
                 ("mda", "East room", rect(9000, 0, 3000, 8000)))  # fmt: skip
    _cab(lay, "FEED", 1200, 3465)
    _cab(lay, "CORE", 10200, 3465)
    lay.pathways += [
        _tray("North", ((500, 3750), (4000, 3750), (4000, 1500), (8000, 1500), (8000, 3750),
                        (11500, 3750)), 2400),
        _tray("South", ((500, 4250), (4000, 4250), (4000, south_mm), (8000, south_mm),
                        (8000, 4250), (11500, 4250)), 2400),
    ]  # fmt: skip
    return lay


def _d1() -> Fixture:
    return Fixture("D1", "A and B feeds to one rack", "No shared tray, riser or room",
                   _two_ways(), "rack:FEED", "rack:CORE")  # fmt: skip


def _d2() -> Fixture:
    lay = _room(12000, 8000)
    _cab(lay, "FEED", 1200, 3465)
    _cab(lay, "CORE", 10200, 3465)
    lay.pathways += [
        _tray("Feed tray", ((500, 4000), (4000, 4000)), 2400),
        _tray("North", ((4000, 4000), (4000, 2000), (8000, 2000), (8000, 4000)), 2400),
        _tray("South", ((4000, 4000), (4000, 6500), (8000, 6500), (8000, 4000)), 2400),
        _tray("Core tray", ((8000, 4000), (11500, 4000)), 2400),
    ]
    return Fixture("D2", "Diversity impossible", "Best partial, shared elements named", lay,
                   "rack:FEED", "rack:CORE")  # fmt: skip


def _d3() -> Fixture:
    lay = _room(12000, 8000)
    _cab(lay, "SPINE", 1200, 3465)
    _cab(lay, "LEAF", 10200, 3465)
    lay.pathways += [_tray(f"Tray {k}", ((500, y), (11500, y)), 2400)
                     for k, y in ((1, 3650), (2, 4000), (3, 4350))]  # fmt: skip
    return Fixture("D3", "Spine-to-leaf links", "Spread across pathways", lay, "rack:SPINE",
                   "rack:LEAF")  # fmt: skip


def _d4() -> Fixture:
    return Fixture("D4", "Remove one tray", "Lost routes and reroutes", _two_ways(),
                   "rack:FEED", "rack:CORE")  # fmt: skip


_FIXTURES: dict[str, Callable[[], Fixture]] = {
    "G1": _g1, "G2": _g2, "G3": _g3, "G4": _g4, "G5": _g5, "G6": _g6, "G7": _g7, "G9": _g9,
    "G9b": _g9b, "B1": _b1, "F1": _f1, "F2": _f2, "F3": _f3, "F4": _f4, "F5": _f5,
    "S1": _s1, "S2": _s2, "S3": _s3, "S4": _s4, "S5": _s5, "S6": _s6, "S7": _s7,
    "S8": _s8, "X0": _x0, "X1": _x1, "X2": _x2, "X3": _x3, "M1": _m1, "M2": _m2,
    "H1": _h1, "H2": _h2, "H3": _h3,
    "H4": _h4, "H5": _h5, "H7": _h7, "H8": _h8, "H11": _h11, "H13": _h13,
    "D1": _d1, "D2": _d2, "D3": _d3, "D4": _d4,
}  # fmt: skip


def ids() -> tuple[str, ...]:
    """The ids of the fixtures built so far, in catalog order."""
    return tuple(_FIXTURES)


def fixture(id_: str) -> Fixture:
    """A fixture of the catalog by its id, built afresh.

    Parameters
    ----------
    id_
        Its catalog id, such as ``G1``.

    Returns
    -------
    Fixture
        The fixture.

    Raises
    ------
    ICTDesignError
        No fixture has that id.
    """
    try:
        return _FIXTURES[id_]()
    except KeyError:
        raise ICTDesignError(f"No routing fixture {id_!r}; there are {', '.join(ids())}.") from None


__all__ = ["Fixture", "fixture", "hall", "ids", "turned"]
