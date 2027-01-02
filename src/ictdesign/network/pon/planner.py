"""How to split a serving area: from the premises (or desks) it holds to the split ratio, the
splitters and the OLT ports it needs, with how full they run.

A serving area is planned from four numbers:

* ``units``, the premises passed (or, for a passive optical LAN, the desks and outlets);
* the **take rate**, the share of them that subscribe, and the **growth** expected on top;
* the **spare** outputs to leave, as a share of the units, for moves and repairs;
* the **distance** to the farthest unit, which caps the split the class's budget allows.

Every unit passed gets a splitter output, plus the spares, so the outputs needed are the
units and the spares. Each split ratio on offer (1:8 to 1:64 by default) then needs that many
outputs' worth of splitters; each splitter takes one OLT port once it serves anyone, so the
ports run from as few as the subscribers fill to one per splitter. The **fill** is the
subscribers over the outputs built. A ratio *fits* when a balanced 1:n at the area's distance
closes the class's budget in both directions (``ont_budgets``, the worst case) and its reach
(``port_reach``). Of the ratios that fit, the planner picks the largest that also keeps the 3 dB
cable margin (or, where none does, the largest that fits), since a larger ratio needs fewer
ports, unless a ``split`` is given. Splits in cascade lose the same as one of their product, so
the ratio stands for a cascade too.

>>> from ictdesign.network.pon import plan_area
>>> p = plan_area("Elm", 180, distance_m=8000, take_rate_pct=40, growth_pct=10)
>>> p.subscribers, p.outputs_needed, p.chosen.split
(80, 198, 32)
>>> c = p.chosen
>>> c.splitters, c.olt_ports, round(c.fill_pct, 1)
(7, (3, 7), 35.7)
>>> [(o.split, o.fits, o.keeps_margin) for o in p.options]
[(8, True, True), (16, True, True), (32, True, True), (64, True, False)]
>>> round(p.options[-1].margin_db, 2)
1.5
>>> far = plan_area("Oak", 60, distance_m=15000)
>>> far.options[-1].why
'Over the power budget: the path can lose 29.3 dB, over the class maximum of 28 dB.'
"""

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from ...precision import EPS, at_least, fmt, within
from .budget import ont_budgets
from .classes import PathClass, PonError, path_class
from .reach import port_reach
from .tree import gpon

DEFAULT_SPLITS = (8, 16, 32, 64)
UNITS = ("premises", "desks")


@dataclass(frozen=True, slots=True)
class SplitOption:
    """One split ratio for an area: whether it fits the class at the area's distance, and the
    splitters, OLT ports and fill it gives."""

    split: int
    fits: bool
    why: str  # what stops it fitting, or ""
    needs_attenuator: bool  # the nearest unit would lose less than the class minimum
    margin_db: float  # the worst budget margin at the area's distance (negative: over)
    splitters: int
    olt_ports: tuple[int, int]  # (fewest, most): filled in order, or one per splitter
    fill_pct: float  # subscribers over outputs built
    keeps_margin: bool = True  # fits, and still has the cable margin to spare


@dataclass(frozen=True, slots=True)
class AreaPlan:
    """A serving area's demand, every split ratio considered, and the one chosen."""

    name: str
    unit: str
    units: int
    subscribers: int
    spares: int
    outputs_needed: int
    pon_class: PathClass
    options: tuple[SplitOption, ...]
    chosen: SplitOption | None

    @property
    def problems(self) -> tuple[str, ...]:
        if self.chosen is None:
            return (f"No split ratio fits {self.name}: "
                    + "; ".join(f"1:{o.split}: {o.why}" for o in self.options),)  # fmt: skip
        if not self.chosen.fits:
            return (f"1:{self.chosen.split} does not fit {self.name}: {self.chosen.why}",)
        return ()

    @property
    def passes(self) -> bool:
        return not self.problems


def plan_area(name: str, units: int, *, distance_m: float, take_rate_pct: float = 100.0,
              growth_pct: float = 0.0, spare_pct: float = 10.0,
              pon_class: str = "gpon-b-plus", splits: Sequence[int] = DEFAULT_SPLITS,
              split: int | None = None, unit: str = "premises",
              drop_m: float = 50.0) -> AreaPlan:  # fmt: skip
    """Plan the split of one serving area of ``units`` premises (or desks, with ``unit``),
    the farthest ``distance_m`` of fiber from the OLT (its last ``drop_m`` the drop).
    Subscribers are the units times the take rate, plus the growth, rounded up; outputs
    needed are the units plus ``spare_pct`` of them. Each of ``splits`` is weighed against
    ``pon_class``; ``split`` fixes the choice."""
    cls = path_class(pon_class)
    if unit not in UNITS:
        raise PonError(f"“{unit}” is not a unit (use {', '.join(UNITS)}).")
    if not isinstance(units, int) or units < 1:
        raise PonError(f"A serving area has at least one {unit[:-1]}, not {units!r}.")
    for what, value, high in (("take rate", take_rate_pct, 100), ("growth", growth_pct, 1000),
                              ("spare", spare_pct, 100)):  # fmt: skip
        if not 0 <= value <= high:
            raise PonError(f"A {what} of {value:g} % is out of range (0 to {high} %).")
    if not 0 < distance_m <= 100_000 or not 0 <= drop_m <= distance_m:
        raise PonError("Give the distance to the farthest unit (up to 100 km), with the "
                       "drop no longer than it.")  # fmt: skip
    if split is not None and split not in splits:
        splits = (*splits, split)
    subscribers = math.ceil(units * take_rate_pct / 100 * (1 + growth_pct / 100) - EPS)
    subscribers = min(subscribers, units)  # growth past every unit passed adds no outputs
    spares = math.ceil(units * spare_pct / 100 - EPS)
    outputs = units + spares
    options = tuple(_option(n, cls, distance_m, drop_m, subscribers, outputs)
                    for n in sorted(set(splits)))  # fmt: skip
    chosen: SplitOption | None
    if split is not None:
        chosen = next(o for o in options if o.split == split)
    else:
        chosen = max(
            (o for o in options if o.fits), key=lambda o: (o.keeps_margin, o.split), default=None
        )
    return AreaPlan(name, unit, units, subscribers, spares, outputs, cls, options, chosen)


def _option(n: int, cls: PathClass, distance_m: float, drop_m: float, subscribers: int,
            outputs: int) -> SplitOption:  # fmt: skip
    plan = gpon([n], feeder_m=distance_m - drop_m, drop_m=drop_m)
    b = ont_budgets(plan, pon_class=cls.slug, write=False)["ont-1"]
    margin = b.spare_db
    why = ""
    if not at_least(margin, 0.0):
        if not within(b.max_loss_db, cls.max_loss_db):
            why = (f"Over the power budget: the path can lose {fmt(b.max_loss_db, 'db')}, over the "
                   f"class maximum of {cls.max_loss_db:g} dB.")  # fmt: skip
        else:
            why = f"Over the power budget by {fmt(-margin, 'db')} at a receiver."
    else:
        reach = port_reach(plan, pon_class=cls.slug, write=False).onts["ont-1"]
        if not reach.passes:
            why = f"Past the {reach.limit} by {fmt(-reach.spare_km, 'km')}."
    splitters = math.ceil(outputs / n)
    ports = (math.ceil(subscribers / n) if subscribers else 0, splitters if subscribers else 0)
    fill = 100 * subscribers / (splitters * n)
    return SplitOption(n, not why, why, not at_least(b.min_loss_db, cls.min_loss_db), margin,
                       splitters, ports, fill,
                       not why and at_least(margin, b.downstream.design_margin_db))  # fmt: skip


@dataclass(frozen=True, slots=True)
class PortPlan:
    """Several serving areas planned together: each area's plan and the totals."""

    areas: tuple[AreaPlan, ...]

    @property
    def splitters(self) -> int:
        return sum(a.chosen.splitters for a in self.areas if a.chosen)

    @property
    def olt_ports(self) -> tuple[int, int]:
        chosen = [a.chosen for a in self.areas if a.chosen]
        return sum(o.olt_ports[0] for o in chosen), sum(o.olt_ports[1] for o in chosen)

    @property
    def subscribers(self) -> int:
        return sum(a.subscribers for a in self.areas)

    @property
    def problems(self) -> tuple[str, ...]:
        return tuple(p for a in self.areas for p in a.problems)

    @property
    def passes(self) -> bool:
        return not self.problems


def plan_areas(areas: Sequence[dict], **defaults: Any) -> PortPlan:
    """Plan several serving areas: each a dict of ``plan_area``'s arguments (``name``,
    ``units``, ``distance_m`` and any others), with ``defaults`` for what an area leaves out.

    >>> from ictdesign.network.pon import plan_areas
    >>> p = plan_areas([{"name": "Elm", "units": 180, "distance_m": 8000},
    ...                 {"name": "Oak", "units": 60, "distance_m": 15000}], take_rate_pct=50)
    >>> [(a.name, a.chosen.split, a.chosen.splitters) for a in p.areas], p.olt_ports
    ([('Elm', 32, 7), ('Oak', 16, 5)], (5, 12))
    """
    out = []
    for i, area in enumerate(areas):
        args = {**defaults, **area}
        try:
            name, units = args.pop("name"), args.pop("units")
        except KeyError as e:
            raise PonError(f"Area {i + 1} has no {e.args[0]}.") from None
        out.append(plan_area(name, units, **args))
    return PortPlan(tuple(out))


__all__ = ["DEFAULT_SPLITS", "UNITS", "AreaPlan", "PortPlan", "SplitOption", "plan_area",
           "plan_areas"]  # fmt: skip
