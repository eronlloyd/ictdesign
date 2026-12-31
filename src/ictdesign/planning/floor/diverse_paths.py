"""Whether the trunks of two MDAs run apart: which trays and corridors they share, and which pods
one cut would take off both (#980).

A hall has two MDAs so that one event can't take a pod off the network. That only holds where their
trunks run apart. ``diverse_paths`` compares every two MDAs of a plan whose cables are laid
(``planning.floor.pod_cables``). An MDA's **trunks** are all the cables with one end in it; a cable
from one MDA to the other joins the two, so it counts for neither. Two MDAs **share a tray** where
trunks of both lie side by side in it, in any tray tier, since the tiers hang from the same hangers.
They **share a corridor** when each stands beside it or has trunks over it. A pod is **cut off**
by a stretch of tray, or by one fitting, that all its trunks to both MDAs go through, turning there
or straight on.

One backbone tray over each main corridor is always shared by the trunks of the pods beside it.
``PodTrays(backbone_trays=2)`` lays two, for a hall that has to have diverse paths.

Diverse paths are preferred. The hall's availability requirement says whether they are required, so
what two MDAs share is a warning, and an error only when ``SharedPaths.problems`` is told that they
are.

The trays are compared by arithmetic, in milliseconds. ``PodCabling.study`` finds the same routes
with the routing engine, and ``routing.diverse.shared`` names what those share, the fittings among
them. A rule file limits or ranks the shared length with the measure ``shared_tray_m``
(``planning.floor.rules``).

>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.pod_cables import cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> ask = example().request()
>>> plan = fit_pods(Room.of(ask["room"]), Spacing.of(ask["rules"]), ask["racks"]).best
>>> laid = cabling(plan, plan.place(ask["room"], ask["rack"]), ask["cables"])
>>> [found] = diverse_paths(laid)
>>> found.a, found.b, found.diverse, found.corridors, found.cut_off[:2]
('MDA A', 'MDA B', False, (1, 2), ('Pod 1', 'Pod 3'))
>>> found.trays[0].tray, found.trays[0].cut_off
('Corridor 2 backbone tray', ('Pod 3', 'Pod 4', 'Pod 5'))
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from fnmatch import fnmatchcase
from itertools import combinations, pairwise
from typing import TYPE_CHECKING, Literal

from ...draw import Drawing, Layer, Rect, Text, text_width
from ...pathways.components import components
from ...precision import EPS, fmt
from ...problems import Problem
from .pod_cables import PodCabling, tray_strip
from .rules import gap_m

if TYPE_CHECKING:
    from ...routing.tray_study import TrayStudy
    from .pods import PodCabinet, PodPlan, TrayLines

__all__ = ["SecondTray", "SharedPaths", "SharedTray", "add_shared_trays", "diverse_paths",
           "second_tray", "shared_m"]  # fmt: skip

_SHARED_COLOR = "#7a5cd0"
_CUT_OFF_COLOR = "#d03b3b"
Span = tuple[float, float]


@dataclass(frozen=True, slots=True)
class SharedTray:
    """A length of ``tray`` that carries trunks of both MDAs, from ``start_mm`` to ``end_mm`` along
    it as a ``PodStretch`` has them: how many cables of the first and of the second lie in any part
    of it (``a_cables`` and ``b_cables``), and the pods that one cut anywhere in it takes off
    both (``cut_off``)."""

    tray: str
    start_mm: float
    end_mm: float
    a_cables: int
    b_cables: int
    cut_off: tuple[str, ...] = ()

    @property
    def length_m(self) -> float:
        """How long it is."""
        return (self.end_mm - self.start_mm) / 1000


@dataclass(frozen=True, slots=True)
class SharedPaths:
    """What the trunks of MDAs ``a`` and ``b`` share: the ``corridors``, by number from 1, the
    ``trays``, those that cut the most pods off first and then the longest, and the ``fittings``
    that cut a pod off where no tray does, each as the pod and the tray it is on. ``gap_m`` is the
    clear floor between the two MDAs, and ``a_trunks`` and ``b_trunks`` how many trunks each has."""

    a: str
    b: str
    gap_m: float
    a_trunks: int
    b_trunks: int
    corridors: tuple[int, ...]
    trays: tuple[SharedTray, ...]
    fittings: tuple[tuple[str, str], ...] = ()

    @property
    def diverse(self) -> bool:
        """Whether both have trunks, and they share nothing."""
        return bool(self.a_trunks and self.b_trunks) and not (
            self.corridors or self.trays or self.fittings
        )

    @property
    def shared_m(self) -> float:
        """The length of tray they share."""
        return sum(t.length_m for t in self.trays)

    @property
    def cut_off(self) -> tuple[str, ...]:
        """Every pod that losing one tray or one fitting takes off both."""
        pods = {p for t in self.trays for p in t.cut_off} | {p for p, _ in self.fittings}
        return tuple(sorted(pods, key=_by_number))

    def problems(self, *, required: bool = False) -> list[Problem]:
        """What the two share: a problem for the corridors they share and one for each tray and
        fitting, or one when an MDA has no trunks to compare.

        Parameters
        ----------
        required
            Whether the hall's availability requirement asks for diverse paths. Each problem is
            then an error; otherwise they are a preference, and each is a warning.

        Returns
        -------
        list[Problem]
            The problems; empty when the two are diverse.
        """
        severity: Literal["error", "warning"] = "error" if required else "warning"
        both = f"{self.a} and {self.b}"
        for name, n in ((self.a, self.a_trunks), (self.b, self.b_trunks)):
            if not n:
                return [Problem("mda-trunks", f"{name} has no trunks, so nothing says whether "
                                f"{both} are on diverse paths.", (name,), severity)]  # fmt: skip
        out = []
        if self.corridors:
            one = len(self.corridors) == 1
            said = _listed([str(n) for n in self.corridors])
            out.append(Problem("mda-corridor", f"{both} share main corridor{'' if one else 's'} "
                               f"{said}: each stands beside {'it' if one else 'them'} or has "
                               "trunks there.", (self.a, self.b), severity))  # fmt: skip
        for t in self.trays:
            takes = (f"One cut there takes {_listed(t.cut_off)} off both." if t.cut_off
                     else "No pod loses both to a cut there.")  # fmt: skip
            out.append(Problem("mda-tray", f"{t.tray} carries trunks of both {both} for "
                               f"{fmt(t.length_m, "length_m", places=1)}. {takes}",
                               (self.a, self.b, t.tray), severity))  # fmt: skip
        for pod, tray in self.fittings:
            out.append(Problem("mda-fitting", f"Every trunk of {pod} to {both} goes through one "
                               f"fitting of {tray}: losing it takes the pod off both.",
                               (self.a, self.b, tray, pod), severity))  # fmt: skip
        return out


def diverse_paths(cabling: PodCabling) -> tuple[SharedPaths, ...]:
    """Compare the trunks of every two MDAs of a plan.

    Parameters
    ----------
    cabling
        The plan's cables, as laid. ``PodCabling.on`` keeps only some fabrics.

    Returns
    -------
    tuple[SharedPaths, ...]
        What each two share, in the order of their letters; empty with fewer than two MDAs.
    """
    plan = cabling.plan
    if len(plan.mdas) < 2:
        return ()
    cabinets = {c.name: c for c in plan.cabinets()}
    prefix = _prefix(cabling, cabinets)
    laid = _legs(cabling)
    held: dict[str, int] = defaultdict(int)
    for x in cabling.runs:
        held[x.route] += x.quantity
    trunks: dict[str, dict[str, str]] = {m.letter: {} for m in plan.mdas}  # route: its other end
    for name, r in cabling.routes.items():
        ends = [cabinets[e.removeprefix(prefix)] for e in (r.a, r.b)]
        for c, far in (ends, ends[::-1]):
            if c.kind == "MDA" and _area(c) != _area(far):
                trunks[c.name.split("-")[1]][name] = prefix + _area(far)
    lines = [plan.tray_lines(t) for t in plan.trays.systems()]
    over = {prefix + at.backbone_name(m, k): m + 1 for at in lines
            for m in range(len(plan.rows.rows) // 2) for k, _ in enumerate(at.over(m))}  # fmt: skip
    places = _places(plan, lines, prefix)
    out = []
    for one, two in combinations(plan.mdas, 2):
        names = [f"{prefix}MDA {m.letter}" for m in (one, two)]
        mine = [{r: far for r, far in trunks[m.letter].items() if far not in names}
                for m in (one, two)]  # fmt: skip
        spans = [_spans(laid, x) for x in mine]
        beside = [{m.corridor + 1} | {over[t] for t in s if t in over}
                  for m, s in zip((one, two), spans, strict=True)]  # fmt: skip
        cuts = _cuts(laid, *mine)
        whole = {p for at in cuts.values() for p, (lo, hi) in at if hi - lo > EPS}
        meet = {p: t for t, at in cuts.items() for p, _ in at if p not in whole}
        meet = {p: t for p, t in _crossed(laid, places, *mine).items() if p not in whole} | meet
        fittings = tuple(sorted(meet.items(), key=lambda x: _by_number(x[0])))
        trays = []
        for tray, start, end in _both(*spans):
            lost = [(p, at) for p, at in cuts.get(tray, ()) if _meet(at, (start, end))]
            # each length has one list of pods that a cut anywhere in it takes off both
            for a, b in pairwise(sorted({start, end, *(v for _, at in lost for v in at)})):
                here = [sum(held[r] for r in x if tray in laid[r] and _meet(laid[r][tray], (a, b)))
                        for x in mine]  # fmt: skip
                pods = sorted((p for p, at in lost if _meet(at, (a, b))), key=_by_number)
                trays.append(SharedTray(tray, a, b, here[0], here[1], tuple(pods)))
        trays.sort(key=lambda t: (-len(t.cut_off), -t.length_m, t.tray, t.start_mm))
        apart = gap_m(cabling.layout, *(f"{prefix}MDA-{m.letter}-*" for m in (one, two)))
        have = [sum(held[r] for r in x) for x in mine]
        out.append(SharedPaths(
            names[0], names[1], apart, have[0], have[1], tuple(sorted(beside[0] & beside[1])),
            tuple(trays), fittings))  # fmt: skip
    return tuple(out)


@dataclass(frozen=True, slots=True)
class SecondTray:
    """What a second backbone tray over each main corridor adds to a plan: ``tray_m`` of tray, held
    by so many more ``supports``, and main corridors at least ``corridor_mm`` wide in place of
    ``was_mm``."""

    tray_m: float
    supports: int
    corridor_mm: int
    was_mm: int


def second_tray(cabling: PodCabling) -> SecondTray | None:
    """What the second backbone tray adds, to weigh against the paths it keeps apart: the plan's
    trays against the same rows and cross trays with one backbone tray over each main corridor.

    The longer trunks are not in it: they go out by the cross trays either side of all the pods,
    and a plan with one backbone tray has them nearer.

    Parameters
    ----------
    cabling
        The plan's cables, as laid.

    Returns
    -------
    SecondTray | None
        The difference; None for a plan with one backbone tray over each main corridor.
    """
    plan, two = cabling.plan, cabling.plan.trays.overhead
    if two is None or two.backbone_trays == 1:
        return None
    long_m, held = [], []
    for trays in (replace(two, backbone_trays=1), two):
        ways = replace(plan, trays=trays).pathways()
        long_m.append(sum(math.dist(*w.points) for w in ways) / 1000)
        parts = components(replace(cabling.layout, pathways=ways))
        held.append(sum(c.kind == "support" for c in parts))
    was = plan.rows.spacing.corridor_mm[0]
    return SecondTray(long_m[1] - long_m[0], held[1] - held[0], max(was, two.main_corridor_mm), was)


def shared_m(study: TrayStudy | PodCabling, a: str, b: str) -> float:
    """The length of tray that carries cables of two groups of racks, in any tray tier. Cables from
    one group to the other count for neither.

    Parameters
    ----------
    study
        The cables: a tray study, or a plan's (``planning.floor.pod_cables``).
    a, b
        The names of the racks in each group; ``*`` stands for any letters (``"MDA-A*"``).

    Returns
    -------
    float
        The length in meters; 0 when they share none, or a group has no cable. A tray study's leaves
        out the fittings, so it is a little shorter.
    """
    groups: tuple[set[str], set[str]] = (set(), set())
    for name in dict.fromkeys(x.route for x in study.loads):
        ends = [e.removeprefix("rack:") for e in (study.routes[name].a, study.routes[name].b)]
        in_a, in_b = (any(fnmatchcase(e, g) for e in ends) for g in (a, b))
        if in_a != in_b:
            groups[in_b].add(name)
    if isinstance(study, PodCabling):
        laid = _legs(study)
        both = _both(*(_spans(laid, g) for g in groups))
        return sum(hi - lo for _, lo, hi in both) / 1000
    runs = [{e.key: e.length_mm for r in g for e in study.routes[r].edges if e.kind == "run"}
            for g in groups]  # fmt: skip
    return sum(mm for k, mm in runs[0].items() if k in runs[1]) / 1000


def add_shared_trays(d: Drawing, cabling: PodCabling, found: Iterable[SharedPaths], *,
                     layer: str = "shared-trays") -> Drawing:  # fmt: skip
    """Color the trays that two MDAs share on a floor plan, with a key below it: red where one cut
    takes a pod off both, purple elsewhere.

    Parameters
    ----------
    d
        The plan of the cabling's layout, from ``spaces.floor.floor_plan``.
    cabling
        The cables.
    found
        What ``diverse_paths`` found.
    layer
        The layer to draw on, over the plan's own, so that a reader can hide it.

    Returns
    -------
    Drawing
        The plan, with the shared trays added.
    """
    d.layers.setdefault(layer, Layer(label="Trays two MDAs share"))
    shown = [(p, t) for p in found for t in p.trays]
    for p, t in sorted(shown, key=lambda x: bool(x[1].cut_off)):  # red over purple
        x0, y0, x1, y1 = tray_strip(cabling, t.tray, t.start_mm, t.end_mm)
        color, says = _SHARED_COLOR, fmt(t.length_m, "length_m", places=1)
        if t.cut_off:
            color, says = _CUT_OFF_COLOR, f"{says}; one cut takes {_listed(t.cut_off)} off both"
        d.add(Rect(x0, y0, x1 - x0, y1 - y0, fill=color, layer=layer,
                   title=f"{t.tray}: {p.a} and {p.b} for {says}"))  # fmt: skip
    bounds = d.bounds()
    if bounds is None:
        return d
    x, _, right, y = bounds
    size = max((right - x) / 140, 150)
    y += size * 1.5
    for color, says in ((_CUT_OFF_COLOR, "Shared: one cut takes a pod off both MDAs"),
                        (_SHARED_COLOR, "Shared: no pod loses both")):  # fmt: skip
        d.add(Rect(x, y, size * 1.5, size, fill=color, layer=layer))
        d.add(Text(x + size * 2, y + size / 2, says, size, anchor="start", layer=layer))
        x += size * 4 + text_width(says, size)
    return d


# --- the arithmetic ------------------------------------------------------------------------


def _legs(cabling: PodCabling) -> dict[str, dict[str, Span]]:
    """Where each route lies in each of its trays. It is in a tray once, and in the same place in
    every tray tier."""
    out: dict[str, dict[str, Span]] = defaultdict(dict)
    for (tray, _), runs in cabling._runs.items():
        for a, b, _, _, route, _ in runs:
            out[route][tray] = (a, b)
    return out


def _spans(laid: Mapping[str, Mapping[str, Span]], routes: Iterable[str]) -> dict[str, list[Span]]:
    """Where any of some routes lie: for each tray, spans that don't touch, in order."""
    by: dict[str, set[Span]] = defaultdict(set)
    for r in routes:
        for tray, at in laid.get(r, {}).items():
            by[tray].add(at)
    out: dict[str, list[Span]] = {}
    for tray, spans in by.items():
        now = out[tray] = []
        for a, b in sorted(spans):
            if now and a <= now[-1][1] + EPS:
                now[-1] = (now[-1][0], max(b, now[-1][1]))
            else:
                now.append((a, b))
    return out


def _both(one: Mapping[str, list[Span]], two: Mapping[str, list[Span]]
          ) -> list[tuple[str, float, float]]:  # fmt: skip
    """The lengths of tray in both."""
    return [(tray, max(p[0], q[0]), min(p[1], q[1]))
            for tray in one if tray in two for p in one[tray] for q in two[tray]
            if _meet(p, q)]  # fmt: skip


def _meet(p: Span, q: Span) -> bool:
    """Whether two spans have a length in common, not only an end."""
    return min(p[1], q[1]) - max(p[0], q[0]) > EPS


def _cuts(laid: Mapping[str, Mapping[str, Span]], one: Mapping[str, str], two: Mapping[str, str]
          ) -> dict[str, list[tuple[str, Span]]]:  # fmt: skip
    """For each tray, the pods whose every trunk to both MDAs goes through one length of it, and
    that length. It is 0 where they only meet, at a fitting."""
    by: dict[str, list[str]] = defaultdict(list)
    for r, pod in (*one.items(), *two.items()):
        by[pod].append(r)
    out: dict[str, list[tuple[str, Span]]] = defaultdict(list)
    for pod in sorted(set(one.values()) & set(two.values())):
        routes = [laid.get(r, {}) for r in by[pod]]
        for tray in routes[0]:
            if all(tray in r for r in routes):
                at = max(r[tray][0] for r in routes), min(r[tray][1] for r in routes)
                if at[1] - at[0] > -EPS:
                    out[tray].append((pod, at))
    return out


Place = tuple[str, int]  # a backbone tray, and how far along it another tray meets it


def _places(plan: PodPlan, lines: Iterable[TrayLines], prefix: str
            ) -> dict[str, list[tuple[float, Place]]]:  # fmt: skip
    """Each fitting where a row or cross tray meets a backbone tray, on every tray that goes through
    it: how far along that tray it is."""
    out: dict[str, list[tuple[float, Place]]] = defaultdict(list)
    used = {(p.corridor, n) for p in plan.pods for n in p.lines}
    used |= {(m.corridor, n) for m in plan.mdas for n in m.lines}
    for at in lines:
        across = [(prefix + at.cross_name(i), y) for i, y in enumerate(at.cross, 1)]
        for m in sorted({m for m, _ in used}):
            rows = [(prefix + at.row_name(plan.rows.row_number(n, 2 * m + side)), at.lines[n])
                    for c, n in used if c == m for side in (0, 1)]  # fmt: skip
            for k, x in enumerate(at.over(m)):
                backbone = prefix + at.backbone_name(m, k)
                for tray, y in (*rows, *across):
                    out[tray].append((x, (backbone, round(y))))
                    out[backbone].append((y, (backbone, round(y))))
    return out


def _crossed(laid: Mapping[str, Mapping[str, Span]],
             places: Mapping[str, list[tuple[float, Place]]], one: Mapping[str, str],
             two: Mapping[str, str]) -> dict[str, str]:  # fmt: skip
    """The pods whose every trunk to both MDAs goes through one fitting, whichever of its trays it
    is in, and the backbone tray that fitting is on."""
    through: dict[str, set[Place]] = {}
    for r, pod in (*one.items(), *two.items()):
        here = {p for tray, (lo, hi) in laid.get(r, {}).items() for v, p in places.get(tray, ())
                if lo - EPS <= v <= hi + EPS}  # fmt: skip
        through[pod] = through[pod] & here if pod in through else here
    both = set(one.values()) & set(two.values())
    return {pod: min(at)[0] for pod, at in through.items() if at and pod in both}


def _area(c: PodCabinet) -> str:
    """The pod or the MDA a cabinet is in."""
    return f"Pod {c.pod}" if c.pod else f"MDA {c.name.split('-')[1]}"


def _prefix(cabling: PodCabling, cabinets: Mapping[str, PodCabinet]) -> str:
    """What the plan was placed with before every name."""
    end = next((r.a for r in cabling.routes.values()), "")
    return next((end.removesuffix(n) for n in cabinets if n and end.endswith(n)), "")


def _by_number(name: str) -> tuple[str, int]:
    """Pods in the order of their numbers."""
    head, _, last = name.rpartition(" ")
    return head, int(last) if last.isdigit() else 0


def _listed(names: Iterable[str]) -> str:
    *some, last = names
    return f"{', '.join(some)} and {last}" if some else last
