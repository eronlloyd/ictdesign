"""Hall templates: a data hall described once, as fields, and filled with any AI fabric.

A ``HallTemplate`` is a hall of rows split by a center corridor (the circulation route across
them, 6 ft by default), with ``positions`` rack positions each side of it and 6 ft aisles
between the rows, one ``network_row`` for the spines, a 30 in backbone tray down the middle of
the corridor and a separate 24 in tray over each half-row, both halves meeting the backbone.
Every dimension is a field, so changing the hall is changing a field (or a line of its TOML
file, ``HallTemplate.from_toml``), never editing a script. ``deal(template, ra, sus)`` fills it
with an NVIDIA reference architecture's SUs: each SU takes a run of positions in one half-row,
nearest the network row first, and its network racks stand at the corridor; the spines go in the
network row, corridor outward, alternating sides. Unused positions are left empty.

``annotate(drawing, hall)`` draws what a designer needs to scale a study to another
footprint: each SU outlined, numbered and dimensioned, the pod's (the SUs and the spine zone
they share) overall width and depth, the spine zone, the row pitch and the corridor.
``check(template)`` holds the design conventions a hall study follows; they are advice
(warnings), each naming where it comes from.

>>> from ictdesign.planning.floor import HallTemplate, check, deal
>>> t = HallTemplate()
>>> round(t.width_mm), round(t.depth_mm), t.compute_positions
(28229, 19196, 160)
>>> h = deal(t, "dgx-gb300", 16)
>>> [(b.su, b.row, b.side, b.first, b.last) for b in h.blocks[:3]]
[(1, 1, 0, 0, 8), (2, 1, 0, 9, 17), (3, 1, 1, 0, 8)]
>>> len(h.empty_positions), h.spine_racks
(16, 8)
>>> check(t)
[]
>>> [p.kind for p in check(HallTemplate(corridor_mm=1200, backbone_tray_tiers=3))]
['fitting-clearance', 'corridor', 'tray-tiers']

``planning.floor.rack_managers`` gives each role of rack its vertical cable managers, sized by the
cords of the fullest one, and ``check_managers`` there warns of those too full.

``planning.floor.rules`` reads rule files: what a hall layout must meet and what makes one better,
to judge several designs and rank them (#980). ``planning.floor.rows`` fits lines and rows of
cabinets around a room's columns, doors and walls, ``planning.floor.mirror`` mirrors them into
another hall, and ``planning.floor.pods`` deals pods, MDAs and cable trays onto them.
``planning.floor.outline`` keeps all of it inside the walls of an L-shaped or stepped room, and
``planning.floor.columns`` estimates columns from a longest span while the real ones aren't known.
``planning.floor.pod_fit`` finds the rows that hold the most pods, and the most a room could ever
hold. ``planning.floor.mixed`` holds the kinds of block of a hall that mixes several, such as GPU
pods beside storage, ``planning.floor.mixed_fit`` fits them, and ``planning.floor.block_totals``
adds up what each kind needs. ``planning.floor.pod_cables`` lays the pods' cables in those
trays and says how full each is.
``planning.floor.fabrics`` turns fabrics on and off, such as production and out-of-band management,
and compares what they do to the trays, and ``planning.floor.cable_bom`` counts the cables to buy
by stock length. ``planning.floor.cable_products`` puts products you can buy in place of a hall's
cables, and compares what they cost and how they fill the trays. ``planning.floor.pod_bridges``
suggests a cable bridge, an optional accessory, where busy flows cross in the trays, and
``planning.floor.diverse_paths`` checks that the trunks of two MDAs run apart.
``planning.floor.floor_use`` splits the floor by what it is used for, and says how much longer a
room must be to hold more pods. ``planning.floor.room_sizes`` finds the room sizes that suit a pod,
and ``planning.floor.hall_size`` how big a hall must be for a number of them.
``planning.floor.overhead`` cuts through a row to show what hangs over it, measures the clear
heights and checks what runs into what.
``planning.floor.walks`` measures the walk to the nearest door, and ``planning.floor.open_floor``
the open floor left. ``planning.floor.doors`` says what each door is for, checks it against the
corridors and measures the walk from the check-in door to every pod.
``planning.floor.equipment`` finds how a crated cabinet or a lift gets from
the doors to every row, and what stops it. ``planning.floor.raised`` lays a hall's raised floor
and checks it under the cabinets, the equipment and the racking. ``planning.floor.structure``
checks the slab and what hangs above, from the ratings in the hall's file.
``planning.floor.hall_services`` gives the cabinets their loads, keeps places for cooling units and
runs busways, coolant pipes and busbars over the rows, and ``planning.floor.power_sheet`` draws it.
``planning.floor.rear_doors`` stands coolers behind the cabinets, and
``planning.floor.coolant_loops`` gives the heat and flow of each pod's loops.
``planning.floor.search`` tries hundreds of layouts against a rule file and returns the best, and
``planning.floor.advice`` says which rule to change when that falls short of a goal (#994).
``planning.floor.moving`` moves a row of a layout and says what the rules make of it, and
``planning.floor.layout_template`` uses a saved layout as the template of another hall.
``planning.floor.hall_file`` reads all of that from one TOML file, for ``ictutils hall-plan``, and
``planning.floor.hall_results`` says and draws what a search found. ``planning.floor.phases``
opens a hall in phases and says how it stands at the end of each, and
``planning.floor.phase_sheet`` draws them side by side. ``planning.floor.assumptions`` lists every
value a layout uses that the hall's file doesn't give, with who confirms it, and
``planning.floor.handoff`` draws the sheets for them. ``planning.floor.hall_set`` puts the hall's
plans, sections, schedules and those sheets on one numbered drawing set. ``planning.floor.recheck``
lists the layouts saved for a building by hall, and checks them in a newer model of it.
``planning.floor.hang`` finds where a device can hang over a hall: ``planning.floor.cameras``
places security cameras there, ``planning.floor.hall_wifi`` Wi-Fi access points and
``planning.floor.lights`` lights, and ``planning.floor.device_power`` adds up the power that goes
over their cables. ``planning.floor.device_moves`` takes them along when the layout changes
(#1155).

The plan for hall templates and a floor layout engine that places the MDA, IDA, HDA, ZDA and
EDA and scores each layout with the routing engine is #761.
"""

from __future__ import annotations

import dataclasses
import itertools
import math
from collections import defaultdict
from pathlib import Path
from typing import TYPE_CHECKING, Any

from ..._reading import toml
from ...pathways.managers import DEFAULT_BASIS, fill_fraction
from ...problems import Problem
from ..reference import PlanningError
from .rack_managers import (
    ROLES,
    RackManagers,
    bare_slug,
    managers_of,
    rack_role,
    with_role_managers,
)

if TYPE_CHECKING:
    from ...draw import Drawing
    from ...network.rail import Topology
    from ...spaces.floor import Layout, Pathway

__all__ = ["CORRIDOR_EDGE_MM", "CORRIDOR_MM", "CONVENTION", "FITTING_CLEARANCE_MM", "Block",
           "DealtHall", "HallError", "HallTemplate", "RackManagers", "annotate",
           "check", "deal", "lane_share", "pod_box"]  # fmt: skip


class HallError(PlanningError, ValueError):
    """A hall template that can't be built: a network row outside the hall, a lane share out
    of range, an unknown field, or more SUs or spine racks than its positions hold."""


CONVENTION = "ictdesign design convention"
CORRIDOR_MM = 1828.8  # 6 ft, a common corridor
FITTING_CLEARANCE_MM = 900.0
# a 24 in basket's swept cross needs about this past the racks
CORRIDOR_EDGE_MM = 100.0  # a corridor tray's edge off the rack line (default, pending review)


@dataclasses.dataclass(frozen=True)
class HallTemplate:
    """A hall of ``rows`` rows (0 is the north row), split by a center corridor ``corridor_mm``
    wide (6 ft by default), each half of ``positions`` rack positions of ``rack_width_mm`` by
    ``rack_depth_mm``. ``network_row`` holds the spines; the others take the SUs, nearest it
    first. Rows are ``row_pitch_mm`` apart, front to front (a rack and a 6 ft aisle by
    default); the first is ``first_row_y_mm``
    from the north wall, the last ``south_margin_mm`` from the south wall, and each row's ends
    ``wall_margin_mm`` from the east and west walls.

    Trays are wire basket (``carrier``) of ``row_tray_in`` over every row and ``backbone_tray_in``
    along the corridor (width, depth in inches; 24 in and 30 in by default): ``corridor_trays`` 1
    puts one down the middle, where each row's two halves meet it; 2 puts one along each edge,
    each row tray teeing into its side, with a tie between them half a row pitch north of the
    network row. Trays stack on ``row_tray_tiers`` and ``backbone_tray_tiers`` tray tiers,
    filled to ``initial_fill_pct`` at first and never past ``fill_limit_pct``. Lane 1 carries
    the cluster (compute fabric) cords and lane 2 every other cable; by default each lane's
    width is its cables' share of the cord area (``lane_share``), so neither fills first.
    ``lane1_fraction`` fixes lane 1's share of the width instead (0.8 for an 80/20 split). Cords
    leave ``slack_mm`` at each end.

    Each role of rack has the vertical cable managers that ``managers`` gives it
    (``planning.floor.rack_managers``): by default one on each side, as wide as the cabinet leaves
    room for and as deep as the cords need at ``manager_basis``, a fill of ``pathways.managers``."""

    name: str = "Study hall A"
    rows: int = 5
    network_row: int = 2
    positions: int = 20
    rack: str = "generic-cabinet-42u-600x1070"
    rack_width_mm: float = 600.0
    rack_depth_mm: float = 1070.0
    row_pitch_mm: float = 2899.0  # a 1,070 mm rack and a 6 ft (1,829 mm) aisle
    first_row_y_mm: float = 5000.0
    corridor_mm: float = 1828.8  # 6 ft
    corridor_trays: int = 1
    corridor_bend_radius_mm: float = 152.4  # 6 in, so two trays and a tie fit 6 ft
    wall_margin_mm: float = 1200.0
    south_margin_mm: float = 1530.0
    ceiling_mm: float = 4200.0
    carrier: str = "basket"
    row_tray_in: tuple[int, int] = (24, 6)
    backbone_tray_in: tuple[int, int] = (30, 6)
    row_tray_tiers: int = 1
    backbone_tray_tiers: int = 1
    initial_fill_pct: float = 25.0
    fill_limit_pct: float = 50.0
    lane1_fraction: float | None = None
    slack_mm: float = 2000.0
    managers: tuple[RackManagers, ...] = tuple(RackManagers(role) for role in ROLES)
    manager_basis: str = DEFAULT_BASIS

    def __post_init__(self):
        if not 0 <= self.network_row < self.rows:
            raise HallError(f"network_row {self.network_row} is not one of the {self.rows} rows")
        if self.positions < 1 or self.rows < 2:
            raise HallError("A hall needs at least two rows and one position a side")
        if self.lane1_fraction is not None and not 0 < self.lane1_fraction <= 1:
            raise HallError("lane1_fraction is a share of the tray's width, over 0 and up to 1")
        if len({m.role for m in self.managers}) < len(self.managers):
            raise HallError("managers has a role twice: give each one RackManagers")
        fill_fraction(self.manager_basis)  # a basis there is

    @property
    def side_mm(self) -> float:
        """One half-row's length."""
        return self.positions * self.rack_width_mm

    @property
    def width_mm(self) -> float:
        """The hall east to west."""
        return 2 * (self.wall_margin_mm + self.side_mm) + self.corridor_mm

    @property
    def depth_mm(self) -> float:
        """The hall north to south."""
        return (self.first_row_y_mm + (self.rows - 1) * self.row_pitch_mm + self.rack_depth_mm
                + self.south_margin_mm)  # fmt: skip

    @property
    def corridor_x_mm(self) -> float:
        """The corridor's center line."""
        return self.width_mm / 2

    @property
    def area_m2(self) -> float:
        """The hall's floor area."""
        return self.width_mm * self.depth_mm / 1e6

    @property
    def compute_rows(self) -> list[int]:
        """The SU rows, nearest the network row first (north first on a tie)."""
        return sorted((r for r in range(self.rows) if r != self.network_row),
                      key=lambda r: (abs(r - self.network_row), r))  # fmt: skip

    @property
    def compute_positions(self) -> int:
        """The rack positions the SUs can take."""
        return 2 * self.positions * len(self.compute_rows)

    def row_y(self, row: int) -> float:
        """The north edge of ``row``'s racks."""
        return self.first_row_y_mm + row * self.row_pitch_mm

    def tray_y(self, row: int) -> float:
        """The center line of the tray over ``row``."""
        return self.row_y(row) + self.rack_depth_mm / 2

    def position(self, row: int, side: int, i: int) -> tuple[float, float]:
        """The north-west corner of position ``i`` (0 at the corridor) of ``row``'s west
        (``side`` 0) or east (1) half."""
        half = self.corridor_mm / 2
        if side == 0:
            return self.corridor_x_mm - half - (i + 1) * self.rack_width_mm, self.row_y(row)
        return self.corridor_x_mm + half + i * self.rack_width_mm, self.row_y(row)

    def lanes_mm(self, width_in: int, share: float | None = None) -> tuple[float, float]:
        """Lane 1 and lane 2's widths in a tray ``width_in`` wide: ``lane1_fraction`` of it
        when the template fixes one, else ``share``, lane 1's share of the cord area
        (``lane_share``).

        Raises
        ------
        HallError
            If the template fixes no split and no ``share`` is given.
        """
        f = self.lane1_fraction if self.lane1_fraction is not None else share
        if f is None:
            raise HallError("Lanes are sized by cord area: give lane 1's share (lane_share) "
                            "or set lane1_fraction")  # fmt: skip
        w = width_in * 25.4
        return w * f, w * (1 - f)

    @classmethod
    def from_record(cls, data: dict) -> HallTemplate:
        """A template from its fields as plain data: lists for the tray sizes, and a table for each
        of the ``managers``."""
        data = dict(data)
        for k in ("row_tray_in", "backbone_tray_in"):
            if k in data:
                data[k] = tuple(data[k])
        unknown = set(data) - {f.name for f in dataclasses.fields(cls)}
        if unknown:
            raise HallError(f"A hall template has no field {', '.join(sorted(unknown))}")
        if "managers" in data:
            try:
                data["managers"] = tuple(m if isinstance(m, RackManagers) else RackManagers(**m)
                                         for m in data["managers"])  # fmt: skip
            except TypeError:
                raise HallError("managers is a list of tables of role, width_mm, depth_mm and "
                                "sides") from None  # fmt: skip
        return cls(**data)

    @classmethod
    def from_toml(cls, path: str | Path) -> HallTemplate:
        """A template from a TOML file of its fields."""
        what = f"{Path(path).name} can't be read as TOML"
        return cls.from_record(toml(Path(path).read_text(encoding="utf-8"), what, HallError))

    @classmethod
    def from_layout(cls, layout: Layout, **more: Any) -> HallTemplate:
        """The template that ``deal`` filled to make a layout, to fill again with other SUs.

        Parameters
        ----------
        layout
            The layout of a ``DealtHall``, such as one saved as a record and read back.
        **more
            What a layout doesn't have, when it wasn't the usual: ``row_tray_tiers``,
            ``backbone_tray_tiers``, ``initial_fill_pct``, ``fill_limit_pct``, ``lane1_fraction``,
            ``slack_mm``, ``manager_basis``, and ``corridor_bend_radius_mm`` in a hall with one
            corridor tray. Cable managers stay on the sides they are on, and are sized again by the
            cords unless ``managers`` is given.

        Returns
        -------
        HallTemplate
            The template.

        Raises
        ------
        HallError
            It isn't the layout of a dealt hall, or its racks don't stand where the template has
            positions.

        Examples
        --------
        >>> from ictdesign import serialize
        >>> wide = HallTemplate(name="Hall B", positions=24, corridor_mm=2400)
        >>> record = serialize.dumps(deal(wide, "dgx-gb300", 16).layout)
        >>> again = HallTemplate.from_layout(serialize.loads(record))
        >>> again == wide, len(deal(again, "dgx-h100", 8).blocks)
        (True, 8)
        """

        def wrong(why: str) -> HallError:
            return HallError(f"{layout.floor.name} isn't the layout of a hall template: {why}.")

        ways = {w.name: w for w in layout.pathways}
        west: list[Pathway] = []
        while f"Row {len(west) + 1}W" in ways:
            west.append(ways[f"Row {len(west) + 1}W"])
        back = ways.get("Backbone W 1") or ways.get("Backbone 1")
        if len(west) < 2 or back is None or not layout.racks:
            raise wrong("it has no rows of racks and trays beside a backbone tray")
        kind = layout.racks[0].rack.rack_type
        x0, y0, x1, y1 = layout.racks[0].box_mm
        wide, deep = x1 - x0, y1 - y0
        _, _, across, down = layout.floor.bounds  # a dealt hall starts at 0, 0
        at = [p.box_mm for p in layout.racks]
        # the first position either side of the corridor is always filled, in the first SU's row
        half = min(max(a - across / 2, across / 2 - c) for a, _, c, _ in at)
        wall = west[0].points[0][0]
        rows = [w.points[0][1] - deep / 2 for w in west]
        spines = [p.y_mm for p in layout.racks if not p.rack.name.startswith("SU")]
        two = "Backbone W 1" in ways
        found: dict[str, Any] = {
            "name": layout.floor.name,
            "rows": len(rows),
            "network_row": min(range(len(rows)), key=lambda r: abs(rows[r] - spines[0]))
            if spines
            else len(rows) // 2,
            "positions": round((across / 2 - half - wall) / wide),
            "rack": bare_slug(kind),
            "rack_width_mm": wide,
            "rack_depth_mm": deep,
            "row_pitch_mm": rows[1] - rows[0],
            "first_row_y_mm": rows[0],
            "corridor_mm": 2 * half,
            "corridor_trays": 2 if two else 1,
            "wall_margin_mm": wall,
            "south_margin_mm": down - rows[-1] - deep,
            "ceiling_mm": layout.floor.ceiling_mm,
            "carrier": back.carrier,
            "row_tray_in": _inches(west[0]),
            "backbone_tray_in": _inches(back),
            "managers": managers_of({rack_role(p.rack.name): p.rack.rack_type
                                     for p in layout.racks}),
        }  # fmt: skip
        if two and back.bend_radius_mm is not None:
            found["corridor_bend_radius_mm"] = back.bend_radius_mm
        made = cls.from_record({k: round(v, 3) if isinstance(v, float) else v
                                for k, v in found.items()} | more)  # fmt: skip
        places = {(round(x), round(y)) for r in range(made.rows) for side in (0, 1)
                  for i in range(made.positions)
                  for x, y in [made.position(r, side, i)]}  # fmt: skip
        if off := [
            p.rack.name for p in layout.racks if (round(p.x_mm), round(p.y_mm)) not in places
        ]:
            raise wrong(f"{off[0]} doesn't stand in a position of its rows")
        return made

    def to_record(self) -> dict:
        """The template's fields as plain data, the inverse of ``from_record`` (a field left
        at None is left out, as TOML has no null)."""
        out = {k: v for k, v in dataclasses.asdict(self).items() if v is not None}
        for k in ("row_tray_in", "backbone_tray_in"):
            out[k] = list(out[k])
        out["managers"] = [{k: v for k, v in m.items() if v is not None} for m in out["managers"]]
        return out


def _inches(w: Pathway) -> tuple[int, int]:
    return round(w.width_mm / 25.4), round(w.depth_mm / 25.4)


@dataclasses.dataclass(frozen=True)
class Block:
    """Where one SU stands: its number, ``row``, ``side`` (0 west) and its ``first`` and
    ``last`` positions from the corridor."""

    su: int
    row: int
    side: int
    first: int
    last: int

    @property
    def racks(self) -> int:
        return self.last - self.first + 1


@dataclasses.dataclass
class DealtHall:
    """A template filled with ``sus`` SUs of ``ra``: its ``layout`` (racks and trays), the
    rack each topology location stands in (``racks``), the ``topology`` with the spines put
    in their racks, the spine racks, each SU's ``blocks`` and the ``empty_positions`` left."""

    ra: str
    sus: int
    template: HallTemplate
    layout: Layout
    racks: dict[str, str]
    topology: Topology
    spine_racks: int
    blocks: list[Block]
    empty_positions: list[tuple[float, float]]


def _su_locations(topology, su: int) -> list[str]:
    locs = sorted({d.location for d in topology.devices if d.location.startswith(f"SU{su}-")})
    net = [x for x in locs if "NET" in x]
    spine = [x for x in locs if "SPINE" in x and x not in net]
    return net + spine + [x for x in locs if x not in net and x not in spine]


def deal(template: HallTemplate, ra: str, sus: int) -> DealtHall:
    """``template`` filled with ``sus`` SUs of the reference architecture ``ra``.

    Parameters
    ----------
    template
        The hall.
    ra
        The reference architecture's slug (``network.rail.superpod``).
    sus
        How many scalable units.

    Returns
    -------
    DealtHall
        The hall, its racks and trays, and where each SU stands.

    Raises
    ------
    ValueError
        If the SUs don't fit the compute positions.
    """
    from ...network.rail import superpod
    from ...spaces.floor import Floor, Layout, Pathway, rect
    from ...spaces.racks import Rack, rack_type
    from ..trays import switch_racks

    t = template
    topo = superpod(ra, sus)
    block = len(_su_locations(topo, 1))
    per_half = t.positions // block
    halves = [(r, s) for r in t.compute_rows for s in (0, 1)]
    if per_half == 0 or sus > per_half * len(halves):
        raise HallError(f"{sus} SUs of {block} racks don't fit {t.name}: it holds "
                         f"{per_half * len(halves)}")  # fmt: skip
    lay = Layout(Floor(t.name, rect(0, 0, t.width_mm, t.depth_mm), ceiling_mm=t.ceiling_mm))
    cab = rack_type(t.rack)
    racks: dict[str, str] = {}
    used = dict.fromkeys(halves, 0)
    blocks = []
    for su in range(1, sus + 1):
        r, s = halves[(su - 1) // per_half]
        first = used[r, s]
        for loc in _su_locations(topo, su):
            lay.place(Rack(cab, name=loc), *t.position(r, s, used[r, s]))
            racks[loc] = f"rack:{loc}"
            used[r, s] += 1
        blocks.append(Block(su, r, s, first, used[r, s] - 1))
    shared = defaultdict(list)
    for d in topo.devices:
        if not d.location.startswith("SU"):
            shared[d.location].append(d)
    per_rack = switch_racks(ra, sus).spines_per_rack
    where: dict[str, str] = {}
    k = 0
    for loc in sorted(shared):
        devs = shared[loc]
        n = math.ceil(len(devs) / per_rack)
        for j, dev in enumerate(devs):
            where[dev.name] = f"{loc}-{k + j * n // len(devs) + 1}"
        for j in range(n):
            name = f"{loc}-{k + j + 1}"
            if (k + j) // 2 >= t.positions:
                raise HallError(f"{t.name}'s network row can't hold {k + n} spine racks")
            lay.place(Rack(cab, name=name), *t.position(t.network_row, (k + j) % 2, (k + j) // 2))
            racks[name] = f"rack:{name}"
        k += n
    devices = [dataclasses.replace(d, location=where.get(d.name, d.location))
               for d in topo.devices]  # fmt: skip
    topo = dataclasses.replace(topo, devices=devices)
    rw, rd = (v * 25.4 for v in t.row_tray_in)
    bw, bd = (v * 25.4 for v in t.backbone_tray_in)
    if t.corridor_trays == 2:  # a tray along each edge of the corridor; rows tee into their side
        off = t.corridor_mm / 2 - bw / 2 - CORRIDOR_EDGE_MM  # off the rack line, so the end
        # rack's drop clears the row tee
        xs = (t.corridor_x_mm - off, t.corridor_x_mm + off)
    elif t.corridor_trays == 1:
        xs = (t.corridor_x_mm, t.corridor_x_mm)
    else:
        raise HallError(f"corridor_trays is 1 or 2, not {t.corridor_trays}")
    ends = ((t.wall_margin_mm, xs[0]), (xs[1], t.width_mm - t.wall_margin_mm))
    for r in range(t.rows):
        y = t.tray_y(r)
        for side, (x0, x1) in enumerate(ends):
            lay.pathways.append(Pathway(f"Row {r + 1}{'WE'[side]}", ((x0, y), (x1, y)), rw,
                                        depth_mm=rd, carrier=t.carrier))  # fmt: skip
    tie = t.tray_y(t.network_row) - t.row_pitch_mm / 2  # between the two, off the rows' tees
    stops = sorted([t.row_y(0) - 1500, *(t.tray_y(r) for r in range(t.rows)),
                    t.row_y(t.rows - 1) + t.rack_depth_mm + 1000]
                   + ([tie] if t.corridor_trays == 2 else []))  # fmt: skip
    sides = ("W", "E") if t.corridor_trays == 2 else ("",)
    radius = t.corridor_bend_radius_mm if t.corridor_trays == 2 else None
    for edge, x in zip(sides, xs, strict=False):
        for n, (y0, y1) in enumerate(itertools.pairwise(stops), 1):
            name = f"Backbone {edge} {n}" if edge else f"Backbone {n}"
            lay.pathways.append(Pathway(name, ((x, y0), (x, y1)), bw, depth_mm=bd,
                                        carrier=t.carrier, bend_radius_mm=radius))  # fmt: skip
    if t.corridor_trays == 2:
        lay.pathways.append(Pathway("Corridor tie", ((xs[0], tie), (xs[1], tie)), bw,
                                    depth_mm=bd, carrier=t.carrier,
                                    bend_radius_mm=radius))  # fmt: skip
    kinds = with_role_managers(t, topo, cab)
    for p in lay.racks:
        p.rack.rack_type = kinds[rack_role(p.rack.name)]
    empty = [t.position(r, s, i) for r, s in halves for i in range(used[r, s], t.positions)]
    return DealtHall(ra, sus, t, lay, racks, topo, k, blocks, empty)


def lane_share(ra: str, *, oob: bool = False) -> float:
    """Lane 1's share of a tray's cord area for ``ra``: the cluster (compute fabric) cords'
    area over theirs plus the front-end cords' and, with ``oob`` (a compute row where a row
    switch draws the out-of-band cords), the Cat6 out-of-band cords', per MW of IT load
    (``trays.fiber_scaling(ra).by_fabric``).

    >>> from ictdesign.planning.floor import lane_share
    >>> round(lane_share("dgx-gb300"), 2), round(lane_share("dgx-h100"), 2)
    (0.73, 1.0)
    """
    from ..trays import fiber_scaling

    area = {name: mm2 for name, _, mm2 in fiber_scaling(ra).by_fabric(oob_in_row=oob)}
    total = sum(area.values())
    return area["ml"] / total if total else 1.0


def _block_box(t: HallTemplate, b: Block) -> tuple[float, float, float, float]:
    xs = [t.position(b.row, b.side, i)[0] for i in (b.first, b.last)]
    y = t.row_y(b.row)
    return min(xs), y, max(xs) + t.rack_width_mm, y + t.rack_depth_mm


def pod_box(hall: DealtHall) -> tuple[float, float, float, float]:
    """The pod's extent (x0, y0, x1, y1): every rack the fabric stands, its SUs and their
    spine zone."""
    boxes = [p.box_mm for p in hall.layout.racks]
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))  # fmt: skip


def annotate(d: Drawing, hall: DealtHall, *, mw: float | None = None) -> Drawing:
    """Draw on ``d`` (a plan of ``hall.layout``) each SU's outline, number and length, the
    pod's width and depth (with its kW/m² when ``mw`` is given), the spine zone, the row
    pitch and the corridor. Returns ``d``."""
    from ...draw import Dim, Rect, Text

    t = hall.template
    ink = "#1d2430"
    for b in hall.blocks:
        x0, y0, x1, y1 = _block_box(t, b)
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill="none", stroke=ink, width=25.0,
                   layer="annotation/su", title=f"SU {b.su}"))  # fmt: skip
        d.add(Text((x0 + x1) / 2, y0 - 330, f"SU {b.su}", 260, color=ink, layer="annotation/su",
                   halo="#ffffff"))  # fmt: skip
        d.add(Dim(x0, y1, x1, y1, f"{b.racks} × {t.rack_width_mm:g} = {x1 - x0:,.0f}", -420,
                  layer="dimensions/su", size=150))  # fmt: skip
    x0, y0, x1, y1 = pod_box(hall)
    area = (x1 - x0) * (y1 - y0) / 1e6
    density = f", {mw * 1000 / area:,.0f} kW/m²" if mw else ""
    d.add(
        Dim(
            x0,
            y0 - 1900,
            x1,
            y0 - 1900,
            f"Pod: {x1 - x0:,.0f} ({hall.sus} SUs and their spine zone, {area:,.0f} m²{density})",
            500,
            layer="dimensions/pod",
            size=200,
        )
    )
    xp = t.width_mm - t.wall_margin_mm / 3
    d.add(Dim(xp, y0, xp, y1, f"Pod: {y1 - y0:,.0f}", 0, vertical=True,
              layer="dimensions/pod", size=200))  # fmt: skip
    for r in range(min(2, t.rows - 1)):
        d.add(Dim(t.wall_margin_mm / 2, t.row_y(r), t.wall_margin_mm / 2, t.row_y(r + 1),
                  f"Row pitch {t.row_pitch_mm:,.0f}", -200, vertical=True,
                  layer="dimensions/hall", size=150))  # fmt: skip
    ya = t.row_y(t.rows - 1) + t.rack_depth_mm
    half, label = t.corridor_mm / 2, f"Corridor {t.corridor_mm:,.0f}"
    d.add(Dim(t.corridor_x_mm - half, ya, t.corridor_x_mm + half, ya, label, -900,
              layer="dimensions/hall", size=150))  # fmt: skip
    net = [p.box_mm for p in hall.layout.racks if not p.rack.name.startswith("SU")]
    if net:
        nx0, ny0, nx1 = min(b[0] for b in net), min(b[1] for b in net), max(b[2] for b in net)
        d.add(Text((nx0 + nx1) / 2, ny0 - 330, f"Spine zone: {len(net)} racks", 260, color=ink,
                   layer="annotation/su", halo="#ffffff"))  # fmt: skip
        d.add(Dim(nx0, ny0 + t.rack_depth_mm, nx1, ny0 + t.rack_depth_mm, f"{nx1 - nx0:,.0f}",
                  -420, layer="dimensions/su", size=150))  # fmt: skip
    return d


def check(template: HallTemplate) -> list[Problem]:
    """The design conventions a hall study follows, as warnings: fill past the limit, an
    corridor too narrow for the backbone's swept fittings, a corridor under 6 ft or without a
    tray along each edge, more tray tiers than a row or
    backbone should need, and a tray that isn't wire basket.

    Parameters
    ----------
    template
        The hall.

    Returns
    -------
    list[Problem]
        One warning for each convention the template breaks.
    """
    t = template
    out = []
    if t.fill_limit_pct > 50 or t.initial_fill_pct > t.fill_limit_pct:
        out.append(
            Problem(
                "hall-fill",
                f"Fill {t.initial_fill_pct:g} % initial and "
                f"{t.fill_limit_pct:g} % at most: the convention is 25 % and 50 %.",
                ("initial_fill_pct", "fill_limit_pct"),
                "warning",
                CONVENTION,
            )
        )
    bw = t.backbone_tray_in[0] * 25.4
    need = (2 * (bw + t.corridor_bend_radius_mm + CORRIDOR_EDGE_MM) if t.corridor_trays == 2
            else 2 * FITTING_CLEARANCE_MM)  # fmt: skip
    if t.corridor_mm < need:
        what = ("two trays, their tees and the tie between them" if t.corridor_trays == 2
                else "the backbone's swept crosses")  # fmt: skip
        out.append(
            Problem(
                "fitting-clearance",
                f"{what.capitalize()} need a {need:,.0f} mm corridor; "
                f"this one is {t.corridor_mm:,.0f}.",
                ("corridor_mm", "corridor_bend_radius_mm"),
                "warning",
                CONVENTION,
            )
        )
    if t.corridor_mm < CORRIDOR_MM - 1:
        out.append(
            Problem(
                "corridor",
                f"A {t.corridor_mm:,.0f} mm corridor: the convention is at least "
                f"{CORRIDOR_MM:,.0f} mm (6 ft).",
                ("corridor_mm",),
                "warning",
                CONVENTION,
            )
        )
    if t.row_pitch_mm - t.rack_depth_mm < CORRIDOR_MM - 1:
        out.append(
            Problem(
                "row-aisle",
                f"{t.row_pitch_mm - t.rack_depth_mm:,.0f} mm aisles between rows: the "
                f"convention is at least {CORRIDOR_MM:,.0f} mm (6 ft).",
                ("row_pitch_mm", "rack_depth_mm"),
                "warning",
                CONVENTION,
            )
        )
    for field, levels, most in (("row_tray_tiers", t.row_tray_tiers, 1),
                                ("backbone_tray_tiers", t.backbone_tray_tiers, 2)):  # fmt: skip
        if levels > most:
            fix = "split the route" if levels > 3 else "add a path or a wider tray first"
            out.append(
                Problem(
                    "tray-tiers",
                    f"{levels} tray tiers on the "
                    f"{field.split('_')[0]}: it should need {most} at most; {fix}.",
                    (field,),
                    "warning",
                    CONVENTION,
                )
            )
    if t.carrier != "basket":
        out.append(
            Problem(
                "tray-carrier",
                f"{t.carrier} tray: the hall study uses wire basket.",
                ("carrier",),
                "warning",
                CONVENTION,
            )
        )
    return out
