"""The order of work on a raised floor in a room that stays live (#1140): which panels to lift, in
what order, and how many can be open at once before the racks that stay on lose air.

``floor_work`` compares the floor as it is with the floor to end with, and puts the work in steps:

1. **grid**: clamp the bonding grid, under everything else.
2. **runs**: lay the new trays, the lowest first, a few panels at a time.
3. **panels**: lay the panels the equipment rolls over, one at a time.
4. **cabinets**: set the cabinets, each after the last one that has to roll over its cut panels.
5. **finish**: lay what is left, such as airflow panels, when the new cabinets start up.

A panel that is up lets out far more air than an airflow panel does, so ``LiveAir`` says how many
may be open before the racks that stay on get less than they need. It takes the cooling units to
blow the same air as before, and what they have to spare: then the pressure under the whole floor
falls, and every panel's air with it.

>>> from ictdesign.spaces.floor import Grid, Pathway, rect
>>> from ictdesign.spaces.raised_floor import RaisedFloor
>>> floor = RaisedFloor(rect(0, 0, 6000, 3600), Grid(pitch_mm=600))
>>> tray = Pathway("Row 9", ((0, 1500), (6000, 1500)), 300, -300, "underfloor")
>>> work = floor_work(floor, floor, runs=[tray], air=LiveAir(100_000, keep_share=0.9))
>>> work.most_open, work.limit
(3, 'the air')
>>> for step in work.steps:
...     print(step.number, step.what, *step.tiles)
1 Lay Row 9, section 1 of 4 AA03 AB03 AC03
2 Lay Row 9, section 2 of 4 AD03 AE03 AF03
3 Lay Row 9, section 3 of 4 AG03 AH03 AI03
4 Lay Row 9, section 4 of 4 AJ03

This is a plan to go over with the floor's maker and with whoever runs the room, who may allow fewer
open panels, or lift some of them only themselves.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from itertools import combinations, pairwise
from typing import TYPE_CHECKING

from ..geometry.plan import Box, bounding_box, boxes_overlap
from ..precision import at_least, fmt, round_down
from ..problems import Problem
from .floor import Pathway
from .raised_floor import RaisedFloor, RaisedFloorError, floor_rule, framing_plan, panel
from .raised_floor_access import Moving, Way, _some, _tiles_under
from .raised_floor_airflow import Airflow, floor_air_m3_per_h, opening_m3_per_h

if TYPE_CHECKING:
    from ..draw import Drawing
    from .raised_floor_bonding import BondingGrid

__all__ = ["LiveAir", "WorkStep", "FloorWork", "floor_work", "work_plan"]

_LIFT = "data/raised_floors.toml: open-panels-most (needs validation, #1140)"
# what each kind of step looks like on the plan, and is called in its key
_LOOKS = {
    "grid": ("Clamp the bonding grid", "#fefcbf"),
    "runs": ("Lift to lay a tray", "#feebc8"),
    "panels": ("Change before the cabinets come in", "#c6f0dd"),
    "cabinet": ("Change right before its cabinet", "#e9d8fd"),
    "finish": ("Change last", "#bee3f8"),
}


# --- the air -------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class LiveAir:
    """The air a live floor needs while it is worked on.

    Parameters
    ----------
    supply_m3_per_h
        What the cooling units blow under the whole floor now, at its pressure.
    keep_share
        The least share of their air now that the racks that stay on can do with, up to 1.
    spare_m3_per_h
        What the units can blow on top of it, when they turn up by themselves to hold the pressure.
    pressure_pa
        The pressure under the floor now; the ``plenum-pressure-pa`` rule when left out.
    """

    supply_m3_per_h: float
    keep_share: float = 1.0
    spare_m3_per_h: float = 0.0
    pressure_pa: float | None = None

    def __post_init__(self) -> None:
        if not (0 < self.supply_m3_per_h < math.inf and 0 <= self.spare_m3_per_h < math.inf):
            raise RaisedFloorError("The cooling units blow more than 0 m³/h, and have 0 or more to "
                                   "spare.")  # fmt: skip
        if not 0 < self.keep_share <= 1:
            raise RaisedFloorError(f"{self.keep_share:g} is no share of the air to keep: "
                                   "give one over 0, up to 1.")  # fmt: skip

    @classmethod
    def of(cls, found: Airflow, *, spare_m3_per_h: float = 0.0) -> LiveAir:
        """The air of a floor as ``check_airflow`` found it: what its cooling units supply, and the
        share that the aisle with the least to spare needs.

        Parameters
        ----------
        found
            The air of the whole live floor, before the work.
        spare_m3_per_h
            What the cooling units can blow on top of it.

        Returns
        -------
        LiveAir
            The air. An aisle that is short already leaves nothing to lose.
        """
        needs = [min(1.0, a.need_m3_per_h / a.air_m3_per_h) if a.air_m3_per_h else 1.0
                 for a in found.aisles if a.need_m3_per_h]  # fmt: skip
        if not needs:
            raise RaisedFloorError("No aisle here has racks with heat, so nothing says how much "
                                   "air to keep: give LiveAir its keep_share.")  # fmt: skip
        return cls(found.supply_m3_per_h, max(needs), spare_m3_per_h, found.pressure_pa)

    def share(self, more_m3_per_h: float) -> float:
        """The share of their air that is left to the racks that stay on.

        Parameters
        ----------
        more_m3_per_h
            The air that new openings would let out at the pressure there is now.

        Returns
        -------
        float
            The share, 1 at most.
        """
        blown = self.supply_m3_per_h + max(0.0, min(self.spare_m3_per_h, more_m3_per_h))
        return min(1.0, blown / (self.supply_m3_per_h + more_m3_per_h))

    def panels(self, tile_mm: float) -> int:
        """How many panels can be open at once.

        Parameters
        ----------
        tile_mm
            The size of a panel.

        Returns
        -------
        int
            How many, 0 when even one takes too much.
        """
        each = opening_m3_per_h((tile_mm / 1000) ** 2, self.pressure_pa)
        most = (self.supply_m3_per_h + self.spare_m3_per_h) / self.keep_share - self.supply_m3_per_h
        return round_down(most / each)


# --- the work ------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class WorkStep:
    """One step: its ``number``, its ``kind`` (see the module), ``what`` to do, and the ``tiles``
    whose panels to lift, in order, no more than ``together`` at once. ``lay`` has each tile that
    gets another panel than was lifted, with its slug; the others get their own back. ``cut`` are
    the tiles whose panel goes back with a new opening. ``stringers`` is how many stand between
    tiles that are open together: take out only those the work needs."""

    number: int
    kind: str
    what: str
    tiles: tuple[str, ...]
    together: int = 1
    lay: Mapping[str, str] = field(default_factory=dict)
    cut: tuple[str, ...] = ()
    stringers: int = 0


@dataclass(frozen=True)
class FloorWork:
    """What ``floor_work`` made: the ``steps`` in order, from the floor ``before`` to the ``floor``.
    ``most_open`` is how many panels may be open at once and ``limit`` what sets that, ``share`` the
    least share of their air that the racks that stay on keep while panels are up, and
    ``after_share`` their share when the work is done; both are None when no air was given."""

    before: RaisedFloor
    floor: RaisedFloor
    steps: tuple[WorkStep, ...]
    most_open: int
    limit: str
    share: float | None = None
    after_share: float | None = None
    problems: tuple[Problem, ...] = ()

    @property
    def ok(self) -> bool:
        """Nothing stops the work."""
        return not any(p.severity == "error" for p in self.problems)

    @property
    def lifts(self) -> int:
        """How often a panel is lifted, in all."""
        return sum(len(s.tiles) for s in self.steps)

    def bring(self) -> list[tuple[str, int]]:
        """The panels to bring, by name, the most first. One that is lifted, cut and laid back is
        not a new one.

        Returns
        -------
        list[tuple[str, int]]
            Each panel's name and how many.
        """
        count = Counter(panel(slug).label for s in self.steps for slug in s.lay.values())
        return count.most_common()

    def leave(self) -> list[tuple[str, int]]:
        """The panels that are left over, by name, the most first: those of the floor before, and
        those only the cabinets had to roll over.

        Returns
        -------
        list[tuple[str, int]]
            Each panel's name and how many.
        """
        there = {t.name: t.panel.label for t in self.before.tiles}
        count: Counter[str] = Counter()
        for s in self.steps:
            for tile, slug in s.lay.items():
                count[there[tile]] += 1
                there[tile] = panel(slug).label
        return count.most_common()

    def rows(self) -> list[tuple[int, str, str, str, str]]:
        """The order as a table, a line for each panel of each step.

        Returns
        -------
        list[tuple[int, str, str, str, str]]
            The step's number, what it is, the tile, the panel to lay there and what to cut in it.
        """
        return [(s.number, s.what, t, panel(s.lay[t]).label if t in s.lay else "its own",
                 "cut the opening" if t in s.cut else "")
                for s in self.steps for t in (s.tiles or ("",))]  # fmt: skip


def _pct(share: float) -> str:
    """A share in words."""
    return fmt(100 * share, "share_pct", places=1)


def _in_line(floor: RaisedFloor, run: Pathway) -> list[list[str]]:
    """The tiles over a run from its start on, those side by side across it together."""
    out: list[list[str]] = []
    seen: set[str] = set()
    for (a, b), box in zip(pairwise(run.points), run.boxes(),
                           strict=True):  # fmt: skip
        k = 0 if abs(b[0] - a[0]) >= abs(b[1] - a[1]) else 1
        ahead = 1 if b[k] >= a[k] else -1
        at: dict[float, list[str]] = {}
        for name in _tiles_under(floor, box):
            if name not in seen:
                seen.add(name)
                at.setdefault(ahead * floor._by_name[name].box[k], []).append(name)
        out += [at[v] for v in sorted(at)]
    return out


def _sections(lines: Iterable[Sequence[str]], most: int) -> list[list[str]]:
    """Stretches of a run with no more than so many tiles open."""
    out: list[list[str]] = []
    for line in lines:
        if not out or len(out[-1]) + len(line) > most:
            out.append([])
        for name in line:
            if len(out[-1]) >= most:  # wider than may be open at once
                out.append([])
            out[-1].append(name)
    return out


def _between(floor: RaisedFloor, tiles: Sequence[str]) -> int:
    """The stringers between tiles that are open together."""
    boxes = [floor._by_name[t].box for t in tiles]

    def meet(a: Box, b: Box, k: int) -> bool:
        """Whether one ends where the other starts along an axis, in one line along it."""
        touch = min(abs(a[k + 2] - b[k]), abs(b[k + 2] - a[k])) < 1
        return touch and abs(a[1 - k] - b[1 - k]) < 1

    return sum(meet(a, b, 0) or meet(a, b, 1) for a, b in combinations(boxes, 2))


def _long_mm(floor: RaisedFloor, tiles: Sequence[str]) -> float:
    """How long the opening over some tiles is."""
    boxes = [floor._by_name[t].box for t in tiles]
    x0, y0, x1, y1 = bounding_box([p for b in boxes for p in (b[:2], b[2:])])
    return max(x1 - x0, y1 - y0)


def _order(rolls: Mapping[str, set[str]], cuts: Mapping[str, set[str]],
           long_mm: Mapping[str, float]) -> tuple[list[str], dict[str, set[str]]]:  # fmt: skip
    """The cabinets in an order in which none rolls over a panel that is cut already, the longest
    way first; and for those where there is no such order, the panels they roll over."""
    left = sorted(rolls, key=lambda c: -round(long_mm[c]))
    out: list[str] = []
    over: dict[str, set[str]] = {}
    while left:

        def later(c: str) -> set[str]:  # the cut panels of this one that the others roll over
            return {t for d in left if d != c for t in cuts[c] & rolls[d]}

        now = min(left, key=lambda c: len(later(c)))
        if hit := later(now):
            for d in left:
                if d != now and (mine := hit & rolls[d]):
                    over.setdefault(d, set()).update(mine)
        out.append(now)
        left.remove(now)
    return out, over


def floor_work(before: RaisedFloor, after: RaisedFloor, *, moving: RaisedFloor | None = None,
               runs: Iterable[Pathway] = (), grid: BondingGrid | None = None,
               load: Moving | None = None, ways: Mapping[str, Way] | None = None,
               standing: Mapping[str, Box] | None = None, air: LiveAir | None = None,
               open_most: int | None = None, piece_mm: float = 3048.0) -> FloorWork:  # fmt: skip
    """The work that turns one raised floor into another while the room stays live.

    A cut panel has no rating for a wheel, so a cable opening on the way in is cut only once the
    last cabinet has rolled over it. One under a cabinet has to be cut before that cabinet stands
    there. ``floor_work`` finds the order of the cabinets that does both.

    The kinds of problem are ``under-cabinet`` (a panel to lift has a cabinet on it that stays) and
    ``air`` (one open panel, or the finished floor, takes more air than the racks that stay on can
    lose), and as warnings ``rolls-over-cut`` (a cabinet has to roll over a cut panel whatever the
    order) and ``short-opening`` (a piece of tray is longer than the panels that may be open).

    Parameters
    ----------
    before
        The floor as it is.
    after
        The floor to end with, on the same tiles, such as with new cutouts and airflow panels.
    moving
        The floor while the cabinets come in, such as ``WayIn.strengthen`` gives it. When left out:
        ``after``, with no airflow panel laid yet.
    runs
        The new trays and pipes under the floor.
    grid
        The bonding grid, when it is new.
    load
        What is rolled in, such as a ``planning.floor.equipment.Load``.
    ways
        The way of each new cabinet, by its name, with its place.
    standing
        The cabinets that stay where they are, by name, each with its box.
    air
        The air of the live floor; the air sets no limit when left out.
    open_most
        How many panels the room's operator lets you open at once. The ``open-panels-most`` rule,
        for panels side by side, counts either way.
    piece_mm
        The longest piece of tray to get under the floor; 10 ft when left out.

    Returns
    -------
    FloorWork
        The steps, and what is in their way.

    Raises
    ------
    RaisedFloorError
        The two floors aren't on the same tiles, no panel may be open, or there are ways and no
        ``load``.
    """
    ways, standing = dict(ways or {}), dict(standing or {})
    names = [t.name for t in before.tiles]
    for other in (after, moving):
        if other is not None and [(t.name, t.box) for t in other.tiles] != [
                (t.name, t.box) for t in before.tiles]:  # fmt: skip
            raise RaisedFloorError("The floors before and after the work aren't on the same tiles.")
    if ways and load is None:
        raise RaisedFloorError("Give the load that takes the ways, to know how wide it is.")
    if open_most is not None and open_most < 1:
        raise RaisedFloorError("With no panel open there is no work: give open_most 1 or more.")
    end = after._by_name
    if moving is None:
        keep = {t: s for t, s in after.changed.items() if end[t].panel.kind != "airflow"}
        old = {t.name: t.panel.slug for t in before.tiles if end[t.name].panel.kind == "airflow"}
        moving = replace(after, changed={**keep, **old})
    if grid is not None and grid.floor.pedestals != before.pedestals:
        raise RaisedFloorError("The bonding grid isn't on this floor's pedestals.")

    problems: list[Problem] = []
    limits = [(int(floor_rule("open-panels-most")), "the floor")]
    if open_most is not None:
        limits.append((open_most, "the room's operator"))
    if air is not None:
        limits.append((air.panels(before.grid.pitch_mm), "the air"))
    most, limit = min(limits, key=lambda x: x[0])
    if most < 1 and air is not None:
        one = air.share(opening_m3_per_h((before.grid.pitch_mm / 1000) ** 2, air.pressure_pa))
        problems.append(Problem("air", f"One open panel leaves the racks that stay on "
                                f"{_pct(one)} of their air, and they need "
                                f"{_pct(air.keep_share)}. Turn up the cooling units, or cover each "
                                "opening while it is worked in."))  # fmt: skip
        most = 1

    now = {t.name: t.panel.slug for t in before.tiles}
    holes = {t.name: {c for c in before.cutouts if boxes_overlap(t.box, c)} for t in before.tiles}
    then = {t.name: {c for c in after.cutouts if boxes_overlap(t.box, c)} for t in after.tiles}
    under = {t: who for who, box in standing.items() for t in _tiles_under(before, box)}
    blocked: dict[str, list[str]] = {}
    steps: list[WorkStep] = []

    def add(kind: str, what: str, tiles: Sequence[str], to: Mapping[str, str], together: int = 1,
            *, cut: bool = False, always: bool = False) -> None:  # fmt: skip
        """One step, which lays the panels of ``to`` where they aren't laid yet."""
        for t in tiles:
            if t in under:
                blocked.setdefault(under[t], []).append(t)
        tiles = [t for t in tiles if t not in under]
        if not tiles and not always:
            return
        lay = {t: to[t] for t in tiles if to[t] != now[t]}
        opened = tuple(t for t in tiles if cut and not then[t] <= holes[t])
        now.update(lay)
        for t in opened:
            holes[t] = then[t]
        between = _between(before, tiles) if together > 1 and before.under.stringer_mm else 0
        steps.append(WorkStep(len(steps) + 1, kind, what, tuple(tiles),
                              max(1, min(together, len(tiles))), lay, opened, between))  # fmt: skip

    ready = {t.name: t.panel.slug for t in moving.tiles}
    done = {t.name: t.panel.slug for t in after.tiles}

    # under the floor
    together: dict[tuple[tuple[str, ...], ...], list[Pathway]] = {}
    for run in sorted(runs, key=lambda w: w.elevation_mm):
        together.setdefault(tuple(map(tuple, _in_line(before, run))), []).append(run)
    if grid is not None:
        at = []
        for p in grid.clamps:
            x, y = p.x_mm, p.y_mm
            around = [n for n in _tiles_under(before, (x - 1, y - 1, x + 1, y + 1))
                      if n not in under]  # fmt: skip
            # a panel that is changed anyway, where there is one
            at.append(min(around, key=lambda n: ready[n] == now[n], default=""))
        add("grid", "Clamp the bonding grid", [t for t in dict.fromkeys(at) if t], ready, most)
        if lost := at.count(""):
            problems.append(Problem("under-cabinet", f"{lost} of the grid's clamps have a cabinet "
                                    "on every panel around them."))  # fmt: skip
    short = []
    for lines, laid in together.items():
        what = f"Lay {' and '.join(w.name for w in laid)}"
        parts = _sections(lines, most)
        for n, tiles in enumerate(parts, 1):
            add("runs", what + (f", section {n} of {len(parts)}" if len(parts) > 1 else ""),
                tiles, ready, most)  # fmt: skip
        long = max((_long_mm(before, p) for p in parts), default=0.0)
        if len(parts) > 1 and long < piece_mm - 1:
            short.append((laid[0].name, long))
    if short:
        name, long = short[0]
        more = f" and {len(short) - 1} more" if len(short) > 1 else ""
        problems.append(Problem("short-opening", f"{name}{more}: the opening is "
                                f"{fmt(long, 'long_mm', places=0)} long, and a piece of tray is "
                                f"{fmt(piece_mm, 'piece_mm', places=0)}. Order shorter pieces, or "
                                "ask to open more panels.", tuple(n for n, _ in short),
                                "warning"))  # fmt: skip

    # the floor the cabinets roll over
    for slug in dict.fromkeys(ready.values()):
        new = [t for t in names if ready[t] == slug != now[t]]
        add("panels", f"Lay {panel(slug).label}", new, ready)

    # the cabinets, each over the panels it stands on
    if load is not None and ways:
        place = {c: set(_tiles_under(before, w.place)) if w.place else set()
                 for c, w in ways.items()}  # fmt: skip
        change = {c: {t for t in on if done[t] != now[t] or not then[t] <= holes[t]}
                  for c, on in place.items()}  # fmt: skip
        rolls = {c: {t for box in w.boxes(load) for t in _tiles_under(before, box)} - place[c]
                 for c, w in ways.items()}  # fmt: skip
        long_mm = {c: sum(math.dist(a, b) for a, b in pairwise(w.points))
                   for c, w in ways.items()}  # fmt: skip
        order, over = _order(rolls, change, long_mm)
        for c in order:
            tiles = [t for t in names if t in change[c]
                     and (done[t] != now[t] or not then[t] <= holes[t])]  # fmt: skip
            add("cabinet", f"Set {c}", tiles, done, cut=True, always=True)
        for c in ways:
            own = {t for t in place[c] if then[t]}
            if hit := own | over.get(c, set()):
                over[c] = hit
        if over:
            tiles = [t for t in names if any(t in x for x in over.values())]
            problems.append(Problem("rolls-over-cut", f"{_some([c for c in order if c in over])} "
                                    f"{'rolls' if len(over) == 1 else 'roll'} over cut panels "
                                    f"({_some(tiles)}), which no rating covers. Lay a plate over "
                                    "them, or ask the floor's maker for more pedestals.",
                                    tuple(tiles), "warning"))  # fmt: skip

    # the rest
    left = [t for t in names if done[t] != now[t] or not then[t] <= holes[t]]
    blow = [t for t in left if end[t].panel.kind == "airflow"]
    add("finish", "Change the other panels", [t for t in left if t not in set(blow)], done,
        cut=True)  # fmt: skip
    add("finish", "Lay the airflow panels as the new cabinets start up", blow, done, cut=True)

    for who, tiles in blocked.items():
        few = list(dict.fromkeys(tiles))
        problems.append(Problem("under-cabinet", f"{who} stands on {_some(few)}, to be lifted. "
                                "Work from the panels beside it, or ask for it to be moved.",
                                (who, *few)))  # fmt: skip
    share = last = None
    if air is not None:
        each = opening_m3_per_h((before.grid.pitch_mm / 1000) ** 2, air.pressure_pa)
        share = round(air.share(each * max((s.together for s in steps if s.tiles), default=0)), 3)
        added = (floor_air_m3_per_h(after, air.pressure_pa)
                - floor_air_m3_per_h(before, air.pressure_pa))  # fmt: skip
        last = air.share(max(0, added))
        if not at_least(last, air.keep_share):
            problems.append(Problem("air", f"The finished floor lets out {added:,} m³/h more. "
                                    f"The racks that stay on keep {_pct(last)} of their air, "
                                    f"and need {_pct(air.keep_share)}, so the cooling units have "
                                    "to blow more first."))  # fmt: skip
    problems.sort(key=lambda p: p.severity != "error")
    return FloorWork(before, after, tuple(steps), most, limit, share, last and round(last, 3),
                     tuple(problems))  # fmt: skip


# --- drawing -------------------------------------------------------------------------------


def work_plan(work: FloorWork, places: Mapping[str, Box] | None = None, *,
              title: str = "") -> Drawing:  # fmt: skip
    """The finished floor with the panels to lift, each in the color of its last step and with the
    numbers of its steps.

    Parameters
    ----------
    work
        The work.
    places
        The cabinets to outline, by name, each with its box.
    title
        A line over the plan.

    Returns
    -------
    Drawing
        The plan, in mm.
    """
    from ..draw import Rect, Text, text_width

    floor = work.floor
    x0, y0, x1, y1 = bounding_box(floor.outline)
    em = min(floor.grid.pitch_mm / 3.6, max(x1 - x0, y1 - y0) / 45)
    line, ink = em / 14, "#1a202c"
    steps: dict[str, list[WorkStep]] = {}
    for s in work.steps:
        for name in s.tiles:
            steps.setdefault(name, []).append(s)
    # the panels to lift get their colors below; of the others, only where air comes up matters
    others = {t: slug for t, slug in floor.changed.items()
              if t not in steps and panel(slug).kind == "airflow"}  # fmt: skip
    d = framing_plan(replace(floor, changed=others), title=title)
    for t in floor.tiles:
        if not (mine := steps.get(t.name)):
            continue
        a, b, c, e = t.box
        says = "; ".join(f"{s.number} {s.what}" for s in mine)
        d.add(Rect(a, b, c - a, e - b, fill=_LOOKS[mine[-1].kind][1], stroke="none",
                   layer="spaces/panels", title=f"{t.name}: {says}"))  # fmt: skip
        low = e - 0.6 * em if e - b > 1.5 * em else (b + e) / 2
        d.add(Text((a + c) / 2, low, ", ".join(str(s.number) for s in mine), 0.65 * em,
                   color=ink, layer="notes"))  # fmt: skip
    for name, (a, b, c, e) in (places or {}).items():
        d.add(Rect(a, b, c - a, e - b, fill="none", stroke="#2b6cb0", width=3 * line,
                   layer="equipment"))  # fmt: skip
        x, y = (a + c) / 2, (b + e) / 2
        tile = floor.tile_at((x, y))
        if tile and b < (at := (tile.box[1] + tile.box[3]) / 2) < e:
            y = at  # off the tile's edge, and off the numbers under its middle
        size = min(0.8 * em, 0.8 * em * 0.9 * (c - a) / text_width(name, 0.8 * em))
        d.add(Text(x, y, name, size, color="#2b6cb0", halo="#ffffff",
                   layer="equipment"))  # fmt: skip
    x, y = x0, y1 + 2.8 * em
    there = {m[-1].kind for m in steps.values()}
    for kind, (label, fill) in _LOOKS.items():
        if kind in there:
            d.add(Rect(x, y, em, em, fill=fill, stroke="#4a5568", width=line, layer="notes"),
                  Text(x + 1.4 * em, y + em / 2, label, em * 0.8, color=ink, anchor="start",
                       layer="notes"))  # fmt: skip
            x += (len(label) * 0.5 + 3) * em
    return d.fit(em)
