"""Pods, MDAs and cable trays put onto rows fitted to a room (#994).

``planning.floor.rows`` finds where cabinets can stand. This deals them out, under these words:

* A **main corridor** has a row on each side. Rows come in pairs, so a plan needs an even number.
* A **pod** is the scalable units (SUs) that share one compute fabric. It takes both rows beside
  one main corridor, over as many lines in a row as its cabinets need.
* An SU's cabinets stand side by side in one row. The pod's **network racks** stand nearest the
  main corridor, spread over its rows.
* An **MDA** takes the positions nearest the middle main corridors. Its lines hold nothing else.
* A **row tray** runs over each row in use, a **backbone tray** along each main corridor, and
  **cross trays** join the backbone trays: over an aisle, or over the way along a wall. A **row
  crossing** (``PodPlan.with_row_crossing``) joins the row trays of a pod between the rows' ends.

``pod_plans`` tries every line an MDA can start on, and gives the plans with the most pods first.
For each it deals as many pods as those rows hold: taking lines in order, each pod as few as it
can, leaves none out. No cable is routed yet, so a tray here may still be too full.
A how-to guide,
[Deal pods, MDAs and trays onto the rows](https://docs.ictdesign.dev/howto/pods-and-trays/), goes
with it.

>>> from ictdesign.planning.floor.rows import Room, Spacing, row_plans
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> rows = row_plans(Room(20_000, 20_000), sizes, pairs=True, worth=racks.worth)[0]
>>> plan = pod_plans(rows, racks)[0]
>>> [(p.number, p.corridor, p.lines) for p in plan.pods], [m.lines for m in plan.mdas]
([(1, 0, (0, 1)), (2, 0, (3, 4))], [(2,)])
>>> [t.name for t in plan.pathways()][:3]
['Corridor 1 backbone tray', 'Row 1 tray', 'Row 2 tray']
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from itertools import product
from string import ascii_uppercase

from ...pathways.components import sweep_radius
from ...spaces.floor import Layout, Pathway, PlacedRack, RackGroup, RackRole, Space
from ...spaces.rack_views import frame
from ...spaces.racks import Rack
from .rows import RowPlan, _slug
from .rules import RuleError

__all__ = ["Mda", "Pod", "PodCabinet", "PodPlan", "PodRacks", "PodTrays", "RowCrossing",
           "pod_plans"]  # fmt: skip

Box = tuple[float, float, float, float]
Span = tuple[float, float]
IN = 25.4
AISLES = 2  # an MDA is reached from both sides: a cross tray each


@dataclass(frozen=True, slots=True)
class PodRacks:
    """What a pod and an MDA are made of. ``su`` names the cabinets of one SU in the order they
    stand, from the main corridor outward; a pod has ``sus`` of them and shares ``network`` racks,
    each kind with how many. There are ``mdas`` MDAs of ``mda`` racks."""

    su: tuple[str, ...]
    sus: int
    network: tuple[tuple[str, int], ...] = ()
    mda: int = 16
    mdas: int = 2

    def __post_init__(self):
        if not self.su or self.sus < 1:
            raise RuleError("A pod needs at least one SU, and an SU at least one cabinet.")
        if len(set(self.su)) < len(self.su) or len(dict(self.network)) < len(self.network):
            raise RuleError("Each cabinet of an SU, and each kind of network rack, needs its own "
                            "name.")  # fmt: skip
        if any(n < 1 for _, n in self.network) or self.mdas < 0 or (self.mdas and self.mda < 1):
            raise RuleError("Give at least one of each kind of network rack and MDA rack.")

    @property
    def network_racks(self) -> int:
        """The network racks one pod's SUs share."""
        return sum(n for _, n in self.network)

    @property
    def racks(self) -> int:
        """The cabinets of one pod."""
        return self.sus * len(self.su) + self.network_racks

    def worth(self, cabinets: int) -> float:
        """What a row of so many cabinets is worth to ``rows.fit_rows``: the whole SUs it holds,
        and a little less than an SU's cabinet is worth for each position left over, where a network
        rack can stand. So a whole SU always counts for more than the loose positions."""
        return cabinets // len(self.su) + 0.8 * (cabinets % len(self.su)) / len(self.su)


@dataclass(frozen=True, slots=True)
class PodTrays:
    """The trays to lay: the width and depth in inches of the row, backbone and cross trays, what
    they are made of (``carrier``, as ``spaces.floor.Pathway`` takes it) and the height of their
    undersides. ``cross_trays`` is how many have to join the backbone trays, ``straight_mm`` the
    straight piece kept between two fittings, and ``gap_mm`` what a tray keeps from a column."""

    row_in: tuple[float, float] = (24, 6)
    backbone_in: tuple[float, float] = (30, 6)
    cross_in: tuple[float, float] = (30, 6)
    carrier: str = "basket"
    elevation_mm: float = 2700.0
    cross_trays: int = AISLES
    straight_mm: float = 50.0
    gap_mm: float = 50.0

    def __post_init__(self):
        if self.cross_trays not in (1, 2):
            raise RuleError("One or two cross trays join the backbone trays.")

    def fittings_mm(self, one_in: tuple[float, float], two_in: tuple[float, float]) -> float:
        """The least distance between the centers of two trays that meet a third, wider or as
        wide, at a tee or a cross each: both fittings' reach and a straight piece."""
        reach = 0.0
        for size in (one_in, two_in):
            w = max(size, self.backbone_in)
            tray = Pathway("", ((0, 0), (1, 0)), w[0] * IN, depth_mm=w[1] * IN,
                           carrier=self.carrier)  # fmt: skip
            reach += sweep_radius(tray)[0] + tray.width_mm / 2
        return reach + self.straight_mm


@dataclass(frozen=True, slots=True)
class Pod:
    """A pod: its ``number`` from 1, its main ``corridor`` and its ``lines``, both from 0 as the
    plan numbers them."""

    number: int
    corridor: int
    lines: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Mda:
    """A main distribution area: its ``letter``, its main ``corridor`` and its ``lines``."""

    letter: str
    corridor: int
    lines: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class RowCrossing:
    """A tray across the rows of one pod, between their ends: the ``pod``, the ``side`` of its
    main corridor (0 or 1) and where its center runs along the rows."""

    pod: int
    side: int
    x_mm: float


@dataclass(frozen=True, slots=True)
class PodCabinet:
    """A cabinet and what it is: its ``name`` (``P01-SU03-R2``, ``P01-CORE4``, ``MDA-A-01``), its
    ``kind`` (the name in ``PodRacks``, or ``MDA``), its ``pod`` and ``su`` (0 when it has none),
    its ``line``, ``row`` and ``place`` in the plan, and its footprint in the rows' frame."""

    name: str
    kind: str
    pod: int
    su: int
    line: int
    row: int
    place: int
    box: Box


Spot = tuple[int, int, int, Box]  # line, row, place, footprint: as RowPlan.positions gives them


@dataclass(frozen=True)
class PodPlan:
    """``pods``, ``mdas`` and trays on a plan's ``rows``. ``cross_mm`` holds the centers of the
    cross trays across the lines. Numbers are the row plan's own, so a mirrored hall's pods and
    MDAs are numbered as the mirror image of the first's."""

    rows: RowPlan
    racks: PodRacks
    trays: PodTrays
    pods: tuple[Pod, ...]
    mdas: tuple[Mda, ...]
    cross_mm: tuple[float, ...] = ()
    crossings: tuple[RowCrossing, ...] = ()

    @property
    def sus(self) -> int:
        """How many SUs it holds."""
        return len(self.pods) * self.racks.sus

    @property
    def open(self) -> int:
        """The positions left empty: room for storage, management or spares."""
        return self.rows.cabinets - len(self.cabinets())

    def cabinets(self) -> list[PodCabinet]:
        """Every cabinet: the MDAs', then each pod's network racks and SUs."""
        spots, center = _spots(self.rows), _centers(self.rows)
        out = []
        for m in self.mdas:
            near = _nearest(spots, m.corridor, m.lines, center[m.corridor])[: self.racks.mda]
            out += [PodCabinet(f"MDA-{m.letter}-{i:02d}", "MDA", 0, 0, *s)
                    for i, s in enumerate(near, 1)]  # fmt: skip
        for p in self.pods:
            out += _fill(self.racks, p, spots)
        return out

    def pathways(self) -> list[Pathway]:
        """The trays, in the building's coordinates: each main corridor's backbone tray and the
        row trays that meet it, each named after its row, then the cross trays and the row
        crossings. A row tray runs over its whole row."""
        t, rows = self.trays, self.rows
        center, tray, ends = _centers(rows), _tray_lines(rows), _row_spans(rows)
        lines: dict[int, set[int]] = {}
        areas: tuple[Pod | Mda, ...] = (*self.pods, *self.mdas)
        for area in areas:
            lines.setdefault(area.corridor, set()).update(area.lines)
        out = []
        for m, used in sorted(lines.items()):
            x = center[m]
            across = [*(tray[n] for n in used), *self.cross_mm]
            if min(across) < max(across):
                out.append(self._tray(f"Corridor {m + 1} backbone tray", (x, min(across)),
                                      (x, max(across)),
                                      t.backbone_in))  # fmt: skip
            for n, side in product(sorted(used), (0, 1)):
                far = max(ends[2 * m + side], key=lambda v: abs(v - x))
                out.append(self._tray(f"Row {rows.row_number(n, 2 * m + side)} tray", (x, tray[n]),
                                      (far, tray[n]), t.row_in))  # fmt: skip
        xs = [center[m] for m in lines]
        for i, y in enumerate(self.cross_mm, 1):
            out.append(self._tray(f"Cross tray {i}", (min(xs), y), (max(xs), y), t.cross_in))
        for c in self.crossings:
            ys = [tray[n] for n in self.pods[c.pod - 1].lines]
            out.append(self._tray(f"Pod {c.pod} row crossing {'AB'[c.side]}", (c.x_mm, min(ys)),
                                  (c.x_mm, max(ys)), t.row_in))  # fmt: skip
        return out

    def _tray(self, name: str, a: Span, b: Span, size_in: tuple[float, float]) -> Pathway:
        x0, y0, *_ = self.rows.room.in_building((*a, *a))
        x1, y1, *_ = self.rows.room.in_building((*b, *b))
        return Pathway(name, ((x0, y0), (x1, y1)), round(size_in[0] * IN, 1),
                       elevation_mm=self.trays.elevation_mm, depth_mm=round(size_in[1] * IN, 1),
                       carrier=self.trays.carrier)  # fmt: skip

    def with_row_crossing(self, pod: int, side: int) -> PodPlan:
        """The plan with a tray across a pod's rows on one side of its main corridor, as near the
        middle of the rows as it fits: a second way between those rows, off the backbone tray.

        Parameters
        ----------
        pod
            The pod's number.
        side
            0 for the rows before the main corridor, 1 for those after it.

        Returns
        -------
        PodPlan
            A copy with the crossing.

        Raises
        ------
        RuleError
            There is no such pod or side, the pod has one line, the crossing is there already, or
            no place leaves room for its fittings and clears the columns.
        """
        if not 1 <= pod <= len(self.pods) or side not in (0, 1):
            raise RuleError(f"There is no pod {pod} with a side {side}.")
        p, t, rows = self.pods[pod - 1], self.trays, self.rows
        if len(p.lines) < 2:
            raise RuleError(f"Pod {pod} has one line of rows, so there is nothing to join.")
        if any((c.pod, c.side) == (pod, side) for c in self.crossings):
            raise RuleError(f"Pod {pod} already has a row crossing on that side.")
        x, (a, b) = _centers(rows)[p.corridor], _row_spans(rows)[2 * p.corridor + side]
        ys = [_tray_lines(rows)[n] for n in p.lines]
        half, off = t.row_in[0] * IN / 2, t.fittings_mm(t.row_in, t.backbone_in)
        # past the backbone tray's fittings at one end, its own at the other
        own = t.fittings_mm(t.row_in, t.row_in) / 2
        lo, hi = (a + own, min(b, x - off)) if a < x else (max(a, x + off), b - own)
        y0, y1 = min(ys) - half - t.gap_mm, max(ys) + half + t.gap_mm
        shut = [(c[0], c[2]) for c in rows.room.columns if c[1] < y1 and c[3] > y0]
        at = _clear(lo, hi, (a + b) / 2, half + t.gap_mm, shut)
        if at is None:
            raise RuleError(f"Pod {pod} has no place for a row crossing on that side: columns or "
                            "the backbone tray's fittings are in its way everywhere.")  # fmt: skip
        return replace(self, crossings=(*self.crossings, RowCrossing(pod, side, at)))

    def place(self, layout: Layout, rack: Rack, *, prefix: str = "") -> Layout:
        """The layout with every cabinet, tray, pod and MDA on it, to draw, check or export with
        ``spaces.floor``. Each cabinet has its own name, its row as its group and its part as its
        role; each pod and MDA is a space.

        Parameters
        ----------
        layout
            The layout the room came from. It is left as it is.
        rack
            The cabinet to stand in each position.
        prefix
            What goes before every name, such as ``"H2 "``, to tell two halls on one layout apart.

        Returns
        -------
        Layout
            A copy of the layout with these after its own.

        Raises
        ------
        RuleError
            The cabinet is not the size the rows were fitted for, or a name is taken.
        """
        f, rows = frame(rack.rack_type), self.rows
        if (f.width_mm, f.depth_mm) != rows.spacing.cabinet_mm:
            wide, depth = rows.spacing.cabinet_mm
            raise RuleError(f"The rows are for cabinets of {wide} by {depth} mm; {rack.label} is "
                            f"{f.width_mm:g} by {f.depth_mm:g} mm.")  # fmt: skip
        cabinets = self.cabinets()
        trays = [replace(w, name=prefix + w.name) for w in self.pathways()]
        there = {p.rack.name for p in layout.racks} | {w.name for w in layout.pathways}
        new = [prefix + c.name for c in cabinets] + [w.name for w in trays]
        if taken := sorted(there & set(new)):
            raise RuleError(f"The layout already has a {taken[0]}: pass a prefix for these.")
        x0, y0, x1, y1 = rows.room.in_building((0, 0, rows.room.length_mm, rows.room.width_mm))
        whole = next((s for s in layout.spaces if s.kind == "computer-room"
                      and s.holds((x0 + 1, y0 + 1, x1 - 1, y1 - 1))), None)  # fmt: skip
        areas: dict[tuple[str, int], Space] = {}
        for m in self.mdas:
            areas["MDA", ord(m.letter)] = Space("mda", f"{prefix}MDA {m.letter}",
                                                self._outline(m), parent=whole)  # fmt: skip
        first = next(iter(areas.values()), None)
        for p in self.pods:
            areas["pod", p.number] = Space("eda", f"{prefix}Pod {p.number}", self._outline(p),
                                           parent=whole, served_by=first)  # fmt: skip
        ways = ("west", "east") if rows.room.turned else ("north", "south")
        lines = _lines(rows)
        placed = []
        for c in cabinets:
            x, y, *_ = rows.room.in_building(c.box)
            row = f"{prefix}Row {rows.row_number(c.line, c.row)}"
            area = areas["pod", c.pod] if c.pod else areas["MDA", ord(c.name.split("-")[1])]
            role = MDA_ROLE if not c.pod else SU_ROLE if c.su else NETWORK_ROLE
            placed.append(PlacedRack(replace(rack, name=prefix + c.name), x, y,
                                     ways[lines[c.line].front > 0], RackGroup(_slug(row), row),
                                     role, space=area))  # fmt: skip
        return replace(layout, racks=[*layout.racks, *placed],
                       pathways=[*layout.pathways, *trays],
                       spaces=[*layout.spaces, *areas.values()])  # fmt: skip

    def _outline(self, area: Pod | Mda) -> tuple[tuple[float, float], ...]:
        lines, spans = _lines(self.rows), _row_spans(self.rows)
        ys = [lines[n].y_mm for n in area.lines]
        xs = [v for side in (0, 1) for v in spans[2 * area.corridor + side]]
        a, b, c, d = self.rows.room.in_building(
            (min(xs), min(ys), max(xs), max(ys) + self.rows.spacing.cabinet_mm[1])
        )
        return ((a, b), (c, b), (c, d), (a, d))


MDA_ROLE = RackRole("mda", "MDA", "#2a78d6")
NETWORK_ROLE = RackRole("network", "Network", "#eda100")
SU_ROLE = RackRole("su", "Scalable unit", "#1baf7a")


# --- the row plan, as it numbers itself ----------------------------------------------------


def _lines(plan: RowPlan):
    return plan.lines[::-1] if plan.lines_from_far else plan.lines


def _tray_lines(plan: RowPlan) -> list[float]:
    """The center of the tray over each line."""
    near, far = plan.spacing.tray_mm
    off, depth = (near + far) / 2, plan.spacing.cabinet_mm[1]
    return [x.y_mm + (off if x.front < 0 else depth - off) for x in _lines(plan)]


def _row_spans(plan: RowPlan) -> list[Span]:
    """Where each row starts and ends along the lines."""
    wide = plan.spacing.cabinet_mm[0]
    out: list[Span] = [(r.x_mm, r.x_mm + r.cabinets * wide) for r in plan.rows]
    return out[::-1] if plan.rows_from_far else out


def _centers(plan: RowPlan) -> list[float]:
    """Where each main corridor's backbone tray runs: the middle of its widest strip with no
    column. Of two as wide, the one nearest its first row."""
    spans, out = _row_spans(plan), []
    for m in range(len(spans) // 2):
        one, two = spans[2 * m], spans[2 * m + 1]
        lo, hi = min(one[1], two[1]), max(one[0], two[0])
        strips: list[Span] = []
        x: float = lo
        for a, b in sorted({(c[0], c[2]) for c in plan.room.columns if c[0] < hi and c[2] > lo}):
            strips.append((x, a))
            x = max(x, b)
        strips.append((x, hi))
        if plan.rows_from_far:
            strips.reverse()
        widest = max(strips, key=lambda s: s[1] - s[0])
        out.append((widest[0] + widest[1]) / 2)
    return out


def _spots(plan: RowPlan) -> dict[tuple[int, int], list[Spot]]:
    """The positions of each line and row, from the main corridor outward."""
    out: dict[tuple[int, int], list[Spot]] = {
        (n, r): [] for n in range(len(plan.lines)) for r in range(len(plan.rows))
    }
    for s in plan.positions():
        out[s[0], s[1]].append(s)
    return {k: v if k[1] % 2 else v[::-1] for k, v in out.items()}


def _nearest(spots: dict[tuple[int, int], list[Spot]], corridor: int, lines: Iterable[int],
             center: float) -> list[Spot]:  # fmt: skip
    """The positions of some lines beside a main corridor, nearest its backbone tray first."""
    found = [s for n in lines for side in (0, 1) for s in spots[n, 2 * corridor + side]]
    return sorted(found, key=lambda s: (abs((s[3][0] + s[3][2]) / 2 - center), s[0], s[1]))


# --- dealing -------------------------------------------------------------------------------


def _holds(racks: PodRacks, spots, corridor: int, lines: Sequence[int]) -> bool:
    """Whether these lines beside a main corridor hold a pod."""
    long = [len(spots[n, 2 * corridor + side]) for n in lines for side in (0, 1)]
    return sum(k // len(racks.su) for k in long) >= racks.sus and sum(long) >= racks.racks


def _deal(racks: PodRacks, spots, corridor: int, lines: Iterable[int]) -> list[tuple[int, ...]]:
    """Lines in order, cut into pods as soon as each is whole."""
    out, now = [], []
    for n in lines:
        now.append(n)
        if _holds(racks, spots, corridor, now):
            out.append(tuple(now))
            now = []
    return out


def _fill(racks: PodRacks, pod: Pod, spots: dict[tuple[int, int], list[Spot]]
          ) -> list[PodCabinet]:  # fmt: skip
    """A pod's cabinets. Every row takes the whole SUs it holds; those the pod doesn't need are
    left out nearest its middle, and the network racks share out what is left."""
    rows = [(n, 2 * pod.corridor + side) for n in pod.lines for side in (0, 1)]
    mid = (pod.lines[0] + pod.lines[-1]) / 2
    central = sorted(rows, key=lambda r: (abs(r[0] - mid), r))
    size = len(racks.su)
    sus = {r: len(spots[r]) // size for r in rows}
    extra = sum(sus.values()) - racks.sus
    for r in central:
        drop = min(extra, sus[r])
        sus[r] -= drop
        extra -= drop
    spare = {r: len(spots[r]) - size * sus[r] for r in rows}
    net = dict.fromkeys(rows, 0)
    for _ in range(racks.network_racks):
        r = min((r for r in central if net[r] < spare[r]), key=lambda r: net[r])
        net[r] += 1
    # the kinds mixed evenly, so that no row holds all of one
    kinds = [k for _, _, k in sorted(((i + 0.5) / n, at, k)
             for at, (k, n) in enumerate(racks.network) for i in range(n))]  # fmt: skip
    seats = [s for r in rows for s in spots[r][: net[r]]]
    count = dict.fromkeys(kinds, 0)
    out, p = [], pod.number
    for k, s in zip(kinds, seats, strict=True):
        count[k] += 1
        out.append(PodCabinet(f"P{p:02d}-{k}{count[k]}", k, p, 0, *s))
    su = 0
    for r in rows:
        free = iter(spots[r][net[r] :])
        for _ in range(sus[r]):
            su += 1
            out += [PodCabinet(f"P{p:02d}-SU{su:02d}-{k}", k, p, su, *next(free))
                    for k in racks.su]  # fmt: skip
    return out


# --- trays ---------------------------------------------------------------------------------


def _clear(lo: float, hi: float, want: float, off: float, columns: Iterable[Span]) -> float | None:
    """The place from ``lo`` to ``hi`` nearest ``want`` at least ``off`` from every column."""
    if lo > hi:
        return None
    shut = [(a - off, b + off) for a, b in columns]
    at = [min(max(want, lo), hi), lo, hi, *(v for s in shut for v in s)]
    good = [v for v in at if lo <= v <= hi and not any(a < v < b for a, b in shut)]
    return min(good, key=lambda v: (abs(v - want), v), default=None)


def _cross_places(plan: RowPlan, trays: PodTrays) -> list[float | None]:
    """Where a cross tray fits before the first line, between each two and after the last (None
    where it doesn't), in the order the plan numbers its lines. It hangs clear of every cabinet,
    the row trays' fittings and the columns between the first and the last backbone tray."""
    room, depth, center = plan.room, plan.spacing.cabinet_mm[1], _centers(plan)
    half = trays.cross_in[0] * IN / 2
    off = trays.fittings_mm(trays.cross_in, trays.row_in)
    x0, x1 = min(center) - half - trays.gap_mm, max(center) + half + trays.gap_mm
    shut = [(c[1], c[3]) for c in room.columns if c[0] < x1 and c[2] > x0]
    tray = _tray_lines(replace(plan, lines_from_far=False))
    out: list[float | None] = []
    for n in range(len(plan.lines) + 1):
        lo, hi = trays.gap_mm + half, room.width_mm - trays.gap_mm - half
        a, b = 0, room.width_mm
        if n:
            a = plan.lines[n - 1].y_mm + depth
            lo = max(a + half, tray[n - 1] + off)
        if n < len(plan.lines):
            b = plan.lines[n].y_mm
            hi = min(b - half, tray[n] - off)
        out.append(_clear(lo, hi, (a + b) / 2, half + trays.gap_mm, shut))
    return out[::-1] if plan.lines_from_far else out


def _crosses(places: Sequence[float | None], mdas: Sequence[Mda], lines: int,
             count: int) -> tuple[float, ...] | None:  # fmt: skip
    """The cross trays nearest either side of the MDAs (of the middle line when there are none).
    None when there are not as many as there have to be."""
    first = min((m.lines[0] for m in mdas), default=lines // 2)
    last = max((m.lines[-1] for m in mdas), default=lines // 2 - 1)
    before = [y for y in places[: first + 1] if y is not None][-1:]
    after = [y for y in places[last + 1 :] if y is not None][:1]
    found = [*before, *after]
    if count == 1 and len(found) == 2:
        near = [abs(i - (first + last + 1) / 2) for y in found for i in [places.index(y)]]
        found = [found[near[1] < near[0]]]
    return tuple(found) if len(found) == count else None


# --- everything together -------------------------------------------------------------------


def pod_plans(rows: RowPlan, racks: PodRacks, trays: PodTrays | None = None, *,
              mda_lines: Sequence[int] = (1, 2)) -> list[PodPlan]:  # fmt: skip
    """Pods, MDAs and trays on a plan's rows, for every place the MDAs can have.

    Parameters
    ----------
    rows
        The rows, from ``rows.row_plans(..., pairs=True, worth=racks.worth)``.
    racks
        What a pod and an MDA are made of.
    trays
        The trays to lay; ``PodTrays()`` by default.
    mda_lines
        How many lines an MDA may take, each tried.

    Returns
    -------
    list[PodPlan]
        The plans, the most pods first, then the fewest lines and the most central place for the
        MDAs. It has the MDAs side by side on every line that suits both, and each where its own
        main corridor holds the most pods.

    Raises
    ------
    RuleError
        Nothing fits. The message says why.
    """
    t = trays or PodTrays()
    count, halls = len(rows.lines), len(rows.rows) // 2
    near, far = rows.spacing.tray_mm
    if len(rows.rows) % 2 or not halls:
        raise RuleError(f"Pods stand in pairs of rows, and this plan has {len(rows.rows)} rows a "
                        "line: ask row_plans for pairs=True.")  # fmt: skip
    if t.row_in[0] * IN > far - near:
        raise RuleError(f"A row tray {t.row_in[0]:g} in wide is wider than the {far - near} mm "
                        "the rows keep clear for it (Spacing.tray_mm).")  # fmt: skip
    if halls < racks.mdas:
        raise RuleError(f"{racks.mdas} MDAs need a main corridor each, and the room has {halls}.")
    spots, center = _spots(rows), _centers(rows)
    beside = sorted(sorted(range(halls), key=lambda m: (abs(m - (halls - 1) / 2), m))[: racks.mdas])
    whole = {m: _deal(racks, spots, m, range(count)) for m in range(halls) if m not in beside}
    starts: dict[tuple[int, int, int], list[tuple[int, ...]]] = {}  # corridor, lines, first line
    for m, long in product(beside, sorted(set(mda_lines))):
        for a in range(count - long + 1):
            keep = range(a, a + long)
            if len(_nearest(spots, m, keep, center[m])) >= racks.mda:
                starts[m, long, a] = [*_deal(racks, spots, m, range(a)),
                                      *_deal(racks, spots, m, range(a + long, count))]  # fmt: skip
    choices: dict[tuple[tuple[int, int], ...], None] = {}  # (lines, first line) of each MDA
    for long in sorted(set(mda_lines)):
        may = [[a for a in range(count - long + 1) if (m, long, a) in starts] for m in beside]
        if not all(may):
            continue
        choices |= dict.fromkeys(((long, a),) * len(beside) for a in may[0]
                                 if all(a in x for x in may)) if beside else {(): None}  # fmt: skip
        middle = (count - long) / 2
        choices[tuple((long, min(x, key=lambda a: (-len(starts[m, long, a]), abs(a - middle), a)))
                      for m, x in zip(beside, may, strict=True))] = None  # fmt: skip
    if not choices:
        raise RuleError(f"No {' or '.join(map(str, sorted(set(mda_lines))))} lines beside the "
                        f"middle corridors have {racks.mda} positions for an MDA.")  # fmt: skip
    places, out, shut = _cross_places(rows, t), [], False
    for choice in choices:
        taken = zip(beside, choice, strict=True)
        mdas = tuple(Mda(ascii_uppercase[i], m, tuple(range(a, a + long)))
                     for i, (m, (long, a)) in enumerate(taken))  # fmt: skip
        dealt = dict(whole)
        dealt.update({m: starts[m, long, a] for m, (long, a) in zip(beside, choice, strict=True)})
        found = [(m, x) for m in range(halls) for x in dealt[m]]
        if not found:
            continue
        cross: tuple[float, ...] | None = ()
        if len({m for m, _ in found} | set(beside)) > 1:
            cross = _crosses(places, mdas, count, t.cross_trays)
        if cross is None:
            shut = True
            continue
        pods = tuple(Pod(n, m, x) for n, (m, x) in enumerate(found, 1))
        out.append(PodPlan(rows, racks, t, pods, mdas, cross))
    if not out and shut:
        raise RuleError(f"No aisle beside the MDAs has room for a cross tray {t.cross_in[0]:g} in "
                        "wide, its fittings and the columns: allow a wider aisle, or one cross "
                        "tray.")  # fmt: skip
    if not out:
        raise RuleError(f"No main corridor holds a pod: it takes {racks.sus} SUs of "
                        f"{len(racks.su)} cabinets, each in one row, and {racks.network_racks} "
                        "network racks beside the MDAs' own lines.")  # fmt: skip

    def rank(p: PodPlan):
        off = sum(abs(m.lines[0] + m.lines[-1] - count + 1) for m in p.mdas)
        return -len(p.pods), sum(len(m.lines) for m in p.mdas), off, [m.lines for m in p.mdas]

    return sorted(out, key=rank)
