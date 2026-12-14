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

from collections.abc import Callable
from dataclasses import dataclass, field

from ..errors import ICTDesignError
from ..spaces.floor import Floor, Keepout, Layout, PlacedRack, rect
from ..spaces.floor import Pathway as Way
from ..spaces.racks import Rack, rack_type

CABINET = "generic-cabinet-42u-600x1070"
LADDER = "generic:ladder-12x4"
LIP_TO_CENTER_MM = 304.8 / 2 + 100  # a 12 in tray's half width and its waterfall's lip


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

    def make_rules(self, **kw):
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
    ya, yb = 2070 - LIP_TO_CENTER_MM, 6000 + LIP_TO_CENTER_MM  # lips at the cabinet fronts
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
    return Fixture("F5", "Nothing fits", "Infeasible with the smallest conflicting rule set",
                   _baskets(True), "rack:A01", "rack:A02",
                   rules={"plenums": (plenum,), "cable_listing": "cmr"},
                   requests=_requests(90, "rack:A01", "rack:A02"),
                   options={"congestion_factor": 0})  # fmt: skip


_FIXTURES: dict[str, Callable[[], Fixture]] = {
    "G1": _g1, "G2": _g2, "G3": _g3, "G4": _g4, "G5": _g5, "G6": _g6, "G7": _g7, "G9": _g9,
    "G9b": _g9b, "B1": _b1, "F1": _f1, "F2": _f2, "F3": _f3, "F4": _f4, "F5": _f5,
    "S1": _s1, "S2": _s2, "S3": _s3, "S4": _s4, "S5": _s5, "S6": _s6, "S7": _s7,
    "S8": _s8, "X0": _x0, "X1": _x1, "X2": _x2, "X3": _x3,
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


__all__ = ["Fixture", "fixture", "ids"]
