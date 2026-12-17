"""What a module needs and what it provides, for one copy and for all of them.

A module's **demand** is worked out from its members: each ``ModuleRack`` with a
``spaces.capacity.RackProfile`` brings its IT load, the heat it gives to air and to liquid, its
weight, its fibers and its power feeds. Its **supply** is declared: a ``Supply`` for each
service it brings with it, such as the PDUs on its A and B paths, a CDU, in-row coolers, its
uplinks or the floor rating it needs. Every service is named with its unit (``SERVICES``), and
every rating is a ``spaces.capacity.Parameter``, so it carries who owns it, how settled it is
and where it came from.

The roll-up runs on ``spaces.capacity``: ``capacity_plan`` turns copies into a
``CapacityPlan`` with one space per copy, its rows of profiled racks and the supply declared,
and ``rollup`` reports it with ``spaces.capacity.report``. So a copy's load against its PDUs
and CDU, a hall of copies against the utility at a PUE, its UPS modules and CDUs under a
redundancy scheme and its floor loading are the same checks a capacity plan gets.

>>> from ictdesign.modules import Module, array, row
>>> from ictdesign.spaces.capacity import Basis, RackProfile
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> ai = RackProfile("ai-40", it_kw=40, liquid_fraction=0.75, weight_kg=1400, fibers=32)
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> pod = Module("pod", "Pod", (
...     *row([Rack(cab, name=f"A{i}") for i in range(1, 9)], (0, 0), group="A", profile=ai),
... ), size_mm=(4800, 2270), supplies=(
...     Supply("power_kw", 400, path="A"), Supply("power_kw", 400, path="B"),
...     Supply("liquid_cooling_kw", 300), Supply("air_cooling_kw", 100)))
>>> r = rollup(array(pod, 3, names="POD-{n}"), basis=Basis(utility_kw=1200, pue=1.25))
>>> one = r.copies[0]
>>> one.it_kw, one.liquid_kw, one.air_kw, one.weight_kg
(320.0, 240.0, 80.0, 11200)
>>> [(b.service, b.path, b.demand_value, b.supply_value) for b in one.balances][:2]
[('power_kw', 'A', 320.0, 400.0), ('power_kw', 'B', 320.0, 400.0)]
>>> r.it_kw, r.facility_kw
(960.0, 1200.0)
>>> r.passes
True

A fourth copy is one too many for the utility:

>>> [p.message for p in rollup(array(pod, 4), basis=r.report.plan.basis).problems]
['Facility load at PUE 1.25: 1,600 kW over the 1,200 kW provided.']

Each path of a service is compared with the whole load, as a 2N design asks: either path
carries the copy alone. A sub-module's supplies count toward the module it is in.

Cable tray scales with IT load too. A ``tray_mm2`` supply is the inside cross-section of the
tray a module brings (width by depth, counted to 6 in); its demand is the copy's IT load times
``tray_mm2_per_mw``, the tray area per MW that ``planning.trays`` works out for a fabric at its
fill (``TrayPlan.mm2_per_mw("row")``):

>>> from ictdesign.planning.trays import tray_capacity
>>> per_mw = tray_capacity("dgx-gb300", sus=1).mm2_per_mw("row")
>>> tray = Supply("tray_mm2", 304.8 * 101.6, name="12 x 4 in ladder")
>>> pod = Module("pod", "Pod", pod.members, size_mm=pod.size_mm, supplies=(*pod.supplies, tray))
>>> b = [b for b in rollup(pod, tray_mm2_per_mw=per_mw).copies[0].balances
...      if b.service == "tray_mm2"][0]
>>> per_mw, round(b.demand_value), round(b.supply_value), b.ok
(20358, 6515, 30968, True)
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field

from ..parts.assembly import Occurrence, bom
from ..precision import at_least
from ..spaces.capacity import (
    Basis,
    CapacityPlan,
    CapacityReport,
    Parameter,
    RackProfile,
    Row,
    Space,
    report,
)
from .stamps import Module, ModuleError, ModuleRack, SubModule, footprint, name_of, stamp

__all__ = ["SERVICES", "ROLLUP_HEADER", "Supply", "Balance", "CopyRollup", "Rollup",
           "capacity_plan", "rollup", "rollup_rows"]  # fmt: skip

# Each service a module can supply, by name with its unit, and the discipline that owns it.
SERVICES = {
    "power_kw": "electrical",
    "air_cooling_kw": "mechanical",
    "liquid_cooling_kw": "mechanical",
    "uplink_gbps": "telecom",
    "tray_mm2": "telecom",
    "floor_load_kn_m2": "structural",
}
ROLLUP_HEADER = ("Copy", "Racks", "Area m²", "IT kW", "Air kW", "Liquid kW", "Weight kg",
                 "Fibers", "Feeds")  # fmt: skip


@dataclass(frozen=True, slots=True)
class Supply:
    """What a module provides at one service (``SERVICES``): its ``rating`` in the service's
    unit, as a ``Parameter`` (a bare number is an assumed one, owned by the service's
    discipline); the ``path`` it is on where a service has more than one (``A`` and ``B``
    power); and a ``name`` for the equipment (``PDU-A``, ``CDU-1``). Interfaces (#548, phase 4)
    are supplies with a place on the module's boundary."""

    service: str
    rating: Parameter | float
    path: str = ""
    name: str = ""

    def __post_init__(self):
        if self.service not in SERVICES:
            raise ModuleError(f"Unknown service “{self.service}”; one of {', '.join(SERVICES)}.")
        if not isinstance(self.rating, Parameter):
            object.__setattr__(self, "rating", Parameter(self.rating, SERVICES[self.service]))
        if not isinstance(self.rating.value, int | float) or self.rating.value < 0:
            raise ModuleError(f"{self.service}: a rating is a number, 0 or more.")

    @property
    def value(self) -> float:
        return float(self.rating.value)  # type: ignore[union-attr]


@dataclass(frozen=True, slots=True)
class Balance:
    """One service of one copy: what its members need (``demand_value``, None where nothing in the
    module draws on it, as for uplinks) against what it supplies (``supply_value``, None where it
    declares none) on a ``path``."""

    service: str
    path: str
    demand_value: float | None
    supply_value: float | None

    @property
    def margin(self) -> float | None:
        """Supply less demand; None where either is unknown."""
        if self.demand_value is None or self.supply_value is None:
            return None
        return round(self.supply_value - self.demand_value, 6)

    @property
    def ok(self) -> bool:
        return self.margin is None or at_least(self.margin, 0.0)


@dataclass(frozen=True, slots=True)
class CopyRollup:
    """One copy's totals: its racks, area, loads, weight, fibers and feeds, its balance for
    each service, and the problems ``spaces.capacity.report`` found in it."""

    name: str
    module: str  # the module's slug
    racks: int
    area_m2: float
    it_kw: float
    air_kw: float
    liquid_kw: float
    weight_kg: float
    fibers: int
    feeds: int
    balances: tuple[Balance, ...]
    problems: tuple
    unprofiled: tuple[str, ...] = ()  # racks with no profile, which add nothing

    @property
    def passes(self) -> bool:
        return all(b.ok for b in self.balances) and not self.problems


@dataclass(frozen=True, slots=True)
class Rollup:
    """Every copy's roll-up and the totals across them: loads, the facility load at the basis's
    PUE, UPS modules and CDUs, the bill of materials, and every problem, with the
    ``spaces.capacity.CapacityReport`` it came from."""

    copies: tuple[CopyRollup, ...]
    racks: int
    area_m2: float
    it_kw: float
    air_kw: float
    liquid_kw: float
    weight_kg: float
    fibers: int
    facility_kw: float | None
    ups_modules: int | None
    cdu_modules: int | None
    bom: tuple[tuple, ...]
    problems: tuple
    report: CapacityReport = field(repr=False, compare=False)

    @property
    def passes(self) -> bool:
        return all(c.passes for c in self.copies) and not self.problems


def _racks(module: Module) -> list[ModuleRack]:
    out: list[ModuleRack] = []
    for m in module.members:
        if isinstance(m, ModuleRack):
            out.append(m)
        elif isinstance(m, SubModule):
            out += _racks(m.module)
    return out


def _supplies(module: Module) -> list[Supply]:
    out = list(module.supplies)
    for i in module.interfaces:
        out += i.supplies()
    for m in module.members:
        if isinstance(m, SubModule):
            out += _supplies(m.module)
    return out


def _by_service(supplies: Sequence[Supply]) -> dict[tuple[str, str], float]:
    """Each service and path's total rating."""
    out: dict[tuple[str, str], float] = {}
    for s in supplies:
        out[s.service, s.path] = out.get((s.service, s.path), 0.0) + s.value
    return out


def _least(totals: dict[tuple[str, str], float], service: str) -> float | None:
    """The weakest path of a service: what the copy can count on with one path lost."""
    paths = [v for (svc, _), v in totals.items() if svc == service]
    return min(paths) if paths else None


def _area_m2(copy: Occurrence) -> float:
    (x0, y0), _, (x1, y1), _ = footprint(copy)
    return round((x1 - x0) * (y1 - y0) / 1e6, 3)


def capacity_plan(copies: Iterable[Occurrence], name: str = "Modules", *,
                  basis: Basis | None = None) -> CapacityPlan:  # fmt: skip
    """A ``spaces.capacity.CapacityPlan`` with one computer-room space per copy: its area
    from the footprint, a row for each rack group and profile, and the power (the weakest
    path), air cooling, liquid cooling and floor rating its supplies declare.

    Parameters
    ----------
    copies
        Copies from ``stamp``, ``array`` or ``grid``.
    name
        The plan's name.
    basis
        The building's design basis (utility, PUE, redundancy), or None.

    Returns
    -------
    CapacityPlan
        The plan, for ``spaces.capacity.report``, ``view`` and ``register``.
    """
    plan = CapacityPlan(name, basis=basis or Basis())
    profiles: dict[str, RackProfile] = {}
    for copy in copies:
        module = copy.type
        if not isinstance(module, Module):
            raise ModuleError(f"{copy.key} is not a copy of a module.")
        counts: dict[tuple[str, str], int] = {}
        for r in _racks(module):
            if r.profile is None:
                continue
            seen = profiles.setdefault(r.profile.slug, r.profile)
            if seen is not r.profile and seen != r.profile:
                raise ModuleError(f"Two rack profiles are both named “{r.profile.slug}”.")
            key = (r.group or "racks", r.profile.slug)
            counts[key] = counts.get(key, 0) + 1
        totals = _by_service(_supplies(module))
        floor = _least(totals, "floor_load_kn_m2")
        plan.spaces.append(Space(
            name_of(copy), area_m2=_area_m2(copy), power_kw=_least(totals, "power_kw"),
            air_cooling_kw=_sum(totals, "air_cooling_kw"),
            liquid_cooling_kw=_sum(totals, "liquid_cooling_kw"),
            load_kn_m2=floor, rows=[Row(f"{g} {p}", p, racks=n) for (g, p), n in counts.items()],
        ))  # fmt: skip
    plan.profiles += list(profiles.values())
    return plan


def _sum(totals: dict[tuple[str, str], float], service: str) -> float | None:
    vals = [v for (svc, _), v in totals.items() if svc == service]
    return sum(vals) if vals else None


def _balances(module: Module, it_kw: float, air_kw: float, liquid_kw: float,
              rack_load: float | None, tray_mm2_per_mw: float | None = None,
              ) -> tuple[Balance, ...]:  # fmt: skip
    totals = _by_service(_supplies(module))
    tray = None if tray_mm2_per_mw is None else round(it_kw / 1000 * tray_mm2_per_mw, 1)
    demand = {"power_kw": it_kw, "air_cooling_kw": air_kw, "liquid_cooling_kw": liquid_kw,
              "uplink_gbps": None, "tray_mm2": tray, "floor_load_kn_m2": rack_load}  # fmt: skip
    out = []
    for service in SERVICES:
        paths = sorted(p for svc, p in totals if svc == service)
        if service in ("air_cooling_kw", "liquid_cooling_kw", "uplink_gbps", "tray_mm2"):
            paths = [""] if paths else []
            supply = {"": _sum(totals, service)}
        else:
            supply = {p: totals[service, p] for p in paths}
        for p in paths:
            out.append(Balance(service, p, demand[service], supply[p]))
        if not paths and demand[service]:
            out.append(Balance(service, "", demand[service], None))
    return tuple(out)


def rollup(copies: Iterable[Occurrence] | Module, *, basis: Basis | None = None,
           phase: int | None = None, tray_mm2_per_mw: float | None = None) -> Rollup:  # fmt: skip
    """Roll up copies of modules (or one module, stamped once at the origin): each copy's
    loads against its own supplies, and the totals against the ``basis``.

    Parameters
    ----------
    copies
        Copies from ``stamp``, ``array`` or ``grid``, or a ``Module``.
    basis
        The building's design basis: utility, PUE, redundancy and module sizes.
    phase
        Report up to this build phase, as ``spaces.capacity.report`` does.
    tray_mm2_per_mw
        The tray area a MW of IT load takes (``planning.trays.TrayPlan.mm2_per_mw``), for
        the ``tray_mm2`` demand; without it a tray supply is listed with no demand.

    Returns
    -------
    Rollup
        Each copy's roll-up, the totals and the problems.
    """
    if isinstance(copies, Module):
        copies = [stamp(copies, copies.slug)]
    copies = list(copies)
    plan = capacity_plan(copies, basis=basis)
    rep = report(plan, phase)
    out: list[CopyRollup] = []
    for copy, load in zip(copies, rep.spaces, strict=True):
        module = copy.type
        assert isinstance(module, Module)
        name = name_of(copy)
        mine = tuple(p for p in rep.problems if _about(p, name))
        unprofiled = tuple(r.name for r in _racks(module) if r.profile is None)
        out.append(CopyRollup(
            name, module.slug, len(_racks(module)), _area_m2(copy), load.it_kw, load.air_kw,
            load.liquid_kw, load.weight_kg, load.fibers, load.feeds,
            _balances(module, load.it_kw, load.air_kw, load.liquid_kw,
                      load.max_rack_load_kn_m2, tray_mm2_per_mw), mine, unprofiled,
        ))  # fmt: skip
    rest = tuple(p for p in rep.problems if not any(_about(p, c.name) for c in out))
    return Rollup(
        tuple(out), sum(c.racks for c in out), round(sum(c.area_m2 for c in out), 3),
        rep.it_kw, rep.air_kw, rep.liquid_kw, round(sum(c.weight_kg for c in out), 6),
        sum(c.fibers for c in out), rep.facility_kw, rep.ups_modules, rep.cdu_modules,
        tuple(bom(copies)), rest, rep,
    )  # fmt: skip


def _about(problem, name: str) -> bool:
    return any(f".{name}." in f".{r}." or r == name for r in problem.refs) or (
        problem.message.startswith(f"{name} ")
    )


def rollup_rows(r: Rollup) -> list[tuple]:
    """The roll-up as table rows under ``ROLLUP_HEADER``: one per copy and a total."""
    rows = [(c.name, c.racks, c.area_m2, c.it_kw, c.air_kw, c.liquid_kw, c.weight_kg, c.fibers,
             c.feeds) for c in r.copies]  # fmt: skip
    rows.append(("Total", r.racks, r.area_m2, r.it_kw, r.air_kw, r.liquid_kw, r.weight_kg,
                 r.fibers, sum(c.feeds for c in r.copies)))  # fmt: skip
    return rows
