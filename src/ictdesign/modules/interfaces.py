"""Interfaces: where a module meets the building, declared with ratings, and what is linked.

A prefabricated module is delivered and commissioned against its interfaces: the power it
takes and at what voltage, the water it takes and at what temperature class, the fibers that
reach its network, the floor it stands on, its controls and its life safety connections. An
``Interface`` declares one of them on the module's boundary, in the module's own coordinates,
with its ratings, each named with its unit. Its ``direction`` says whether the module takes the
service there (``in``, a pod's A feed) or provides it (``out``, a power block's output).

An ``out`` interface is also a ``modules.rollup.Supply``: a power block that provides 2,000 kW
at an interface supplies 2,000 kW in its roll-up. ``Link`` joins one copy's ``out`` interface to
another's ``in``, and ``check_links`` checks each link: the same kind, a power system and
voltage that match within the tolerance, water no warmer than the load's ASHRAE class allows,
ports enough, a load within the interface's own rating, and a source not asked for more than
it provides. An ``in`` interface with nothing linked is reported too.

>>> from ictdesign.modules import Module, array, stamp, row
>>> from ictdesign.spaces.capacity import RackProfile
>>> from ictdesign.spaces.floor import Keepout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> ai = RackProfile("ai-100", it_kw=100, liquid_fraction=0.8, depth_mm=1070)
>>> cab = rack_type("generic-cabinet-42u-600x1070")
>>> pod = Module("pod", "Pod", row([Rack(cab, name=f"R{i}") for i in range(1, 9)], (0, 600),
...                                profile=ai), size_mm=(4800, 2270), interfaces=(
...     Interface("PWR-A", "power", (0, 1135), power_kw=900, system="dc", voltage_v=800, path="A"),
...     Interface("TCS", "liquid", (4800, 1135), power_kw=700, water_class="W32"),
... ))
>>> block = Module("pb", "Power block", (Keepout("Skid", rect(0, 0, 3000, 2000)),),
...                interfaces=(Interface("OUT-A", "power", (3000, 1000), "out", power_kw=2000,
...                                      system="dc", voltage_v=800, path="A"),))
>>> pods = array(pod, 2, start=(0, 0), names="POD-{n}")
>>> copies = [*pods, stamp(block, "PB-1", (9600, 0))]
>>> links = [Link("PB-1/OUT-A", "POD-1/PWR-A"), Link("PB-1/OUT-A", "POD-2/PWR-A")]
>>> for p in check_links(copies, links):
...     print(p.message)
POD-1/TCS takes liquid and nothing is linked to it.
POD-2/TCS takes liquid and nothing is linked to it.

Two pods of 800 kW take 1,600 kW of the block's 2,000 kW. Where each interface lands on the floor:

>>> placed(pods[1])[0]
PlacedInterface(name='POD-2/PWR-A', kind='power', direction='in', x_mm=4800, y_mm=1135, side='west')
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ..parts.assembly import Occurrence
from ..precision import within
from .checks import Problem
from .rollup import Supply, rollup
from .stamps import FACINGS, Module, ModuleError, name_of

__all__ = ["INTERFACE_KINDS", "POWER_SYSTEMS", "Interface", "Link", "PlacedInterface", "placed",
           "water_class_c",
           "check_interfaces", "check_links"]  # fmt: skip

INTERFACE_KINDS = ("power", "liquid", "air", "network", "structure", "controls", "life-safety")
# AC three or single phase; DC with one conductor pair (800 VDC); DC with a midpoint (±400 VDC,
# given as voltage_v=400 to the midpoint).
POWER_SYSTEMS = ("ac-3ph", "ac-1ph", "dc", "dc-bipolar")
DIRECTIONS = ("in", "out")
# The service a rated interface supplies in a roll-up (modules.rollup.SERVICES).
_SERVICE = {"power": "power_kw", "liquid": "liquid_cooling_kw", "air": "air_cooling_kw"}
_WATER = re.compile(r"^W(\d+)$|^W\+$")
_EDGE_MM = 1.0


def water_class_c(water_class: str) -> float:
    """The warmest facility water supply an ASHRAE TC 9.9 W class allows, read from its name
    (W17, W27, W32, W40, W45; W+ above 45 °C, taken as infinite)."""
    m = _WATER.match(water_class)
    if not m:
        raise ModuleError(f"“{water_class}” is not an ASHRAE water class such as W32 or W+.")
    return float(m.group(1)) if m.group(1) else float("inf")


@dataclass(frozen=True, slots=True)
class Interface:
    """One service crossing a module's boundary at ``at`` (in the module's coordinates, on its
    footprint's edge): its ``kind`` (``INTERFACE_KINDS``), whether the module takes it
    (``in``) or provides it (``out``), and its ratings; only those for its kind are read.


    * power: ``power_kw``, ``system`` (``POWER_SYSTEMS``), ``voltage_v``, ``path`` (A, B);
    * liquid: ``power_kw`` (heat), ``water_class`` (ASHRAE, such as ``W32``), ``flow_l_min``,
      ``pressure_kpa``;
    * air: ``power_kw`` (heat), ``airflow_m3_s``;
    * network: ``ports``, ``gbps`` (each port), ``media`` (such as ``MPO-16 SMF``);
    * structure: ``load_kn_m2``, ``weight_kg``;
    * controls and life safety: ``protocol`` (BACnet, Modbus, a fire alarm loop, EPO).

    ``tolerance_pct`` is how far a linked interface's voltage may differ. ``required``: an
    ``in`` interface that must be linked."""

    name: str
    kind: str
    at: tuple[float, float]
    direction: str = "in"
    power_kw: float | None = None
    system: str = ""
    voltage_v: float | None = None
    path: str = ""
    water_class: str = ""
    flow_l_min: float | None = None
    pressure_kpa: float | None = None
    airflow_m3_s: float | None = None
    ports: int | None = None
    gbps: float | None = None
    media: str = ""
    load_kn_m2: float | None = None
    weight_kg: float | None = None
    protocol: str = ""
    tolerance_pct: float = 0.0
    required: bool = True
    source: str = ""

    def __post_init__(self):
        if not self.name or "/" in self.name:
            raise ModuleError(f"“{self.name}”: an interface needs a name without a slash.")
        if self.kind not in INTERFACE_KINDS:
            raise ModuleError(f"{self.name}: kind is one of {', '.join(INTERFACE_KINDS)}.")
        if self.direction not in DIRECTIONS:
            raise ModuleError(f"{self.name}: direction is in or out.")
        if self.system and self.system not in POWER_SYSTEMS:
            raise ModuleError(f"{self.name}: system is one of {', '.join(POWER_SYSTEMS)}.")
        if self.water_class:
            water_class_c(self.water_class)
        for f in ("power_kw", "voltage_v", "flow_l_min", "pressure_kpa", "airflow_m3_s", "ports",
                  "gbps", "load_kn_m2", "weight_kg"):  # fmt: skip
            v = getattr(self, f)
            if v is not None and v < 0:
                raise ModuleError(f"{self.name}: {f} is 0 or more.")

    def supplies(self) -> tuple[Supply, ...]:
        """What an ``out`` interface supplies in a roll-up; nothing for an ``in`` one."""
        service = _SERVICE.get(self.kind)
        if self.direction != "out" or service is None or self.power_kw is None:
            return ()
        return (Supply(service, self.power_kw, self.path, self.name),)


@dataclass(frozen=True, slots=True)
class Link:
    """A ``source`` copy's ``out`` interface joined to a ``load`` copy's ``in`` interface,
    each as ``<copy>/<interface>`` (``PB-1/OUT-A``, ``POD-3/PWR-A``)."""

    source: str
    load: str


@dataclass(frozen=True, slots=True)
class PlacedInterface:
    """An interface of a copy as it lands on the floor: its full name, kind and direction, the
    point on the copy's footprint and the side of it that the point is on."""

    name: str
    kind: str
    direction: str
    x_mm: float
    y_mm: float
    side: str


def _side(module: Module, x: float, y: float) -> str:
    w, h = module.size_mm  # type: ignore[misc]
    if abs(y) <= _EDGE_MM:
        return "north"
    if abs(y - h) <= _EDGE_MM:
        return "south"
    if abs(x) <= _EDGE_MM:
        return "west"
    if abs(x - w) <= _EDGE_MM:
        return "east"
    return ""


def placed(copy: Occurrence) -> list[PlacedInterface]:
    """Each interface of a copy where it lands on the floor, in the module's order."""
    module = copy.type
    if not isinstance(module, Module):
        raise ModuleError(f"{copy.key} is not a copy of a module.")
    out = []
    for i in module.interfaces:
        x, y = copy.at.point(*i.at)
        side = _side(module, *i.at)
        if side:
            dx, dy = copy.at.direction(FACINGS[side])
            side = next(f for f, v in FACINGS.items() if (round(v[0]), round(v[1])) ==
                        (round(dx), round(dy)))  # fmt: skip
        out.append(PlacedInterface(f"{name_of(copy)}/{i.name}", i.kind, i.direction, x, y, side))
    return out


def check_interfaces(module: Module) -> list[Problem]:
    """A module type's own interfaces: names used twice and interfaces off its footprint's edge.

    Parameters
    ----------
    module
        The module.

    Returns
    -------
    list of Problem
        What is wrong, of kind ``interface``.
    """
    out = []
    names = [i.name for i in module.interfaces]
    for n in sorted({n for n in names if names.count(n) > 1}):
        out.append(Problem("interface", f"{module.slug} has two interfaces named {n}.",
                           (module.slug, n)))  # fmt: skip
    for i in module.interfaces:
        if not _side(module, *i.at):
            out.append(Problem("interface", f"{i.name} of {module.slug} is not on the edge of its "
                               "footprint.", (module.slug, i.name)))  # fmt: skip
    return out


def _demand(i: Interface, load) -> float | None:
    """What a load copy asks of one of its ``in`` interfaces: its whole IT load on each power
    path, its heat to liquid or air, the ports it declares."""
    if load is None:
        return None
    return {"power": load.it_kw, "liquid": load.liquid_kw, "air": load.air_kw}.get(i.kind)


def _mismatch(src: Interface, dst: Interface) -> str:
    if src.kind != dst.kind:
        return f"a {src.kind} source feeds a {dst.kind} load"
    if src.kind == "power":
        if src.system and dst.system and src.system != dst.system:
            return f"{src.system} feeds {dst.system}"
        if src.voltage_v and dst.voltage_v:
            tol = max(src.tolerance_pct, dst.tolerance_pct) / 100 * dst.voltage_v
            if not within(abs(src.voltage_v - dst.voltage_v), tol):
                return f"{src.voltage_v:g} V feeds {dst.voltage_v:g} V"
    if (src.kind == "liquid" and src.water_class and dst.water_class
            and water_class_c(src.water_class) > water_class_c(dst.water_class)):  # fmt: skip
        return f"{src.water_class} water feeds a {dst.water_class} load"
    if src.kind == "network":
        if src.media and dst.media and src.media != dst.media:
            return f"{src.media} meets {dst.media}"
        if src.gbps is not None and dst.gbps is not None and dst.gbps > src.gbps:
            return f"{dst.gbps:g} Gb/s ports on {src.gbps:g} Gb/s ports"
    return ""


def check_links(copies: Iterable[Occurrence], links: Sequence[Link]) -> list[Problem]:
    """Every link between copies: both ends exist, run out to in, match (``Interface``), and
    carry no more than either end is rated for; then every required ``in`` interface with
    nothing linked. Loads come from ``modules.rollup``.

    Parameters
    ----------
    copies
        Copies from ``stamp``, ``array`` or ``grid``.
    links
        The links.

    Returns
    -------
    list of Problem
        What is wrong: ``link`` (an end missing or the wrong way round), ``mismatch``,
        ``overload`` and ``unlinked``.
    """
    copies = list(copies)
    ends: dict[str, Interface] = {}
    for c in copies:
        if not isinstance(c.type, Module):
            raise ModuleError(f"{c.key} is not a copy of a module.")
        for i in c.type.interfaces:
            ends[f"{name_of(c)}/{i.name}"] = i
    loads = {cr.name: cr for cr in rollup(copies).copies} if copies else {}
    out: list[Problem] = []
    drawn: dict[str, float] = {}
    ports: dict[str, int] = {}
    linked: set[str] = set()
    for ln in links:
        src, dst = ends.get(ln.source), ends.get(ln.load)
        missing = [e for e, i in ((ln.source, src), (ln.load, dst)) if i is None]
        if missing:
            out.append(Problem("link", f"No interface {', '.join(missing)}.", tuple(missing)))
            continue
        assert src is not None and dst is not None
        if src.direction != "out" or dst.direction != "in":
            out.append(Problem("link", f"{ln.source} → {ln.load} must run from an out interface "
                               "to an in one.", (ln.source, ln.load)))  # fmt: skip
            continue
        linked.add(ln.load)
        if why := _mismatch(src, dst):
            out.append(Problem("mismatch", f"{ln.source} → {ln.load}: {why}.",
                               (ln.source, ln.load)))  # fmt: skip
        demand = _demand(dst, loads.get(ln.load.split("/")[0]))
        if demand is not None:
            if dst.power_kw is not None and not within(demand, dst.power_kw):
                out.append(Problem("overload", f"{ln.load} carries {demand:,.6g} kW over its "
                                   f"{dst.power_kw:,.6g} kW rating.", (ln.load,)))  # fmt: skip
            drawn[ln.source] = drawn.get(ln.source, 0.0) + demand
        if dst.ports:
            ports[ln.source] = ports.get(ln.source, 0) + dst.ports
    for name, kw in drawn.items():
        cap = ends[name].power_kw
        if cap is not None and not within(kw, cap):
            out.append(Problem("overload", f"{name} is asked for {kw:,.6g} kW and provides "
                               f"{cap:,.6g} kW.", (name,)))  # fmt: skip
    for name, n in ports.items():
        cap_ports = ends[name].ports
        if cap_ports is not None and n > cap_ports:
            out.append(Problem("overload", f"{name} is asked for {n} ports and has {cap_ports}.",
                               (name,)))  # fmt: skip
    for name, i in ends.items():
        if i.direction == "in" and i.required and name not in linked:
            out.append(Problem("unlinked", f"{name} takes {i.kind} and nothing is linked to it.",
                               (name,)))  # fmt: skip
    return out
