"""How the cables of a hall get where they are going, as an animation: the bundles of each pod
along their trays, how full that makes the trays, then one cable from end to end.

A hall has tens of thousands of cables, too many to draw one by one. ``add_routes`` draws one line
for each route of a ``planning.floor.pod_cables.PodCabling``, a pair of cabinets and every cable
between them, and one route again on its own, to trace. Each line carries its ends, length and
number of cables as data, so a style file can color them and a page can list them.

``distribution`` writes the steps that explain them, a ``draw.sequence.Sequence`` to play as it is
or to change first. Its captions take their numbers from the drawing, and from ``tray_data`` for
the trays:

>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.draw.sequence import script, timeline
>>> from ictdesign.planning.floor.pod_cables import PodCable, add_fills, cabling
>>> from ictdesign.planning.floor.pod_fit import fit_pods
>>> from ictdesign.planning.floor.pods import PodRacks
>>> from ictdesign.planning.floor.rows import Room, Spacing
>>> from ictdesign.routing.tray_study import TrayAssembly
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.floor_plan import floor_plan
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> sizes = Spacing(aisle_mm=(1829, 2440), corridor_mm=(1830, 3050), row_cabinets=(10, 26))
>>> racks = PodRacks(su=("NET", "R1", "R2", "R3"), sus=8, network=(("SPINE", 4),), mda=4, mdas=1)
>>> plan = fit_pods(Room(30_000, 20_000), sizes, racks).best
>>> hall = plan.place(Layout(Floor("Hall", rect(0, 0, 30_000, 20_000), ceiling_mm=4000)),
...                   Rack(rack_type("generic-cabinet-42u-600x1070")))
>>> cord = TrayAssembly("MPO cord", CableLine.custom(3.0, 1, label="MPO cord"))
>>> laid = cabling(plan, hall, [PodCable(cord, "R*", "NET", 36, within="su"),
...                             PodCable(cord, "NET", "SPINE", 27)])
>>> drawing = add_routes(add_fills(floor_plan(hall), laid), laid)
>>> steps, trays = distribution(laid), tray_data(laid)
>>> print(script(steps, drawing, trays))
1. The trays are up, with no cables in them yet
2. Pod 1: 1,728 cables in 56 bundles, one for each route
3. Pod 2: 1,728 cables in 56 bundles, one for each route
4. Pod 3: 1,728 cables in 56 bundles, one for each route
5. Pod 4: 1,728 cables in 56 bundles, one for each route
6. Pod 5: 1,728 cables in 56 bundles, one for each route
7. All 8,640 cables are in: the fullest tray has used 9 % of its limit
8. One of them, from P01-SU08-NET to P01-SPINE2: 18.09 m, in a bundle of 27
>>> timeline(steps, drawing, data=trays).end_s < 60
True

This module is provisional: names may change before it is stable.
"""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from itertools import batched

from ...draw import Circle, Drawing, Layer, Meta, Polyline, Style
from ...draw.sequence import Action, Side, Step, Value
from ...draw.sequence import Sequence as Story
from ...precision import fmt
from .pod_cables import PodCabling
from .rules import RuleError

__all__ = ["add_routes", "distribution", "tray_data"]

ROUTES, TRACE = "cable-routes", "cable-trace"  # the layers


def add_routes(d: Drawing, cabling: PodCabling, *, trace: str = "") -> Drawing:
    """Draw a hall's cables over its floor plan, a line for each route, and one route to trace.

    A line has the kind ``cable-route`` and an id ``cables:<pod>:<route>``, with the pod 0 for
    cables that touch none. Its data are the ends ``a`` and ``b``, the ``pod``, how many ``cables``
    it stands for, what they are (``assembly``) and the ``length_m`` of each. The route to trace is
    ``trace:way``, of the kind ``cable-trace``, between the dots ``trace:a`` and ``trace:b``.

    Parameters
    ----------
    d
        The plan of the cabling's layout, from ``spaces.floor_plan.floor_plan`` or
        ``planning.floor.hall_results.plan``.
    cabling
        The cables.
    trace
        The route to trace, by its name in the cabling's ``routes``; the longest by default.

    Returns
    -------
    Drawing
        The plan, with the lines added.

    Raises
    ------
    RuleError
        There is no such route.
    """
    chosen = _traced(cabling, trace)
    wide = max(d.view[2] / 550, 20.0)
    d.layers.setdefault(ROUTES, Layer(label="Cable routes"))
    d.layers.setdefault(TRACE, Layer(label="One route"))
    d.styles.setdefault("cable-route", Style(stroke="#1d2f8f", width=wide, layer=ROUTES))
    d.styles.setdefault("cable-trace", Style(stroke="#c2410c", width=2 * wide, layer=TRACE))
    d.styles.setdefault("cable-end", Style(fill="#c2410c", stroke="#ffffff", width=wide / 2,
                                           layer=TRACE))  # fmt: skip
    pods = _pods(cabling)
    many: dict[str, int] = defaultdict(int)
    kinds: dict[str, dict[str, None]] = defaultdict(dict)
    for load in cabling.loads:
        many[load.route] += load.quantity
        kinds[load.route][load.assembly] = None

    def meta(id_: str, kind: str, name: str) -> Meta:
        r = cabling.routes[name]
        return Meta.of(id_, kind, a=r.a, b=r.b, pod=pods[name], cables=many[name],
                       assembly=", ".join(kinds[name]),
                       length_m=fmt(r.length_mm / 1000, "length_m", unit=False))  # fmt: skip

    for name, r in cabling.routes.items():
        d.add(Polyline(cabling.points(r), style="cable-route",
                       meta=meta(f"cables:{pods[name]}:{name}", "cable-route", name),
                       title=f"{name}: {many[name]:,} cables"))  # fmt: skip
    way = cabling.points(cabling.routes[chosen])
    d.add(Polyline(way, style="cable-trace", meta=meta("trace:way", "cable-trace", chosen),
                   title=chosen))  # fmt: skip
    for (x, y), end in ((way[0], "a"), (way[-1], "b")):
        d.add(Circle(x, y, 3 * wide, style="cable-end", meta=Meta(f"trace:{end}", "cable-end")))
    return d


def tray_data(cabling: PodCabling) -> dict[str, dict[str, object]]:
    """What the cables make of each tray, by the ids that it and its legs have on a floor plan
    (``pathway:Row 1 tray`` and ``pathway:Row 1 tray:1``): a table to give as ``data`` to
    ``draw.sequence.timeline`` or to ``draw.styles.apply_style``.

    Parameters
    ----------
    cabling
        The cables.

    Returns
    -------
    dict[str, dict[str, object]]
        For each tray with cables, at the place and in the tier nearest its limit: its
        ``cables``, ``fill_pct``, ``limit_pct``, and ``used_pct``, the share of that limit in
        use. A tray with no limit has neither of the last two.
    """
    from ...routing.density_report import limit_share

    legs = {w.name: len(w.boxes()) for w in cabling.layout.pathways}
    out: dict[str, dict[str, object]] = {}
    for f in sorted(cabling.fills(), key=lambda f: limit_share(f) or 0.0):  # the fullest stays
        told: dict[str, object] = {"cables": f.cables, "fill_pct": f.fill_pct}
        if f.limit_pct and (share := limit_share(f)) is not None:
            told |= {"limit_pct": f.limit_pct, "used_pct": round(share, 1)}
        if f.cables:
            out[f"pathway:{f.pathway}"] = told
            for n in range(legs.get(f.pathway, 0)):
                out[f"pathway:{f.pathway}:{n + 1}"] = told
    return out


def distribution(cabling: PodCabling, *, trace: str = "", most_steps: int = 6) -> Story:
    """The steps that show where a hall's cables go, on the drawing of ``add_routes``.

    The empty trays come first, then the bundles of each pod, then how full the trays are, then one
    route on its own from end to end. Play them with ``draw.sequence.timeline(steps, drawing,
    data=tray_data(cabling))``. The plan needs its fills, from ``pod_cables.add_fills``, which
    ``planning.floor.hall_results.plan`` has already.

    Parameters
    ----------
    cabling
        The cables.
    trace
        The route to trace, the same as ``add_routes`` was given.
    most_steps
        The most steps for the pods' bundles; with more pods than this, some share a step.

    Returns
    -------
    Sequence
        The steps.

    Raises
    ------
    RuleError
        There is no such route, or ``most_steps`` is less than 1.
    """
    if most_steps < 1:
        raise RuleError(f"The pods take at least one step, not {most_steps}.")
    chosen = cabling.routes[_traced(cabling, trace)]
    pods = sorted(set(_pods(cabling).values()), key=lambda n: (n == 0, n))
    traced = ("trace:way",)
    steps = [Step("trays", "The trays are up, with no cables in them yet")]
    for some in batched(pods, math.ceil(len(pods) / most_steps)):
        ids = tuple(f"cables:{n}:*" for n in some)
        bundles = tuple(Action("draw_in", (i,), for_s=2.5, start="with") for i in ids)
        steps.append(Step(
            f"pods-{some[0]}", f"{_named(some)}: {{cables}} cables in {{routes}} bundles, one for "
            "each route", bundles,
            values=(Value("cables", "cables", ids, of="sum"), Value("routes", parts=ids,
                                                                    of="count"))))  # fmt: skip
    trays = [f for f in cabling.fills() if f.cables]
    total = Value("cables", "cables", kind="cable-route", of="sum")
    said, values = "All {cables} cables are in", [total]
    if trays and all(f.limit_pct for f in trays):
        said += ": the fullest tray has used {used} % of its limit"
        ids = tuple(dict.fromkeys(f"pathway:{f.pathway}" for f in trays))
        values.append(Value("used", "used_pct", ids, of="max", digits=0))
    steps.append(Step("fill", said, (Action("hide", kind="cable-route", for_s=1),
                                     Action("show", layer="fills", for_s=1.5, start="with")),
                      values=tuple(values)))  # fmt: skip
    slack = ""
    if cabling.slack_mm:
        slack = f" with {fmt(cabling.slack_mm / 1000, 'length_m')} of slack at each end"
    way, across = cabling.points(chosen), [x for x, _ in cabling.layout.floor.outline]
    middle = (min(across) + max(across)) / 2  # a name goes toward it, where there is room
    sides: list[Side] = ["top-right" if x < middle else "top-left" for x, _ in (way[0], way[-1])]
    steps.append(Step(
        "trace", f"One of them, from {chosen.a} to {chosen.b}: {{length}} m{slack}, in a bundle "
        "of {cables}",
        (Action("hide", layer="fills", for_s=0.6),
         Action("show", ("trace:a",), start="with"),
         Action("label", ("trace:a",), text=chosen.a, side=sides[0], stay="step"),
         Action("draw_in", traced, for_s=4),
         Action("show", ("trace:b",), for_s=0.2),
         Action("label", ("trace:b",), text=chosen.b, side=sides[1], stay="step")),
        pause_s=3, values=(Value("length", "length_m", traced), Value("cables", "cables", traced)),
    ))  # fmt: skip
    return Story("Where the cables go", tuple(steps))


def _traced(cabling: PodCabling, trace: str) -> str:
    if not cabling.routes:
        raise RuleError("There are no cables here to draw.")
    if not trace:
        return max(cabling.routes, key=lambda n: cabling.routes[n].length_mm)
    if trace not in cabling.routes:
        raise RuleError(f"There is no route {trace!r}, such as {next(iter(cabling.routes))!r}.")
    return trace


def _pods(cabling: PodCabling) -> dict[str, int]:
    """The pod that each route belongs to, by name: 0 when neither end is in one."""
    named = cabling.cabinets
    return {n: named[r.a].pod or named[r.b].pod for n, r in cabling.routes.items()}


def _named(pods: Sequence[int]) -> str:
    there = [str(n) for n in pods if n]
    if not there:
        return "Outside the pods"
    other = " and the rest" if 0 in pods else ""
    if len(there) == 1:
        return f"Pod {there[0]}{other}"
    joint = "and" if len(there) == 2 else "to"
    return f"Pods {there[0]} {joint} {there[-1]}{other}"
