"""A hall of fitted racks: whole racks placed on a floor as one product each, then counted and
summed for the building's trades (#1041).

``FittedRack.as_rack`` gives a rack to place like any other, and its rack type's slug says which
product it is. ``fitted_hall`` finds them on a layout again and sums what they draw, give off and
have to be connected to:

>>> from ictdesign.spaces.fitted_racks import fitted_rack
>>> from ictdesign.spaces.floor import Floor, Layout, RackGroup, rect
>>> mgx = fitted_rack("mgx-1.2-example")
>>> room = Layout(Floor("Hall 1", rect(0, 0, 9000, 6000), ceiling_mm=4500))
>>> for row, y in (("A", 1000), ("B", 3800)):
...     _ = room.row([mgx.as_rack(f"{row}{i:02}") for i in range(1, 9)], (1800, y),
...                  group=RackGroup(row.lower(), f"Row {row}"))
>>> hall = fitted_hall(room, rise_c=18)
>>> for d in (*hall.by_row(), hall.total()):
...     print(d.name, d.racks, d.it_kw, d.liquid_kw, d.air_kw, d.flow_lpm)
Row A 8 3925.8 3336.8 588.8 2747.2
Row B 8 3925.8 3336.8 588.8 2747.2
Hall 1 16 7851.5 6673.6 1177.6 5494.4

``connections`` is the schedule for the trades: what has to be brought to each kind of rack, and how
many of it the hall takes. What the rack's own busbar and manifolds feed is inside it and left out:

>>> for c in hall.connections():
...     print(c.trade, c.each, c.total, c.what)
cooling 2 32 Coolant hose to the rack's manifold

What no document gives is left out of every sum, and ``check`` says so:

>>> print(*(p.message for p in hall.check() if p.kind == "inlet"))
MGX 1.2 example rack, 490 kW (16 racks): no power inlet is given for Power shelf, 1 RU, for an \
MGX rack, so the electrical schedule leaves it out.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any, Literal

from ..parts.assembly import Occurrence
from ..parts.assembly import bom as _bom
from ..problems import Problem
from ..spaces.cooling import CoolingError
from ..spaces.fitted_racks import FittedRack, fitted_racks
from ..spaces.rack_cabling import uplinks
from ..spaces.rack_cooling import RackLoop, cdus_needed, rack_loop
from .power_cooling import RackLoad
from .reference import PlanningError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw.sheets import Table
    from ..spaces.floor import Layout, PlacedRack
    from ..spaces.rack_equipment import Equipment

__all__ = ["Demand", "FittedHall", "HallConnection", "fitted_hall"]

Trade = Literal["electrical", "cooling", "telecom"]
TRADES: tuple[Trade, ...] = ("electrical", "cooling", "telecom")
_INLETS = {"ac-power": "ac", "hvdc-power": "dc"}


@dataclass(frozen=True, slots=True)
class Demand:
    """What some racks take together: a row, a room, a kind of rack or the hall. ``liquid_kw`` is
    the heat the coolant takes and ``air_kw`` what is left to the room, ``flow_lpm`` the coolant
    at the hall's rise, ``supply_kw`` what the racks' own power shelves deliver, and
    ``weight_kg`` the equipment's known weight."""

    name: str
    racks: int
    it_kw: float
    supply_kw: float
    liquid_kw: float
    air_kw: float
    flow_lpm: float
    weight_kg: float


@dataclass(frozen=True, slots=True)
class HallConnection:
    """One thing to bring to every rack of a product: ``each`` of it to a rack and ``total`` to
    the ``racks`` of the hall. ``trade`` is ``electrical``, ``cooling`` or ``telecom``, and
    ``spec`` the power, the coupling or where the cable goes."""

    trade: Trade
    rack: str
    what: str
    spec: str
    each: int
    racks: int

    @property
    def total(self) -> int:
        """How many the hall takes."""
        return self.each * self.racks


@dataclass(frozen=True, slots=True)
class FittedHall:
    """The fitted racks of a layout: each ``placed`` rack with its product, in the layout's
    order, and the coolant loop of each liquid cooled product (``loops``). ``others`` are the racks
    that are no product of the catalog, and ``dry`` the products whose loop can't be worked out,
    with the reason."""

    layout: Layout
    placed: tuple[tuple[PlacedRack, FittedRack], ...]
    loops: Mapping[str, RackLoop]
    others: tuple[PlacedRack, ...] = ()
    dry: Mapping[str, str] | None = None

    def products(self) -> dict[str, int]:
        """How many of each fitted rack there are, by slug."""
        return dict(Counter(f.slug for _, f in self.placed))

    def _kinds(self) -> list[tuple[FittedRack, int]]:
        kinds = {f.slug: f for _, f in self.placed}
        return [(kinds[slug], n) for slug, n in self.products().items()]

    def _demand(self, name: str, racks: Iterable[FittedRack]) -> Demand:
        counts: Counter[str] = Counter()
        kinds = {}
        for f in racks:
            counts[f.slug] += 1
            kinds[f.slug] = f
        it = supply = liquid = air = flow = weight = 0.0
        for slug, n in counts.items():
            f, loop = kinds[slug], self.loops.get(slug)
            kw = f.load_w() / 1000
            it += n * kw
            supply += n * f.supply_w() / 1000
            liquid += n * (loop.liquid_kw if loop else 0)
            air += n * (loop.air_kw if loop else kw)
            flow += n * (loop.flow_lpm if loop else 0)
            weight += n * f.gear_kg()
        return Demand(name, counts.total(), *(round(v, 1) for v in
                                              (it, supply, liquid, air, flow, weight)))  # fmt: skip

    def _by(self, name: Callable[[PlacedRack, FittedRack], str]) -> list[Demand]:
        groups: dict[str, list[FittedRack]] = {}
        for p, f in self.placed:
            groups.setdefault(name(p, f), []).append(f)
        return [self._demand(k, racks) for k, racks in groups.items()]

    def total(self) -> Demand:
        """What all the fitted racks take, under the floor's name."""
        return self._demand(self.layout.floor.name, (f for _, f in self.placed))

    def by_row(self) -> list[Demand]:
        """What each row takes, by the name of its rack group; racks of none are ``No row``."""
        return self._by(lambda p, f: p.group.name if p.group else "No row")

    def by_space(self) -> list[Demand]:
        """What each space takes; racks of none are ``No space``."""
        return self._by(lambda p, f: p.space.name if p.space else "No space")

    def by_product(self) -> list[Demand]:
        """What the racks of each product take."""
        return self._by(lambda p, f: f.name)

    def connections(self) -> list[HallConnection]:
        """What has to be brought to the racks, trade by trade: power inlets, coolant hoses or
        couplings, and the cables that leave each rack."""
        out = []
        for f, racks in self._kinds():
            for trade, what, spec, each in _outside(f):
                out.append(HallConnection(trade, f.name, what, spec, each, racks))
        return sorted(out, key=lambda c: TRADES.index(c.trade))

    def rack_loads(self) -> list[RackLoad]:
        """What each rack draws, by its name, for ``planning.power_cooling.power_and_cooling``,
        which places the cooling units and busways."""
        out = []
        for p, f in self.placed:
            if not p.rack.name:
                raise PlanningError(f"Name every rack: a {f.name} has no name to give its load to.")
            kw, loop = f.load_w() / 1000, self.loops.get(f.slug)
            out.append(RackLoad(p.rack.name, kw, loop.liquid_kw / loop.heat_kw if loop else 0.0,
                                source=f.source, assumed=False))  # fmt: skip
        return out

    def cdus(self, cdu: str = "cdu-2mw", *, spare: int = 0) -> int:
        """The coolant distribution units the hall's liquid cooled racks need on one loop
        (``rack_cooling.cdus_needed``); 0 when no rack is liquid cooled.

        Parameters
        ----------
        cdu
            The unit, a slug of ``rack_equipment``.
        spare
            Units beyond the need: 1 for N + 1.

        Returns
        -------
        int
            The units.
        """
        loops = [self.loops[f.slug] for _, f in self.placed if f.slug in self.loops]
        return cdus_needed(loops, cdu, spare=spare) if loops else 0

    def bom(self) -> list[tuple[Any, ...]]:
        """One bill of materials for all the racks, as ``parts.assembly.bom`` gives it."""
        return _bom([Occurrence(f"rack:{f.slug}", f.assembly_type(), quantity=n)
                     for f, n in self._kinds()])  # fmt: skip

    def check(self) -> list[Problem]:
        """What is wrong with the racks and their coolant loops, each product once with how many
        of it stand in the hall, and what the sums leave out. ``Layout.check`` has what is wrong
        with the floor."""
        out = []
        for f, n in self._kinds():
            who = f"{f.name} ({n} rack{'s' if n != 1 else ''})"
            loop = self.loops.get(f.slug)
            out += [replace(p, message=f"{who}: {p.message}", refs=(f.slug,))
                    for p in (*f.check(), *(loop.check() if loop else ()))]  # fmt: skip
            if why := (self.dry or {}).get(f.slug):
                out.append(Problem("cooling", f"{who}: {why} All its heat counts as the room's.",
                                   (f.slug,), "warning"))  # fmt: skip
            if fed := _without_inlet(f):
                out.append(Problem("inlet", f"{who}: no power inlet is given for "
                                   f"{'; '.join(fed)}, so the electrical schedule leaves it out.",
                                   (f.slug,), "warning"))  # fmt: skip
        if self.others:
            names = [p.rack.label for p in self.others]
            first = ", ".join(names[:3]) + (" and others" if len(names) > 3 else "")
            out.append(Problem("catalog", f"{len(names)} of {len(self.layout.racks)} racks are "
                               f"no fitted rack and aren't counted: {first}.", (),
                               "warning"))  # fmt: skip
        return out

    def schedule(self, *, title: str = "Rack connections", size_mm: float = 2.0) -> Table:
        """``connections`` as a schedule for a sheet, a heading over each trade.

        Parameters
        ----------
        title
            The table's title.
        size_mm
            The text height.

        Returns
        -------
        Table
            The schedule. ``Table.csv`` writes it for a spreadsheet.
        """
        from ..draw.sheets import Column, Heading, Table

        rows: list[Heading | tuple[str, ...]] = []
        found = self.connections()
        for trade in TRADES:
            mine = [c for c in found if c.trade == trade]
            if mine:
                rows.append(Heading(trade.capitalize()))
            rows += [(c.rack, c.what, c.spec, str(c.each), str(c.racks), str(c.total))
                     for c in mine]  # fmt: skip
        columns = [Column("Rack", 52), Column("Connection", 76), Column("Specification", 72),
                   Column("Each", 12, "end"), Column("Racks", 14, "end"),
                   Column("Total", 14, "end")]  # fmt: skip
        notes = [p.message for p in self.check() if p.kind in ("inlet", "cooling", "catalog")]
        return Table(title, columns, rows, size_mm, notes)


def _wet(f: FittedRack) -> bool:
    return any(c.kind == "liquid" for p in f.placed for c in p.item.connections)


def _without_inlet(f: FittedRack) -> list[str]:
    """The parts that take the building's power and don't say by what: power shelves, and every
    part of a rack with no busbar that draws power."""
    bar = "busbar" in f.product.options
    found: dict[str, None] = {}
    for p in f.placed:
        takes = p.item.kind == "power-shelf" or (not bar and p.draws_w)
        if takes and not any(c.kind in _INLETS for c in p.item.connections):
            found[p.item.name] = None
    return list(found)


def _power(e: Equipment, kind: str) -> str:
    spec = next((s for s in e.power_in or () if s.supply == _INLETS[kind]), None)
    return spec.text() if spec else ""


def _outside(f: FittedRack) -> list[tuple[Trade, str, str, int]]:
    """What one rack is connected to outside it: trade, what, its specification and how many."""
    found: Counter[tuple[Trade, str, str]] = Counter()
    manifolds = f.product.options.get("manifold", 0)
    for p in f.placed:
        for c in p.item.connections:
            if c.kind in _INLETS:
                found["electrical", f"{p.item.name}: power inlet", _power(p.item, c.kind)] += (
                    c.quantity
                )
            elif c.kind == "liquid" and not manifolds:
                found["cooling", f"{p.item.name}: coolant coupling", "supply or return"] += (
                    c.quantity
                )
    if manifolds and _wet(f):
        found["cooling", "Coolant hose to the rack's manifold", "supply or return"] = manifolds
    for k in uplinks(f):
        found["telecom", k.assembly.name, f"to {k.to}" if k.to else "leaves the rack"] += 1
    return [(*what, n) for what, n in found.items()]


def fitted_hall(layout: Layout, catalog: Mapping[str, FittedRack] | None = None, *,
                rise_c: float = 10.0, supply_c: float | None = None,
                liquid_fraction: Mapping[str, float] | None = None) -> FittedHall:  # fmt: skip
    """The fitted racks on a layout, with the coolant loop of each kind worked out once.

    Parameters
    ----------
    layout
        The floor, with racks from ``FittedRack.as_rack``. One that was saved and read back works
        too: a rack is found by the slug of its rack type.
    catalog
        Your own fitted racks by slug. They come before those of ``data/fitted_racks.toml``.
    rise_c
        How much warmer the coolant returns than it is supplied.
    supply_c
        The temperature of the supply, to check the return.
    liquid_fraction
        The share of a rack's heat the coolant takes, by slug: its frame's specification by
        default.

    Returns
    -------
    FittedHall
        The racks, to count, sum and check.

    Raises
    ------
    PlanningError
        A rack of ``catalog`` is under another slug than its own.
    """
    for slug, f in (catalog or {}).items():
        if slug != f.slug:
            raise PlanningError(f"{f.name} has the slug “{f.slug}”, not “{slug}”.")
    known = {**fitted_racks(), **(catalog or {})}
    placed, others = [], []
    for p in layout.racks:
        found = known.get(p.rack.rack_type.slug)
        if found:
            placed.append((p, found))
        else:
            others.append(p)
    loops: dict[str, RackLoop] = {}
    dry: dict[str, str] = {}
    for f in {f.slug: f for _, f in placed}.values():
        if not _wet(f):
            continue
        share = (liquid_fraction or {}).get(f.slug)
        try:
            loops[f.slug] = rack_loop(f, rise_c=rise_c, supply_c=supply_c, liquid_fraction=share)
        except CoolingError as e:
            dry[f.slug] = str(e)
    return FittedHall(layout, tuple(placed), loops, tuple(others), dry)
