"""What each kind of block in a mixed hall adds up to: cabinets, power, heat, coolant and weight.

GPU pods, storage and general compute in one hall (``planning.floor.mixed``) each ask for their own
power, cooling and floor. ``block_totals`` adds up a layout's pods by the kind of block they are,
with the MDAs in a line of their own, so that the lines add up to the hall.

The how-to guide
[Mix kinds of block in one hall](https://www.ictdesign.dev/howto/mixed-halls/) uses it.

>>> from ictdesign.planning.floor.mixed import PodBlock, mixed
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> gpu = PodRacks(su=("NET", "GPU1", "GPU2", "GPU3"), sus=8, network=(("SPINE", 4),), mdas=0)
>>> disks = PodRacks(su=("DISK",), sus=30, network=(("S-NET", 2),), mdas=0)
>>> racks = mixed([PodBlock("GPU", gpu), PodBlock("Storage", disks, count=1)], mda=4, mdas=1)
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> plan = fit_pods(Room(30_000, 24_000), sizes, racks).best
>>> [(b.block, b.pods, b.cabinets) for b in block_totals(plan)]
[('GPU', 6, 216), ('Storage', 1, 32), ('MDA', 0, 4)]
"""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any

from ...draw.sheets import Column, Table
from ...precision import fmt
from .mixed import KEPT, MixedRacks

if TYPE_CHECKING:
    from collections.abc import Sequence

    from ..structural_loads import HallLoads
    from .hall_services import Served
    from .pods import PodPlan

__all__ = ["BlockTotals", "block_table", "block_totals", "said"]


@dataclass(frozen=True, slots=True)
class BlockTotals:
    """What the pods of one ``block`` add up to, or the MDAs: how many ``pods`` and ``cabinets``,
    with no place kept for a cooling unit among them. ``it_kw`` is their load, all of it heat, of
    which the coolant takes ``liquid_kw`` at ``flow_lpm`` and the room's air ``air_kw``;
    ``feed_kw`` is all they draw with their ``cooling_units`` and ``power_racks``. ``weight_kg`` is
    what stands on the floor, and ``floor_kn_m2`` the most one of the cabinets puts on it, with half
    of its aisles. A number nobody gave what it takes for is None."""

    block: str
    pods: int
    cabinets: int
    it_kw: float | None = None
    liquid_kw: float | None = None
    air_kw: float | None = None
    flow_lpm: float | None = None
    feed_kw: float | None = None
    cooling_units: int | None = None
    power_racks: int | None = None
    weight_kg: float | None = None
    floor_kn_m2: float | None = None


def block_totals(plan: PodPlan, served: Served | None = None,
                 loads: HallLoads | None = None) -> tuple[BlockTotals, ...]:  # fmt: skip
    """Add up a layout by the kind of block.

    Parameters
    ----------
    plan
        The plan. One whose pods are all alike has no blocks to tell apart.
    served
        Its power and cooling, from ``hall_services.serve``.
    loads
        Its structural loads, from ``structure.check_structure``.

    Returns
    -------
    tuple[BlockTotals, ...]
        The blocks in the order they are listed, then the MDAs if there are any. Empty for a plan
        that doesn't mix blocks.
    """
    racks = plan.racks
    if not isinstance(racks, MixedRacks):
        return ()
    of_pod = {f"Pod {p.number}": p.block for p in plan.pods}
    of = {c.name: of_pod[f"Pod {c.pod}"] if c.pod else "MDA" for c in plan.cabinets()}
    pods = Counter(of_pod.values())
    cabinets = Counter(of[c.name] for c in plan.cabinets() if c.kind != KEPT)
    power: dict[str, list[Any]] = {}
    if served and served.power:
        for x in served.power.pods:
            power.setdefault(of_pod.get(x.name, "MDA"), []).append(x)
        of |= {g.name: of_pod.get(g.pod, "MDA") for g in served.gear}
    stand: dict[str, list[Any]] = {}
    for r in loads.racks if loads else ():
        stand.setdefault(of.get(r.name, "MDA"), []).append(r)

    def add(name: str) -> BlockTotals:
        said: dict[str, Any] = {}
        if name in power:
            mine = power[name]
            for key, field in (("it_kw", "heat_kw"), ("liquid_kw", "liquid_kw"),
                               ("air_kw", "air_kw"), ("flow_lpm", "flow_lpm"),
                               ("feed_kw", "feed_kw")):  # fmt: skip
                said[key] = round(sum(getattr(x, field) for x in mine), 1)
            said["cooling_units"] = sum(x.cdus for x in mine)
            said["power_racks"] = sum(x.power_racks for x in mine)
        if name in stand:
            said["weight_kg"] = round(sum(r.weight_kg for r in stand[name]), 1)
            said["floor_kn_m2"] = max(r.with_aisles_kn_m2 for r in stand[name])
        return BlockTotals(name, pods[name], cabinets[name], **said)

    return tuple(add(n) for n in (*(b.name for b in racks.block), *(["MDA"] if plan.mdas else [])))


def said(totals: Sequence[BlockTotals]) -> list[dict[str, Any]]:
    """The totals as plain data, without what isn't known.

    Parameters
    ----------
    totals
        From ``block_totals``.

    Returns
    -------
    list[dict]
        One for each block.
    """
    return [{k: v for k, v in asdict(t).items() if v is not None} for t in totals]


_COLUMNS = (("Cabinets", "cabinets", "", 0), ("IT load", "it_kw", "kW", 0),
            ("To coolant", "liquid_kw", "kW", 0), ("To air", "air_kw", "kW", 0),
            ("Coolant", "flow_lpm", "L/min", 0), ("Feed", "feed_kw", "kW", 0),
            ("Cooling units", "cooling_units", "", 0), ("Power racks", "power_racks", "", 0),
            ("Weight", "weight_kg", "t", 1), ("Floor load", "floor_kn_m2", "kN/m²", 1))  # fmt: skip


def block_table(totals: Sequence[BlockTotals], *, title: str = "By kind of block") -> Table:
    """The totals as a table for a sheet, with the hall's own in the last line.

    Parameters
    ----------
    totals
        From ``block_totals``.
    title
        What it is called.

    Returns
    -------
    Table
        A line for each block. A column nothing is known for is left out.
    """
    shown = [c for c in _COLUMNS if any(getattr(t, c[1]) is not None for t in totals)]

    def cell(v: float | None, field: str, places: int) -> str:
        if v is None:
            return "-"
        return fmt(v / 1000 if field == "weight_kg" else v, field, unit=False, commas=True,
                   places=places)  # fmt: skip

    rows = [(t.block, f"{t.pods}" if t.pods else "-",
             *(cell(getattr(t, f), f, n) for _, f, _, n in shown)) for t in totals]  # fmt: skip
    whole = []
    for _, field, _, places in shown:
        known = [v for t in totals if (v := getattr(t, field)) is not None]
        v = max(known) if field == "floor_kn_m2" else sum(known)
        whole.append(cell(v, field, places))
    rows.append(("Hall", f"{sum(t.pods for t in totals)}", *whole))
    columns = [Column("Block", 28), Column("Pods", 14, "end"),
               *(Column(head, 24, "end", unit) for head, _, unit, _ in shown)]  # fmt: skip
    return Table(title, columns, rows)
