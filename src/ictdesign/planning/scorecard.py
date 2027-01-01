"""What a hall's layout yields, and two layouts side by side (#980).

``score`` reads a layout the hall planner made (a ``Design`` of ``planning.floor.search``, or any
``PodPlan`` whose cables ``planning.floor.pod_cables.cabling`` laid) and measures what an owner asks
first: SUs, GPUs and megawatts, how much of the white space is used, the cabinet positions left
stranded or lost to columns, then the fullest tray, the length of the cables, the longest walk and
the floor load. It changes nothing in the layout and finds no better one.

* **White space used** is each cabinet's own floor and half the aisle on either side of it, as a
  share of the room's floor.
* A **stranded position** is a place for a cabinet that has none. ``score`` tells those beside a pod
  or an MDA from those in rows that neither uses.
* **Floor by use** splits the whole floor (``planning.floor.floor_use``): cabinets, aisles,
  corridors, the way along the walls and the rest. It gives the most that cabinets could take under
  the same sizes, and how much longer the room must be to hold more pods.
* **What limited the count** is tested, not guessed: the most pods the room could hold is worked out
  again without its columns, without its doors, and with rows as long as the room
  (``planning.floor.pod_fit``). Each is a number none can pass, not one that is known to fit.

Whatever wasn't given is assumed or left out, and ``Score.assumptions`` lists it with who can
confirm it. ``compare`` puts two scores in one table and says which is better in each line. It gives
no overall winner, because what a megawatt is worth in walking distance is the owner's to say.
``score_sheets`` draws it all, and ``ictutils hall-score`` does the same from the hall's file. The
how-to guide [Compare two hall layouts](https://www.ictdesign.dev/howto/compare-hall-layouts/)
shows both.

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> hall = example()
>>> found = search(**hall.request())
>>> one, two = (score_hall(hall, found, n, su=SuLoad(288, 480, "an example")) for n in (0, 2))
>>> one["pods"].value, one["gpus"].value, one["it_mw"].value, one["stranded"].value
(8, 18432, 30.72, 89)
>>> [(r.name, r.values, r.better) for r in compare(one, two).rows if r.id in ("pods", "tray_fill")]
[('Pods', ('8', '7'), 0), ('Fullest tray', ('22.3', '19.7'), 1)]
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, replace
from fnmatch import fnmatchcase
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from ..errors import UnknownNameError
from ..precision import at_least, fmt, within
from ..spaces.floor import G
from ..spaces.racks import RackType
from .floor.floor_use import floor_use, length_steps, most_cabinet_share
from .floor.hall_file import HallFile
from .floor.mixed import KEPT, MixedRacks
from .floor.pod_cables import PodCabling
from .floor.pod_fit import PodFit, fit_pods
from .floor.pods import Mda, Pod, PodCabinet, PodPlan
from .floor.rows import Spacing
from .floor.rules import Limit, RuleError, RuleSet, Setting, gap_m, measures, walk_m
from .floor.search import Design, Found
from .reference import PlanningError, system

if TYPE_CHECKING:
    from ..draw import Drawing
    from ..draw.sheets import SheetSet, Table

__all__ = ["Assumption", "BlockLoad", "Comparison", "CountLimit", "Measure", "Row", "Score",
           "SuLoad", "compare", "count_limits", "score", "score_hall", "score_sheets"]  # fmt: skip

DIGITS = {
    "m": 1,
    "km": 1,
    "MW": 1,
    "%": 1,
    "m²": 1,
    "kN/m²": 1,
    "kW/m²": 2,
}  # others are whole numbers


@dataclass(frozen=True, slots=True)
class SuLoad:
    """What one SU holds: its ``gpus``, the ``it_kw`` its compute racks draw, and the ``source`` of
    both."""

    gpus: int
    it_kw: float
    source: str

    def __post_init__(self):
        if self.gpus < 1 or self.it_kw <= 0:
            raise PlanningError("An SU has at least one GPU, and draws some power.")

    @classmethod
    def of(cls, ra: str) -> SuLoad:
        """One SU of a reference architecture.

        Parameters
        ----------
        ra
            Its slug in ``data/superpods.toml``, such as ``"dgx-gb200"``.

        Returns
        -------
        SuLoad
            Its GPUs, and its racks' power from ``data/planning.toml``.

        Raises
        ------
        PlanningError
            There is no such architecture, or no rack power for it.
        """
        from ..network.rail import superpods

        row = superpods().get(ra)
        if row is None:
            raise PlanningError(f"No reference architecture {ra!r}; use one of "
                                f"{', '.join(sorted(superpods()))}.")  # fmt: skip
        s, nodes = system(ra), row["nodes_per_su"]
        if s.rack_kw is not None:
            kw, each = s.rack_kw * nodes / row["nodes_per_rack"], f"{s.rack_kw:g} kW a rack"
        elif s.node_kw is not None:
            kw, each = s.node_kw * nodes, f"{s.node_kw:g} kW a node"
        else:
            raise PlanningError(f"No power for {s.name} in data/planning.toml.")
        return cls(nodes * row["gpus_per_node"], kw, f"{row['name']}, {each}")


@dataclass(frozen=True, slots=True)
class BlockLoad:
    """What all the pods of one block in a layout hold together: their ``gpus`` and their ``it_kw``,
    each None when nobody gave it, and the ``source`` of what there is."""

    gpus: int | None = None
    it_kw: float | None = None
    source: str = ""


@dataclass(frozen=True, slots=True)
class Assumption:
    """Something taken for granted: the ``item``, the ``value`` used, its ``basis`` and who can
    ``confirm`` it."""

    item: str
    value: str
    basis: str
    confirm: str


@dataclass(frozen=True, slots=True)
class Measure:
    """One line of a score: its ``value`` in ``unit``, None when it couldn't be measured. ``want``
    says whether ``"most"`` or ``"least"`` is better, or is empty when neither is. ``limit`` is what
    it was held against and ``ok`` whether it kept to it (None when it wasn't checked). ``assumed``
    marks a value that rests on an assumption, and ``note`` adds where or why."""

    id: str
    group: str
    name: str
    value: float | None
    unit: str = ""
    want: str = ""
    limit: float | None = None
    ok: bool | None = None
    assumed: bool = False
    note: str = ""

    @property
    def text(self) -> str:
        """The value as it is printed, without its unit."""
        return _number(self.value, self.unit)


def _number(v: float | None, unit: str) -> str:
    if v is None:
        return "-"
    return f"{v:,.{0 if abs(v) >= 1000 else DIGITS.get(unit, 0)}f}"


@dataclass(frozen=True, slots=True)
class CountLimit:
    """One thing that may keep the number of pods down: its ``name``, what was found, the most pods
    there could be without it (``at_most``, None when that wasn't worked out) and how many more that
    is than the room could hold as it stands (``gain``). For the room itself, ``fits`` is the most
    pods found to fit before any cable is laid."""

    name: str
    finding: str
    at_most: int | None = None
    gain: int = 0
    fits: int | None = None


@dataclass(frozen=True)
class Score:
    """A layout's ``measures``, what limited its count in one sentence (``limited_by``) with the
    tests behind it (``limits``), the ``problems`` that rule it out as it stands, and what was
    assumed. ``score["pods"]`` gives a measure by its id."""

    name: str
    cabling: PodCabling
    measures: tuple[Measure, ...]
    limited_by: str
    limits: tuple[CountLimit, ...]
    problems: tuple[str, ...]
    assumptions: tuple[Assumption, ...]

    def __getitem__(self, id: str) -> Measure:
        for m in self.measures:
            if m.id == id:
                return m
        raise UnknownNameError(
            f"No measure {id!r}; use one of {', '.join(m.id for m in self.measures)}."
        )

    @property
    def ok(self) -> bool:
        """Whether it keeps to every limit that was checked."""
        return not self.problems

    def to_data(self) -> dict[str, Any]:
        """The score as plain data, for JSON."""
        return {"name": self.name, "ok": self.ok, "measures": [asdict(m) for m in self.measures],
                "limited_by": self.limited_by, "count_limits": [asdict(x) for x in self.limits],
                "problems": list(self.problems),
                "assumptions": [asdict(a) for a in self.assumptions]}  # fmt: skip


@dataclass(frozen=True, slots=True)
class Row:
    """One line of a comparison: both ``values`` as printed, the ``difference`` from the first to
    the second, and which is ``better``: 0, 1, or None when they are level, neither way is better or
    one is missing."""

    id: str
    group: str
    name: str
    unit: str
    values: tuple[str, str]
    difference: str
    better: int | None


@dataclass(frozen=True)
class Comparison:
    """Two scores side by side."""

    one: Score
    two: Score
    rows: tuple[Row, ...]

    def to_data(self) -> dict[str, Any]:
        """Both scores and their comparison as plain data, for JSON."""
        return {"layouts": [self.one.to_data(), self.two.to_data()],
                "comparison": [asdict(r) for r in self.rows]}  # fmt: skip


# --- one layout ----------------------------------------------------------------------------


def score(design: Design | PodCabling, *, name: str = "", su: SuLoad | None = None,
          rack_kg: Mapping[str, float] | None = None, floor_rating_kn_m2: float | None = None,
          rules: RuleSet | None = None, room_source: str = "", spacing: Spacing | None = None,
          mda_lines: Sequence[int] = (1, 2), broken: Mapping[str, int] | None = None,
          test_count: bool = True,
          blocks: Mapping[str, BlockLoad] | None = None) -> Score:  # fmt: skip
    """Score one layout.

    Parameters
    ----------
    design
        The layout with its cables laid.
    name
        What to call it; the room's name by default.
    su
        What an SU holds. Without it, GPUs and megawatts are left out. In a hall that mixes blocks
        it is an SU of the first block.
    rack_kg
        What each kind of cabinet weighs loaded, by the names of ``PodCabinet.kind`` (``"GPU*"``,
        ``"MDA"``); the first that fits counts. Any other kind is assumed to carry all its cabinet
        type is rated for.
    floor_rating_kn_m2
        The distributed load the floor may carry, from the structural engineer. Without it the loads
        are given and nothing is checked.
    rules
        The rule file to hold the layout against. Its assumed values join the assumptions.
    room_source
        Where the room comes from, such as its building model. Without it the room counts as
        assumed.
    spacing
        The sizes the count is tested under; the plan's own by default.
    mda_lines
        How many lines an MDA may take in that test.
    broken
        How many plans broke each limit in the search that found this one (``Found.broken``).
    test_count
        Test what limited the number of pods (``count_limits``), which takes most of the time.
        Without it, ``limited_by`` and ``limits`` are empty and the measures are the same.
    blocks
        What the pods of each block hold, by the block's name, in a hall that mixes blocks. A block
        left out is named as not counted.

    Returns
    -------
    Score
        The score.

    Raises
    ------
    RuleError
        A weight or the rating isn't above zero.
    """
    cabling = design.cabling if isinstance(design, Design) else design
    if any(v <= 0 for v in [*(rack_kg or {}).values(), floor_rating_kn_m2 or 1]):
        raise RuleError("A rack's weight and the floor's rating are above zero.")
    plan, layout = cabling.plan, cabling.layout
    taken: list[Assumption] = []
    if not room_source:
        who = "architect, structural engineer"
        taken.append(
            Assumption("Room, columns and doors", layout.floor.name, "no building model named", who)
        )
    problems: list[str] = []
    told: set[str] = set()  # what the rule file already found
    if rules is not None:
        units = {x.id: x.unit for x in rules.settings}
        units |= {x.id: measures()[x.measure].unit for x in rules.limits}
        held: list[Setting | Limit] = [*rules.settings, *rules.limits]
        for x in held:
            if x.basis == "assumed":
                taken.append(Assumption(x.name, f"{rules.value(x.id)} {units[x.id]}",
                                        f"tied to {x.tied_to}", x.ask))  # fmt: skip
        try:
            found = rules.judge(cabling).problems
            problems += [p.message for p in found]
            told = {x.measure for x in rules.limits if x.id in {p.kind for p in found}}
        except RuleError as e:
            problems.append(str(e))
    out = [*_yield(plan, su, taken, blocks or {}), *_space(plan),
           *_floor_use(plan, spacing or plan.rows.spacing, mda_lines),
           *_trays(cabling, taken), *_lengths(cabling), *_walks(cabling, rules),
           *_loads(cabling, rack_kg or {}, floor_rating_kn_m2, taken)]  # fmt: skip
    said = {"tray_fill": "tray_fill_pct", "walk": "walk_m"}
    for m in out:
        if m.ok is False and said.get(m.id) not in told:
            problems.append(f"{m.name} is {m.text} {m.unit}; the limit is "
                            f"{_number(m.limit, m.unit)} {m.unit} ({m.note}).")  # fmt: skip
    left_out = design.left_out if isinstance(design, Design) else 0
    limits: tuple[CountLimit, ...] = ()
    if test_count:
        limits = count_limits(plan, spacing=spacing, mda_lines=mda_lines, left_out=left_out,
                              broken=broken, rules=rules)  # fmt: skip
    return Score(name or layout.floor.name, cabling, tuple(out),
                 _limited_by(len(plan.pods), limits, left_out) if limits else "", limits,
                 tuple(problems), tuple(taken))  # fmt: skip


def score_hall(hall: HallFile, found: Found, layout: int = 0, *, name: str = "",
               su: SuLoad | None = None, rack_kg: Mapping[str, float] | None = None,
               floor_rating_kn_m2: float | None = None) -> Score:  # fmt: skip
    """Score a layout that a search of a hall's file found, held against that file's rules.

    Parameters
    ----------
    hall
        The hall's file.
    found
        What ``search(**hall.request())`` found.
    layout
        Which of its layouts, from 0, the best.
    name, su, rack_kg, floor_rating_kn_m2
        As ``score`` takes them. The name is the hall's and the layout's number by default.

    Returns
    -------
    Score
        The score.

    Raises
    ------
    RuleError
        The search found no such layout.
    """
    if not 0 <= layout < len(found.designs):
        many = len(found.designs)
        raise RuleError(f"{hall.name} has no layout {layout + 1}: the search found {many}.")
    rules = hall.ruleset()
    return score(found.designs[layout], name=name or f"{hall.name}, layout {layout + 1}", su=su,
                 rack_kg=rack_kg, floor_rating_kn_m2=floor_rating_kn_m2, rules=rules,
                 room_source=hall.room.ifc or hall.room.saved,
                 spacing=Spacing.of(rules, hall.rack()),
                 mda_lines=hall.search.mda_lines, broken=found.broken,
                 blocks=_block_loads(hall, found.designs[layout].plan))  # fmt: skip


def _block_loads(hall: HallFile, plan: PodPlan) -> dict[str, BlockLoad]:
    """What the hall's file says the pods of each block hold: what each SU does, or else the power
    of every cabinet."""
    out: dict[str, BlockLoad] = {}
    pods = Counter(p.block for p in plan.pods)
    loads = hall.power.loads() if hall.power else ()
    drawn: dict[str, list[float | None]] = {}
    for c in plan.cabinets() if loads else ():
        if c.pod and c.kind != KEPT:
            kw = next(
                (
                    x.it_kw
                    for x in loads
                    if fnmatchcase(c.name, x.racks) or fnmatchcase(c.kind, x.racks)
                ),
                None,
            )
            drawn.setdefault(plan.pods[c.pod - 1].block, []).append(kw)
    for b in hall.block:
        sus = pods[b.name] * b.sus
        gpus = None if b.su_gpus is None else sus * b.su_gpus
        known = drawn.get(b.name, [] if loads and not sus else [None])
        if b.su_kw is not None:
            kw, source = sus * b.su_kw, "the hall's file: what each SU draws"
        elif None not in known:
            kw = sum(x for x in known if x is not None)
            source = "the hall's file: the power of every cabinet, network cabinets included"
        else:
            kw, source = None, "the hall's file"
        out[b.name] = BlockLoad(gpus, kw, source)
    return out


def _not_counted(names: Sequence[str]) -> str:
    return f"not counted: {' and '.join(names)}, whose SUs nobody described" if names else ""


def _mixed_yield(plan: PodPlan, racks: MixedRacks, su: SuLoad | None, taken: list[Assumption],
                 blocks: Mapping[str, BlockLoad]) -> list[Measure]:  # fmt: skip
    """The yield of a hall that mixes blocks: each block's, and the sum of those that are known."""
    if extra := sorted(set(blocks) - {b.name for b in racks.block}):
        raise RuleError(f"The hall has no block called {extra[0]}; it has: "
                        f"{', '.join(b.name for b in racks.block)}.")  # fmt: skip
    have = Counter(p.block for p in plan.pods)
    sus = {b.name: have[b.name] * b.racks.sus for b in racks.block}
    held = {n: blocks.get(n, BlockLoad()) for n in sus}
    if su:
        first = racks.block[0].name
        held[first] = BlockLoad(sus[first] * su.gpus, sus[first] * su.it_kw, su.source)
    for n, x in held.items():
        what = [*([f"{x.gpus:,} GPUs"] if x.gpus is not None else []),
                *([f"{x.it_kw:,.5g} kW"] if x.it_kw is not None else [])]  # fmt: skip
        if what:
            taken.append(Assumption(f"What the {n} pods hold", ", ".join(what), x.source,
                                    "owner"))  # fmt: skip
    gpus = [x.gpus for x in held.values() if x.gpus is not None]
    kw = [x.it_kw for x in held.values() if x.it_kw is not None]
    no_gpus = _not_counted([n for n, x in held.items() if x.gpus is None])
    no_kw = _not_counted([n for n, x in held.items() if x.it_kw is None])
    if kw:
        left = "MDA racks and cooling are not counted" + (f"; {no_kw}" if no_kw else "")
        taken.append(Assumption("IT load", "the blocks' own cabinets", left,
                                "electrical engineer"))  # fmt: skip
    room, mw = plan.rows.room, sum(kw) / 1000 if kw else None
    none = "not given: what an SU holds"
    each: list[Measure] = []
    for n, x in held.items():
        each += [
            Measure(f"sus:{n}", "Yield", f"SUs in {n} pods", sus[n], want="most"),
            Measure(f"gpus:{n}", "Yield", f"GPUs in {n} pods", x.gpus, want="most",
                    assumed=x.gpus is not None, note="" if x.gpus is not None else none),
            Measure(f"it_mw:{n}", "Yield", f"IT load of {n} pods",
                    None if x.it_kw is None else x.it_kw / 1000, "MW", "most",
                    assumed=x.it_kw is not None, note="" if x.it_kw is not None else none),
        ]  # fmt: skip
    return [
        Measure("pods", "Yield", "Pods", len(plan.pods), want="most"),
        *(Measure(f"pods:{n}", "Yield", f"{n} pods", have[n], want="most") for n in sus),
        Measure("sus", "Yield", "SUs", plan.sus, want="most",
                note=", ".join(f"{b.racks.sus} a {b.name} pod" for b in racks.block)),
        Measure("gpus", "Yield", "GPUs", sum(gpus) if gpus else None, want="most",
                assumed=bool(gpus), note=no_gpus if gpus else none),
        Measure("it_mw", "Yield", "IT load", mw, "MW", "most", assumed=bool(kw),
                note=no_kw if kw else none),
        Measure("density", "Yield", "IT load over the white space",
                None if mw is None else mw * 1e9 / (room.length_mm * room.width_mm), "kW/m²",
                "most", assumed=bool(kw), note=no_kw if kw else none),
        *each,
    ]  # fmt: skip


def _yield(plan: PodPlan, su: SuLoad | None, taken: list[Assumption],
           blocks: Mapping[str, BlockLoad]) -> list[Measure]:  # fmt: skip
    if isinstance(plan.racks, MixedRacks):
        return _mixed_yield(plan, plan.racks, su, taken, blocks)
    if blocks:
        raise RuleError("This hall's pods are all alike: say what an SU holds with su.")
    sus, room = plan.sus, plan.rows.room
    area_m2 = room.length_mm * room.width_mm / 1e6
    mw = None if su is None else sus * su.it_kw / 1000
    none = "" if su else "not given: what an SU holds"
    if su:
        taken.append(Assumption("What an SU holds", f"{su.gpus:,} GPUs, {su.it_kw:,g} kW",
                                su.source, "owner"))  # fmt: skip
        taken.append(Assumption("IT load", "compute racks alone",
                                "network racks, MDA racks and cooling are not counted",
                                "electrical engineer"))  # fmt: skip
    return [
        Measure("pods", "Yield", "Pods", len(plan.pods), want="most"),
        Measure("sus", "Yield", "SUs", sus, want="most", note=f"{plan.racks.sus} a pod"),
        Measure("gpus", "Yield", "GPUs", sus * su.gpus if su else None, want="most",
                assumed=su is not None, note=none),
        Measure("it_mw", "Yield", "IT load", mw, "MW", "most", assumed=su is not None,
                note=none or "compute racks alone"),
        Measure("density", "Yield", "IT load over the white space",
                None if mw is None else mw * 1000 / area_m2, "kW/m²", "most",
                assumed=su is not None, note=none),
    ]  # fmt: skip


def _space(plan: PodPlan) -> list[Measure]:
    rows, room = plan.rows, plan.rows.room
    area_m2 = room.length_mm * room.width_mm / 1e6
    areas: list[Pod | Mda] = [*plan.pods, *plan.mdas]
    used = {(n, 2 * a.corridor + side) for a in areas for n in a.lines for side in (0, 1)}
    beside = sum((s[0], s[1]) in used for s in rows.positions())
    stand, holds = len(plan.cabinets()), rows.cabinets
    every = holds + rows.lost
    aisle = _aisle_mm(plan)
    sizes = Counter(_size(c) for c in plan.cabinets())
    inside_m2 = sum(n * wide * (depth + aisle) for (wide, depth), n in sizes.items()) / 1e6
    return [
        Measure("white_space", "Floor", "White space", area_m2, "m²"),
        Measure("white_space_used", "Floor", "White space used", inside_m2 / area_m2 * 100, "%",
                "most", note="cabinets and half their aisles"),
        Measure("cabinets", "Floor", "Cabinets placed", stand, want="most",
                note=f"in {holds:,} positions"),
        Measure("stranded", "Floor", "Stranded positions", plan.open, want="least",
                note=f"{beside - stand:,} beside pods and MDAs, {holds - beside:,} in rows "
                     "neither uses"),
        Measure("columns", "Floor", "Positions lost to columns", rows.lost, want="least",
                note=f"of {every:,}"),
    ]  # fmt: skip


def _floor_use(plan: PodPlan, spacing: Spacing, mda_lines: Sequence[int]) -> list[Measure]:
    use, most = floor_use(plan), most_cabinet_share(spacing) * 100
    steps = length_steps(plan, spacing=spacing, mda_lines=mda_lines)
    names = (("cabinets", "Under cabinets", "most",
              f"{fmt(most, "share_pct", places=0)} at most with these aisles and rows"),
             ("aisles", "In aisles", "", "between the lines"),
             ("corridors", "In corridors", "", "between the rows"),
             ("edge", "Along the walls", "least", "all outside the rows"),
             ("open", "Rows with no cabinet", "least", "stranded and lost positions"),
             ("reserved", "In reserved areas", "", ""),
             ("columns", "Under columns", "", ""))  # fmt: skip
    each = use.room_m2 / max(len(plan.cabinets()), 1)
    more = f"then {_pods(steps.more_pods)} fit, before cables" if steps.more_mm else (
        "no more pods fit within 20 m")  # fmt: skip
    return [
        *(Measure(f"use:{part}", "Floor by use", name, use.share_pct(part), "%", want, note=note)
          for part, name, want, note in names),
        Measure("area_cabinet", "Floor by use", "Floor for each cabinet", each, "m²", "least"),
        Measure("length_more", "Floor by use", "Longer room for more pods",
                steps.more_mm / 1000 if steps.more_mm else None, "m", note=more),
        Measure("length_spare", "Floor by use", "Length to spare", steps.spare_mm / 1000, "m",
                note=f"{_pods(steps.pods)} would still fit"),
    ]  # fmt: skip


def _aisle_mm(plan: PodPlan) -> float:
    """The narrowest aisle between two lines, or the narrowest allowed where there is one line."""
    rows = plan.rows
    ys = sorted(rows.floor_mm(x) for x in rows.lines)
    return min((b - a for (_, a), (b, _) in pairwise(ys)), default=rows.spacing.aisle_mm[0])


def _size(c: PodCabinet) -> tuple[float, float]:
    """The width and depth of a cabinet, in the rows' frame."""
    x0, y0, x1, y1 = c.box
    return x1 - x0, y1 - y0


def _trays(cabling: PodCabling, taken: list[Assumption]) -> list[Measure]:
    fills = [f for f in cabling.fills() if f.cables]
    worst = max(fills, key=lambda f: f.fill_pct / (f.limit_pct or 100), default=None)
    out = []
    if worst is None:
        out.append(Measure("tray_fill", "Cabling", "Fullest tray", None, "%", "least"))
    else:
        ok = None if worst.limit_pct is None else within(worst.fill_pct, worst.limit_pct)
        out.append(Measure("tray_fill", "Cabling", "Fullest tray", worst.fill_pct, "%", "least",
                           worst.limit_pct, ok,
                           note=f"{worst.pathway}, tray tier {worst.tier}"))  # fmt: skip
    over = [f for f in fills if f.limit_pct is not None and not within(f.fill_pct, f.limit_pct)]
    out.append(Measure("trays_over", "Cabling", "Tray tiers over their limit", len(over),
                       want="least", note=f"of {len(fills):,}"))  # fmt: skip
    a, b = "*MDA-A-*", "*MDA-B-*"
    if {"A", "B"} <= {m.letter for m in cabling.plan.mdas}:
        out.append(Measure("mda_gap", "Cabling", "MDA A to MDA B", gap_m(cabling.layout, a, b),
                           "m", "most", note="nearest cabinets"))  # fmt: skip
    slack = cabling.slack_mm / 1000
    taken.append(Assumption("Cable lengths", f"{slack:g} m of slack at each end",
                            "laid the shortest way in the trays, each turn square; none inside "
                            "the cabinets", "cabling designer"))  # fmt: skip
    return out


def _lengths(cabling: PodCabling) -> list[Measure]:
    total: dict[str, float] = {}
    longest: dict[str, float] = {}
    for x in cabling.loads:
        long = cabling.routes[x.route].length_mm / 1000
        total[x.assembly] = total.get(x.assembly, 0.0) + long * x.quantity
        longest[x.assembly] = max(longest.get(x.assembly, 0.0), long)
    every, sus = sum(total.values()), cabling.plan.sus
    out = [
        Measure("cable", "Cabling", "All cables, end to end", every / 1000, "km"),
        Measure("cable_su", "Cabling", "All cables for each SU", every / sus, "m", "least"),
    ]
    for name, long in sorted(longest.items()):
        built = cabling.assemblies[name].length_m
        out.append(Measure(f"each:{name}", "Cabling", f"{name} for each SU",
                           total[name] / sus, "m", "least"))  # fmt: skip
        out.append(Measure(f"longest:{name}", "Cabling", f"{name}, longest", long, "m", "least",
                           built, None if built is None else within(long, built),
                           note=f"it is made {built:g} m long" if built else ""))  # fmt: skip
    return out


def _walks(cabling: PodCabling, rules: RuleSet | None) -> list[Measure]:
    rule = next((x for x in rules.limits if x.measure == "walk_m"), None) if rules else None
    limit = rule.at_most if rule else None
    try:
        far = walk_m(cabling.layout, **(rule.args if rule else {}))
    except RuleError as e:
        return [Measure("walk", "Walking", "Longest walk to a door", None, "m", "least", limit,
                        note=str(e))]  # fmt: skip
    return [Measure("walk", "Walking", "Longest walk to a door", far, "m", "least", limit,
                    None if limit is None else within(far, limit))]  # fmt: skip


def _loads(cabling: PodCabling, rack_kg: Mapping[str, float], rating: float | None,
           taken: list[Assumption]) -> list[Measure]:  # fmt: skip
    plan, cabinets = cabling.plan, cabling.plan.cabinets()
    types = _types(cabling)
    weigh: dict[str, float | None] = {}
    size: dict[str, tuple[float, float]] = {}
    for c in cabinets:
        if c.kind not in weigh:
            weigh[c.kind] = next((kg for k, kg in rack_kg.items() if fnmatchcase(c.kind, k)),
                                 _rated(types[c.kind]))  # fmt: skip
            size[c.kind] = _size(c)
    guessed = [k for k in weigh if not any(fnmatchcase(k, x) for x in rack_kg)]
    if given := [f"{x} {kg:,g} kg" for x, kg in rack_kg.items()
                 if any(fnmatchcase(k, x) for k in weigh)]:  # fmt: skip
        taken.append(Assumption("Loaded cabinets, given", ", ".join(given), "as given",
                                "owner, equipment maker"))  # fmt: skip
    models: dict[RackType, list[str]] = {}
    for k in guessed:
        models.setdefault(types[k], []).append(k)
    for kind, some in models.items():
        rated = _rated(kind)
        what = "no rating" if rated is None else f"{rated:,g} kg each"
        source = f"all that {kind.model} is rated to hold"
        taken.append(
            Assumption(f"Loaded cabinets: {', '.join(some)}", what, source, "equipment maker")
        )
    none = "" if rating else "not checked: no floor rating given"
    taken.append(Assumption("Floor rating", f"{rating:g} kN/m²" if rating else "not given",
                            "as given" if rating else "loads are given, not checked",
                            "structural engineer"))  # fmt: skip
    foot = beside = mean = None
    known = {k: kg * G / 1000 for k, kg in weigh.items() if kg is not None}
    if len(known) == len(weigh):
        aisle = _aisle_mm(plan)
        foot = max(kn / (size[k][0] * size[k][1] / 1e6) for k, kn in known.items())
        beside = max(kn / (size[k][0] * (size[k][1] + aisle) / 1e6) for k, kn in known.items())
        area_m2 = plan.rows.room.length_mm * plan.rows.room.width_mm / 1e6
        mean = sum(weigh[c.kind] or 0 for c in cabinets) * G / 1000 / area_m2
    ok = None if rating is None or beside is None else within(beside, rating)
    guess = bool(guessed)
    return [
        Measure("load_cabinet", "Floor load", "Heaviest cabinet on its footprint", foot, "kN/m²",
                "least", assumed=guess),
        Measure("load_aisles", "Floor load", "Heaviest cabinet and half its aisles", beside,
                "kN/m²", "least", rating, ok, guess, none or "narrowest aisle"),
        Measure("load_hall", "Floor load", "Average over the hall", mean, "kN/m²", assumed=guess,
                note="cabinets alone"),
    ]  # fmt: skip


def _rated(kind: RackType) -> float | None:
    """A cabinet's own weight and all it is rated to hold."""
    return None if kind.max_weight_kg is None else kind.max_weight_kg + (kind.weight_kg or 0)


def _types(cabling: PodCabling) -> dict[str, RackType]:
    """The cabinet each kind of rack stands in."""
    racks, every = cabling.layout.racks, cabling.plan.cabinets()
    prefix = next(p.rack.name for p in racks if p.rack.name.endswith(every[0].name)
                  ).removesuffix(every[0].name)  # fmt: skip
    kind = {prefix + c.name: c.kind for c in every}
    return {kind[p.rack.name]: p.rack.rack_type for p in racks if p.rack.name in kind}


# --- what limited the count ----------------------------------------------------------------


def count_limits(plan: PodPlan, *, spacing: Spacing | None = None,
                 mda_lines: Sequence[int] = (1, 2), left_out: int = 0,
                 broken: Mapping[str, int] | None = None,
                 rules: RuleSet | None = None) -> tuple[CountLimit, ...]:  # fmt: skip
    """What keeps a plan from holding more pods, each thing tested by taking it away.

    Parameters
    ----------
    plan
        The plan.
    spacing
        The sizes to test under; the plan's own by default.
    mda_lines
        How many lines an MDA may take.
    left_out
        The pods left out so that the cables fit (``Design.left_out``).
    broken
        How many plans broke each limit in a search (``Found.broken``).
    rules
        The rules those limits are from, for their names.

    Returns
    -------
    tuple[CountLimit, ...]
        The room as it is, then its columns, doors, expansion joints and the length of its rows,
        then the cables and the limits of the search. Every number of pods is one that none can
        pass, not one that is known to fit.
    """
    s, room, pods = spacing or plan.rows.spacing, plan.rows.room, len(plan.pods)
    longest = max(room.length_mm // s.cabinet_mm[0], s.row_cabinets[1])

    def fit(room, s) -> PodFit | None:
        try:
            return fit_pods(room, s, plan.racks, plan.trays, mda_lines=mda_lines)
        except RuleError:
            return None

    whole = fit(room, s)
    base = whole.at_most if whole else 0
    if whole is None:
        out = [CountLimit("Room", "These sizes hold no pod in this room.")]
    else:
        fits = max(pods, len(whole.best.pods))
        out = [CountLimit("Room", f"As it is, {_pods(fits)} fit before any cable is laid, and no "
                          f"more than {base} ever could. This layout has {pods}.", base,
                          fits=fits)]  # fmt: skip
    doors, joints = ([d for d in room.doors if d.joint == is_joint] for is_joint in (False, True))
    across = [("Expansion joints", True, "Without them", replace(room, doors=tuple(doors)), s)]
    tests = (
        ("Columns", bool(room.columns), "Without them", replace(room, columns=()), s),
        ("Doors", bool(doors), "With none to keep clear", replace(room, doors=tuple(joints)), s),
        *(across if joints else ()),
        ("Row length", True, f"With no limit in place of {s.row_cabinets[1]} cabinets",
         room, replace(s, row_cabinets=(s.row_cabinets[0], longest))),
    )  # fmt: skip
    for name, there, how, r, sizes in tests:
        if not there:
            out.append(CountLimit(name, "None are given in the room."))
            continue
        without = fit(r, sizes)
        if without is None:
            out.append(CountLimit(name, f"{how}, still no pod."))
            continue
        got = without.at_most
        gain = max(got - base, 0)
        said = f"no more than {_pods(got)}" if gain else f"the most stays {_pods(got)}"
        out.append(CountLimit(name, f"{how}, {said}.", got, gain))
    said = "No pod was left out for them."
    if left_out:
        said = f"{_pods(left_out)} left out so that they fit."
    out.append(CountLimit("Cables", said))
    names = {x.id: x.name for x in rules.limits} if rules else {}
    for k, n in (broken or {}).items():
        plans = "plan" if n == 1 else "plans"
        out.append(CountLimit(names.get(k, k), f"It ruled out {n:,} {plans} of the search."))
    return tuple(out)


def _limited_by(pods: int, limits: Sequence[CountLimit], left_out: int) -> str:
    """What limited the count, in a sentence that claims no more than the tests show."""
    base, fits = limits[0].at_most, limits[0].fits
    if left_out:
        return f"The cables: {_pods(left_out)} left out so that they fit."
    if base is None or fits is None:
        return "Not known: these sizes hold no pod in this room."
    if pods < fits:
        return (f"This layout, not the room: {_pods(fits)} fit before any cable is laid, and it "
                f"has {pods}.")  # fmt: skip
    more = [f"{x.name.lower()} ({x.at_most})" for x in limits if x.gain]
    said = f"The room: {_pods(pods)} is the most found"
    said += "." if pods >= base else f", and none could pass {base}."
    return f"{said} The most would rise without: {', '.join(more)}." if more else said


def _pods(n: int) -> str:
    return f"{n:,} pod{'' if n == 1 else 's'}"


# --- two layouts ---------------------------------------------------------------------------


def compare(one: Score, two: Score) -> Comparison:
    """Two layouts line by line. They may be of one hall or two, and have different cables.

    Parameters
    ----------
    one, two
        Their scores.

    Returns
    -------
    Comparison
        Every line that either has, in the order of the first.
    """
    there = [{m.id: m for m in s.measures} for s in (one, two)]
    order = list(dict.fromkeys(m.id for s in (one, two) for m in s.measures))
    groups = list(dict.fromkeys(m.group for s in (one, two) for m in s.measures))
    rows = []
    for i in order:
        a, b = (t.get(i) for t in there)
        m = a or b
        assert m is not None
        va, vb = (x.value if x else None for x in (a, b))
        better, diff = None, "-"
        if va is not None and vb is not None:
            diff = _number(vb - va, m.unit)
            diff = diff if diff.startswith("-") or not diff.strip("0.") else f"+{diff}"
            diff = diff.removeprefix("-") if not diff.strip("-0.") else diff
            level = within(va, vb) and at_least(va, vb)
            if m.want and not level and _number(va, m.unit) != _number(vb, m.unit):
                better = int((vb > va) == (m.want == "most"))
        rows.append(Row(i, m.group, m.name, m.unit,
                        (_number(va, m.unit), _number(vb, m.unit)), diff, better))  # fmt: skip
    return Comparison(one, two, tuple(sorted(rows, key=lambda r: groups.index(r.group))))


# --- on paper ------------------------------------------------------------------------------

TEXT_MM = 2.6


def _measure_table(s: Score) -> Table:
    from ..draw.sheets import Column, Heading, Table

    rows: list = []
    group = ""
    for m in s.measures:
        if m.group != group:
            rows.append(Heading(group := m.group))
        held = "" if m.limit is None else _number(m.limit, m.unit)
        if m.ok is not None:
            held += "" if m.ok else ": OVER"
        note = ", ".join(x for x in ("ASSUMED" if m.assumed else "", m.note) if x)
        rows.append((m.name, m.text, m.unit, held, note))
    cols = [Column("Measure", 66), Column("Value", 22, "end"), Column("Unit", 15),
            Column("Limit", 22, "end"), Column("Note", 80)]  # fmt: skip
    return Table("Yield and score", cols, rows, TEXT_MM)


def _side_tables(s: Score) -> list[Table]:
    from ..draw.sheets import Column, Heading, Table

    wide = [Column("Tested", 38), Column("Finding", 148)]
    out = [Table("What limited the number of pods", wide,
                 [Heading(s.limited_by or "Not tested."),
                  *((x.name, x.finding) for x in s.limits)], TEXT_MM,
                 ["No more than: a number none can pass, not one that is known to fit."]),
          ]  # fmt: skip
    rows = [(str(i), p) for i, p in enumerate(s.problems, 1)]
    out.append(Table("Problems", [Column("No.", 12, "end"), Column("What is wrong", 174)],
                     rows or [("", "None: it keeps to every limit that was checked.")],
                     TEXT_MM))  # fmt: skip
    return out


def _comparison_table(c: Comparison) -> Table:
    from ..draw.sheets import Column, Heading, Table

    kept = ("yes" if s.ok else "NO" for s in (c.one, c.two))
    rows: list = [("Keeps to every limit checked", "", *kept, "", "")]
    group = ""
    for r in c.rows:
        if r.group != group:
            rows.append(Heading(group := r.group))
        better = "" if r.better is None else "AB"[r.better]
        rows.append((r.name, r.unit, *r.values, r.difference, better))
    cols = [Column("Measure", 72), Column("Unit", 16), Column("A", 28, "end"),
            Column("B", 28, "end"), Column("B less A", 28, "end"),
            Column("Better", 18, "middle")]  # fmt: skip
    notes = [f"A: {c.one.name}.", f"B: {c.two.name}.",
             "Better goes line by line. The owner says which lines matter most."]  # fmt: skip
    return Table("Scorecard", cols, rows, TEXT_MM, notes)


def _assumption_table(scores: Sequence[Score]) -> Table:
    from ..draw.sheets import Column, Table

    seen: dict[Assumption, list[str]] = {}
    for letter, s in zip("AB", scores, strict=False):
        for a in s.assumptions:
            seen.setdefault(a, []).append(letter)
    cols = [Column("Assumed", 70), Column("Value", 74), Column("Basis", 130),
            Column("To confirm", 66), Column("Layout", 22, "middle")]  # fmt: skip
    rows: list[tuple[str, ...]] = [
            (a.item, a.value, a.basis, a.confirm, " and ".join(at) if len(scores) > 1 else "")
            for a, at in seen.items()]  # fmt: skip
    if len(scores) == 1:
        cols, rows = cols[:-1], [r[:-1] for r in rows]
    return Table("Assumptions to confirm", cols, rows, TEXT_MM)


def _plan(s: Score) -> Drawing:
    """The layout with its trays colored by fill, labeled to be read on a sheet: a floor plan's own
    labels and dimensions are too small there, so each pod and MDA is named instead."""
    from ..draw import Dim, Drawing, Group, Layer, Rect, Text, text_width
    from ..spaces.floor import floor_plan
    from .floor.pod_cables import add_fills

    plan, layout = s.cabling.plan, s.cabling.layout
    d = floor_plan(layout, clearances=False, problems=False, title="")
    x0, y0, x1, y1 = layout.floor.bounds
    size = max(x1 - x0, 1.6 * (y1 - y0)) / 100  # some 2.5 mm on an ANSI C sheet
    edge = 600  # walls and doors

    def kept(items: Iterable[Any]) -> list[Any]:
        """The items in the room, without their dimensions, their text and the tags round it."""
        out = []
        for it in items:
            if isinstance(it, Text | Dim) or getattr(it, "style", "").endswith("-tag"):
                continue
            if isinstance(it, Group):
                it = replace(it, items=tuple(kept(it.items)))
                if not it.items:
                    continue
            b = Drawing(items=[it]).bounds()
            if b and (b[0] < x0 - edge or b[1] < y0 - edge or b[2] > x1 + edge or b[3] > y1 + edge):
                continue
            out.append(it)
        return out

    d = replace(d, items=kept(d.items), view=(0.0, 0.0, 100.0, 100.0))
    drawn = d.bounds()
    assert drawn is not None
    d = add_fills(d, s.cabling)
    # the fills' key lies below the plan: bring it to the size of the other names
    key = [n for n, it in enumerate(d.items) if isinstance(it, Rect | Text) and it.y >= drawn[3]]
    if key:
        top = min(d.items[n].y for n in key)
        by = size / next(d.items[n].size for n in key if isinstance(d.items[n], Text))
        for n in key:
            it = d.items[n]
            at = {"x": drawn[0] + (it.x - drawn[0]) * by, "y": top + (it.y - top) * by}
            if isinstance(it, Text):
                d.items[n] = replace(it, size=it.size * by, **at)
            else:
                d.items[n] = replace(it, w=it.w * by, h=it.h * by, **at)
    d.layers.setdefault("names", Layer(label="Pod names"))  # over the fills
    named = [(f"MDA {m.letter}", m) for m in plan.mdas] + [
        (f"Pod {p.number}" + (f", {p.block}" if p.block else ""), p) for p in plan.pods
    ]
    for name, area in named:
        xs, ys = zip(*plan._outline(area), strict=True)
        w, y = text_width(name, size) + size, (min(ys) + max(ys)) / 2
        x = min(xs) + w / 2 + size / 2
        d.add(Rect(x - w / 2, y - size * 0.8, w, size * 1.6, fill="#ffffff", stroke="#222222",
                   width=0.13, layer="names"),
              Text(x, y, name, size, layer="names"))  # fmt: skip
    bounds = d.bounds()
    assert bounds is not None
    x, y = bounds[0], bounds[3] + size
    for role in plan.racks.roles():
        d.add(
            Rect(x, y, size * 1.5, size, fill=role.color, layer="names"),
            Text(x + size * 2, y + size / 2, role.name, size, anchor="start", layer="names"),
        )
        x += size * 3.5 + text_width(role.name, size)
    return d


def score_sheets(one: Score, two: Score | None = None, *, paper: str = "ANSI C") -> SheetSet:
    """The scores as a sheet set. With two layouts it opens with their scorecard. Each layout has a
    sheet with its plan, its trays colored by how much of their fill limit is used, its yield and
    what limited it. The last sheet lists what was assumed.

    Parameters
    ----------
    one, two
        The scores; ``two`` may be left out.
    paper
        The sheets' size (``draw.sheets.paper``).

    Returns
    -------
    SheetSet
        The set; ``pages()`` draws it and ``pdf()`` writes it.
    """
    from ..draw.sheets import Project, Sheet, SheetSet, View, flow

    scores = [one] if two is None else [one, two]
    title = "Hall yield" if two is None else "Hall layout scorecard"
    ss = SheetSet(Project(title, issue="For review", stamps=()), [], paper,
                  cover=False, index_number="")  # fmt: skip
    x, y, w, h = ss.area

    def listed(first: int, name: str, tables: list[Table], box=ss.area) -> None:
        for k, placed in enumerate(flow(tables, box, gap=8.0)):
            more = " (continued)" if k else ""
            ss.sheets.append(Sheet(f"T-{first + k:03d}", name + more, tables=placed))

    plans = [_plan(s) for s in scores]
    if two is not None:
        card = _comparison_table(compare(one, two))
        listed(1, "Scorecard", [card])
        first = ss.sheets[0]
        side = max(at + t.width for t, at, _ in first.tables) + 12
        for n, box in enumerate(ss.split((side, y, x + w - side, h), 1, rows=2)):
            first.views.append(View(plans[n], box, "NTS", f"{'AB'[n]}: {scores[n].name}",
                                    str(n + 1)))  # fmt: skip
    for n, s in enumerate(scores):
        tables = [_measure_table(s), *_side_tables(s)]
        tall = max(tables[0].height(), sum(t.height() + 8 for t in tables[1:]))
        view = View(plans[n], (x, y, w, h - tall - 8), "NTS", s.name, "1")
        low, side = y + h - tall, x + tables[0].width + 12
        placed = [(tables[0], x, low)]
        for t in tables[1:]:
            placed.append((t, side, low))
            low += t.height() + 8
        name = "Layout and yield" if two is None else f"Layout {'AB'[n]} and its yield"
        ss.sheets.append(Sheet(f"T-{101 + n}", name, [view], tables=placed))
    listed(601, "Assumptions to confirm", [_assumption_table(scores)])
    return ss
