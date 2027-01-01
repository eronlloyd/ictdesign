"""Wi-Fi access points over a hall: as few as give the open floor the signal asked for (#1155).

``WirelessNeeds`` says how strong the signal has to be and where, and is the ``[wireless]`` table of
a hall's file. ``place_access_points`` tries the places where one can hang
(``planning.floor.hang``), predicts the signal from each (``network.wireless.coverage``) and picks
them one at a time:

>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> room = Layout(Floor("Hall", rect(0, 0, 24000, 12000), ceiling_mm=4000))
>>> found = place_access_points(room, WirelessNeeds())
>>> [a.name for a in found.points], found.covered_pct, found.problems
(['AP-01'], 100.0, ())

The signal loses ``row_loss_db`` in every row of cabinets it crosses and ``containment_loss_db`` in
every wall or door of a closed aisle, wherever it goes through them on the plan. Both are guesses
until a survey of a hall like it, and the prediction has no reflections, no people and no
neighbors, so it is a first count and not a design to buy from. It says nothing of how many devices
one access point can serve.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from ...copper.poe import pse_type
from ...draw import Circle, Drawing, Group, Meta, Rect, Style, Text
from ...network.wireless.bands import band
from ...network.wireless.coverage import Cell, Source, predict
from ...network.wireless.materials import Wall
from ...network.wireless.placement import PlacedAntenna
from ...network.wireless.propagation import PathModel
from ...network.wireless.wifi import (
    AccessPoint,
    AccessPointType,
    ChannelPlan,
    access_point_type,
    assign_channels,
)
from ...precision import EPS, fmt
from ...problems import Problem
from ...spaces.containment import closures
from ...spaces.floor import Layout
from .hang import (
    Body,
    Overhead,
    Spot,
    blocked_place,
    cable_problems,
    check_drops,
    hung_key,
    nearest_rack,
    open_points,
    stations,
)
from .rules import RuleError
from .walks import _merged, _whole

__all__ = ["HungAccessPoint", "WirelessNeeds", "WirelessPlan", "add_access_points",
           "check_access_points", "place_access_points"]  # fmt: skip

CELL_MM = 1000.0  # how fine the floor is looked at
_PERSON_M = 1.0  # how high a laptop or a handheld is
LAYER = "wireless"


@dataclass(frozen=True, slots=True)
class WirelessNeeds:
    """What the access points must do: at least ``signal_dbm`` in ``band`` over ``covered_pct`` of
    the open floor. ``type`` is a type of ``data/access_points.toml``, hung with its underside at
    ``height_mm``, ``size_mm`` square and ``weight_kg`` with its bracket. ``to`` names the racks its
    cable may go to, ``*`` standing for any letters, no farther than ``cable_m`` along the trays,
    and ``pse`` the type of switch port that powers it (``planning.floor.device_power``)."""

    type: str = "wifi6e-tri-band"
    band: str = "5 GHz"
    signal_dbm: float = -67.0
    covered_pct: float = 95.0
    height_mm: float = 2600.0
    row_loss_db: float = 10.0
    containment_loss_db: float = 3.0
    channel_mhz: int = 20
    size_mm: float = 250.0
    weight_kg: float = 3.0
    to: tuple[str, ...] = ()
    cable_m: float = 90.0
    anchor: str = ""
    pse: str = "Type 3"

    def __post_init__(self) -> None:
        pse_type(self.pse)
        if not 0 < self.covered_pct <= 100:
            raise RuleError("wireless: covered_pct is over 0 and up to 100.")
        if min(self.row_loss_db, self.containment_loss_db) < 0:
            raise RuleError("wireless: a loss is 0 or more.")
        if not any(r.band == band(self.band).slug for r in self.ap_type.radios):
            raise RuleError(f"wireless: {self.type} has no {self.band} radio.")

    @property
    def ap_type(self) -> AccessPointType:
        """The access point's type."""
        return access_point_type(self.type)

    def body(self) -> Body:
        """What hangs."""
        return Body("access point", self.size_mm, self.size_mm, 60.0, self.weight_kg)


@dataclass(frozen=True, slots=True)
class HungAccessPoint:
    """An access point in its place, its ``channel``, and the ``rack`` its cable goes to,
    ``cable_m`` away."""

    name: str
    spot: Spot
    channel: int
    rack: str = ""
    cable_m: float = 0.0


@dataclass(frozen=True, slots=True)
class WirelessPlan:
    """The access ``points`` over a hall, the share of the open floor with the signal asked for, the
    signal in each cell of it (``cells``) and the ``problems``. ``layout`` is the hall with them
    among its devices, and ``channels`` their first channel plan."""

    layout: Layout
    needs: WirelessNeeds
    points: tuple[HungAccessPoint, ...]
    covered_pct: float
    cells: tuple[Cell, ...]
    channels: ChannelPlan | None
    problems: tuple[Problem, ...]


def _in_the_way(layout: Layout, needs: WirelessNeeds) -> list[Wall]:
    """Each row of cabinets as a wall down its middle, and the walls and doors of closed aisles."""
    out = []
    if needs.row_loss_db:
        for a, b, c, d in _merged(_whole(r.box_mm) for r in layout.racks):
            along = ((a, (b + d) / 2), (c, (b + d) / 2))
            if c - a < d - b:
                along = (((a + c) / 2, b), ((a + c) / 2, d))
            out.append(Wall(*along, loss_db=needs.row_loss_db, name="cabinets"))
    if needs.containment_loss_db:
        for shut in closures(layout):
            if shut.containment.doors:
                out += [Wall(a, b, loss_db=needs.containment_loss_db, name=shut.label)
                        for a, b, _ in shut.ends()]  # fmt: skip
            out += [Wall(p.start, p.end, loss_db=needs.containment_loss_db, name=shut.label)
                    for p in shut.blanks]  # fmt: skip
    return out


def place_access_points(layout: Layout, needs: WirelessNeeds | None = None) -> WirelessPlan:
    """The access points that give the floor its signal, picked one at a time by how much floor each
    adds; any that the others made needless is taken away.

    Parameters
    ----------
    layout
        The hall as it is to be built: its aisles closed and its racking up. Devices it has already,
        such as cameras, are kept clear of.
    needs
        What the access points must do; the usual when left out.

    Returns
    -------
    WirelessPlan
        The access points, with a problem for a floor covered less than asked, for a cable too long
        and for a support over its rating.
    """
    needs = needs or WirelessNeeds()
    over, body, hear = Overhead(layout), needs.body(), _hearing(layout, needs)
    over.keep_clear_of_devices()
    tries: list[_Try] = []
    seen = set()
    for at in stations(layout):
        spot = over.near(body, at, over.under_roof(body, at, needs.height_mm))
        if spot is None or spot in seen:
            continue
        seen.add(spot)
        tries.append(hear(spot))

    picked, covered = _pick(tries, needs.covered_pct, over, body)
    return _judged(layout, needs, [(f"AP-{n:02d}", t) for n, t in enumerate(picked, 1)], covered,
                   [])  # fmt: skip


def check_access_points(layout: Layout, needs: WirelessNeeds,
                        points: Sequence[HungAccessPoint]) -> WirelessPlan:  # fmt: skip
    """What access points do from where they hang already, such as after the layout under them
    changed.

    Parameters
    ----------
    layout
        The hall, without the access points.
    needs
        What they must do.
    points
        The access points. None is moved, added or taken away; their cables and channels are found
        again.

    Returns
    -------
    WirelessPlan
        The access points, with the problems ``place_access_points`` gives, and one for each with
        something in its place.
    """
    over, body, hear = Overhead(layout), needs.body(), _hearing(layout, needs)
    over.keep_clear_of_devices()
    problems, named = list[Problem](), list[tuple[str, _Try]]()
    for p in points:
        if why := over.why_not(body, p.spot.at, p.spot.z_mm):
            problems.append(blocked_place(p.name, why))
        over.hang(body, p.spot)
        named.append((p.name, hear(p.spot)))
    have = 0
    for _, t in named:
        have |= t[2]
    count = len(named[0][1][1]) if named else 0
    covered = math.floor(1000 * have.bit_count() / count) / 10 if count else 0.0
    return _judged(layout, needs, named, covered, problems)


def _hearing(layout: Layout, needs: WirelessNeeds) -> Callable[[Spot], _Try]:
    """What the open floor hears of an access point at a place."""
    kind, b = needs.ap_type, band(needs.band)
    mhz = (b.low_mhz + b.high_mhz) / 2
    radio = next(r for r in kind.radios if r.band == b.slug)
    walls, model = _in_the_way(layout, needs), PathModel("multi-wall")
    floor = {(math.floor(x / CELL_MM), math.floor(y / CELL_MM))
             for x, y in open_points(layout, CELL_MM / 2)}  # fmt: skip

    def hear(spot: Spot) -> _Try:
        placed = PlacedAntenna("AP", *spot.at, height_m=spot.z_mm / 1000)
        cells = tuple(c for c in predict(
            [Source("AP", radio.antenna(kind.mounting), placed, radio.tx_dbm)], mhz=mhz,
            outline=layout.floor.outline, walls=walls, model=model, cell_mm=CELL_MM,
            rx_height_m=_PERSON_M)
            if (math.floor(c.x_mm / CELL_MM), math.floor(c.y_mm / CELL_MM)) in floor)  # fmt: skip
        return spot, cells, sum(1 << n for n, c in enumerate(cells) if c.dbm >= needs.signal_dbm)

    return hear


def _judged(layout: Layout, needs: WirelessNeeds, named: Sequence[tuple[str, _Try]],
            covered: float, problems: list[Problem]) -> WirelessPlan:  # fmt: skip
    """The plan for named access points in their places."""
    body = needs.body()
    if covered < needs.covered_pct:
        problems.append(Problem(
            "wifi-gap", f"{covered:g} % of the open floor has {needs.signal_dbm:g} dBm or more at "
            f"{needs.band}; {needs.covered_pct:g} % is asked for.", (needs.band,)))  # fmt: skip
    out = replace(layout, devices=[*layout.devices, *(
        AccessPoint(name, *spot.at, type=needs.type, height_mm=spot.z_mm)
        for name, (spot, _, _) in named)])  # fmt: skip
    channels = assign_channels(out, needs.band, needs.channel_mhz) if named else None
    points = []
    for name, (spot, _, _) in named:
        rack, long = nearest_rack(layout, needs.to, spot)
        number = channels.channels[name].number if channels else 0
        points.append(HungAccessPoint(name, spot, number, rack, long))
        problems += cable_problems("wifi-cable", name, needs.to, rack, long, needs.cable_m)
    problems += check_drops([(p.name, body, p.spot) for p in points], anchor=needs.anchor,
                            above=layout.floor.structure.above)  # fmt: skip
    heard = [[replace(c, server=name) for c in cells] for name, (_, cells, _) in named]
    best = tuple(max(same, key=lambda c: c.dbm) for same in zip(*heard, strict=True))
    return WirelessPlan(out, needs, tuple(points), covered, best, channels, tuple(problems))


_Try = tuple[Spot, tuple[Cell, ...], int]


def _pick(tries: list[_Try], asked_pct: float, over: Overhead,
          body: Body) -> tuple[list[_Try], float]:  # fmt: skip
    count = len(tries[0][1]) if tries else 0
    enough = math.ceil(count * asked_pct / 100 - EPS)
    left, picked, have = list(tries), list[_Try](), 0
    while left and have.bit_count() < enough:
        # The most new floor; then, of those as good, the strongest signal over all of it.
        best = max(left, key=lambda t: ((t[2] & ~have).bit_count(), sum(c.dbm for c in t[1])))
        if not best[2] & ~have:
            break
        left.remove(best)
        if over.why_not(body, best[0].at, best[0].z_mm):
            continue
        over.hang(body, best[0])
        picked.append(best)
        have |= best[2]
    for t in list(picked):
        rest = 0
        for other in picked:
            rest |= other[2] if other is not t else 0
        if rest.bit_count() >= min(enough, have.bit_count()) and len(picked) > 1:
            picked.remove(t)
            have = rest
    covered = math.floor(1000 * have.bit_count() / count) / 10 if count else 0.0
    return sorted(picked, key=lambda t: (t[0].at[1], t[0].at[0])), covered


def add_access_points(d: Drawing, plan: WirelessPlan, *, signal: bool = True) -> Drawing:
    """Draw the access points on a hall's plan, with how strong the signal is over the floor.

    Parameters
    ----------
    d
        The plan, as ``spaces.floor.floor_plan`` draws it.
    plan
        The access points.
    signal
        Whether to shade the floor by its signal, red where it is too weak.

    Returns
    -------
    Drawing
        The same drawing.
    """
    asked = plan.needs.signal_dbm
    d.styles["wifi-signal"] = Style(opacity=0.35)
    for c in plan.cells if signal else ():
        color = "#b91c1c" if c.dbm < asked else "#0f766e" if c.dbm >= asked + 12 else "#5eead4"
        half = CELL_MM / 2
        d.add(Rect(c.x_mm - half, c.y_mm - half, CELL_MM, CELL_MM, fill=color, stroke=None,
                   style="wifi-signal", layer="coverage",
                   title=f"{fmt(c.dbm, 'dbm', places=0)} from {c.server}"))  # fmt: skip
    for p in plan.points:
        x, y = p.spot.at
        d.add(Group((*(Circle(x, y, r, fill=None, stroke="#0f766e", width=45, layer=LAYER)
                       for r in (260, 420)),
                     Circle(x, y, 130, fill="#0f766e", stroke=None, layer=LAYER)),
                    title=p.name, meta=Meta.of(hung_key("access-point", p.name), "access-point")),
              Text(x, y + 760, f"{p.name} ch {p.channel}", 260, color="#0f766e", halo="#ffffff",
                   layer=LAYER))  # fmt: skip
    return d
