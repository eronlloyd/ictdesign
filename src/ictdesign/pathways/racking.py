"""Floor-supported racking in a layout: what it carries, whether it is strong enough, and what it
is in the way of (#1110).

``put_up`` stands a ``supports.racking.Racking`` in a layout. Its posts are keepouts on the floor
from then on, so racks, walks and equipment routes go round them, and its beams hold every overhead
pathway whose underside is at one of its levels, in place of trapezes:

>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> from ictdesign.supports.racking import Racking
>>> lay = Layout(Floor("Hall", rect(0, 0, 8000, 5000), ceiling_mm=4000))
>>> for name, y, z in (("Data", 1600, 2700), ("Power", 3400, 2700), ("Fiber", 1600, 3100)):
...     lay.pathways.append(Pathway(name, ((900, y), (7100, y)), product="generic:ladder-12x4",
...                                 elevation_mm=z))
>>> lay = put_up(lay, Racking("Pod 1", (1000, 3000, 5000, 7000), (1000, 2200, 4000), (2700, 3100)))
>>> len(lay.floor.keepouts)
12

``check_racking`` puts every tray on it at its full rated load, the most anyone may lay in it, with
the tray itself and the aisle containment the racking frames, and checks beams, posts and what
the steel is in the way of:

>>> [(r, result)] = check_racking(lay)
>>> result.problems
()
>>> heaviest = max(result.posts, key=lambda p: p.down_kg)
>>> heaviest.x_mm, heaviest.y_mm, heaviest.down_kg
(3000, 2200, 360.1)

``pathways.assemblies.bom`` counts it with the trays. ``supports.racking`` says what the checks
leave to the structural engineer.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from functools import partial
from operator import itemgetter
from typing import TYPE_CHECKING

from ..geometry.plan import bounding_box, boxes_overlap, rect
from ..problems import Problem
from ..supports.checks import Rating
from ..supports.racking import (
    POST_KIND,
    Carried,
    Racking,
    RackingResult,
    Resting,
    analyze_racking,
    rule,
    tube,
)
from ..supports.strut import SupportError
from .clashes import Solid, solids, touching
from .components import Component, ComponentError, components
from .tap_boxes import tap_kg_per_m
from .trapezes import carried_mm
from .trapezes import own_kg_per_m as _own
from .trapezes import rated_kg_per_m as typical_kg_per_m

if TYPE_CHECKING:
    from ..geometry.plan import Box
    from ..spaces.floor import Layout
    from .services import ServiceRun

__all__ = ["put_up", "take_down", "load_kg_per_m", "loads_on", "from_slab", "cut_list",
           "check_racking", "in_the_way", "hung_over",
           "ratings"]  # fmt: skip

DOOR_REACH_MM = 300.0  # a containment's doors hang from a beam this near the aisle's end


def _posts(racking: Racking) -> list[tuple[str, Box]]:
    half = tube(racking.post).side_mm / 2
    return [(racking.label((x, y)), (x - half, y - half, x + half, y + half))
            for x, y in racking.posts]  # fmt: skip


def put_up(layout: Layout, *rackings: Racking) -> Layout:
    """The layout with these standing in it, each post a keepout from the floor to the top beams.

    Parameters
    ----------
    layout
        The layout. It is left as it is.
    rackings
        The racking to put up.

    Returns
    -------
    Layout
        A copy with them.

    Raises
    ------
    SupportError
        The layout already has one of that name.
    """
    from ..spaces.floor import Keepout

    names = [r.name for r in (*layout.racking, *rackings)]
    if twice := sorted({n for n in names if names.count(n) > 1}):
        raise SupportError(f"The layout would have two rackings named {twice[0]!r}.")
    posts = [Keepout(name, rect(x0, y0, x1 - x0, y1 - y0), POST_KIND, 0.0, r.levels_mm[-1])
             for r in rackings for name, (x0, y0, x1, y1) in _posts(r)]  # fmt: skip
    floor = replace(layout.floor, keepouts=[*layout.floor.keepouts, *posts])
    return replace(layout, floor=floor, racking=[*layout.racking, *rackings])


def take_down(layout: Layout, name: str) -> Layout:
    """The layout without the racking of this name and its posts."""
    gone = next((r for r in layout.racking if r.name == name), None)
    if gone is None:
        raise SupportError(f"The layout has no racking named {name!r}.")
    posts = {n for n, _ in _posts(gone)}
    keep = [k for k in layout.floor.keepouts if k.kind != POST_KIND or k.name not in posts]
    return replace(layout, floor=replace(layout.floor, keepouts=keep),
                   racking=[r for r in layout.racking if r is not gone])  # fmt: skip


def load_kg_per_m(c: Component, own_kg_per_m: float | None = None,
                  most_kg_per_m: float | None = None) -> float:  # fmt: skip
    """What a meter of a pathway puts on its supports: its full rated load and its own weight.

    Parameters
    ----------
    c
        One of its pieces.
    own_kg_per_m
        Its own weight; ``trapezes.own_kg_per_m`` when left out.
    most_kg_per_m
        The most a meter of it may hold, from its maker; the typical rating (``rated_kg_per_m``)
        when left out.

    Returns
    -------
    float
        The load, in kg. A carrier with no rated load counts with its own weight only.
    """
    own = _own(c) if own_kg_per_m is None else own_kg_per_m
    return (most_kg_per_m or typical_kg_per_m(c) or 0.0) + own


def loads_on(layout: Layout, racking: Racking, parts: Sequence[Component] | None = None, *,
             kg_per_m: Mapping[str, float] | None = None,
             rated_kg_per_m: Mapping[str, float] | None = None
             ) -> tuple[list[Carried | Resting], list[Problem]]:  # fmt: skip
    """What a racking in the layout carries, and the warnings about loads nobody knows.

    Busways, busbars and pipes (``pathways.services``) lie on the level at their underside, or
    hang from the next one above, at their own weight, a pipe full.

    Each beam takes a pathway from halfway to its support before to halfway to the next, or what a
    tray that runs on over its supports puts there, if that is more (``trapezes.carried_mm``), at
    the tray's full rated load. So the beams hold a little more than the whole between them.
    The tray's own weight and the containment's are assumptions of ours, in ``data/racking.toml``.

    Parameters
    ----------
    layout
        The layout.
    racking
        One of its rackings.
    parts
        The layout's pathway components; ``components(layout)`` by default.
    kg_per_m
        The weight of a pathway itself, by its name, in place of the assumed one; for a carrier
        with no rated load, such as conduit, the weight of its cables as well.
    rated_kg_per_m
        The most a pathway may hold in each meter, by its name, from its maker. Without it a tray
        counts at the typical rating of its kind (``pathways.trapezes.rated_kg_per_m``), which a
        stronger tray, or one with closer supports, is rated above.

    Returns
    -------
    tuple[list[Carried | Resting], list[Problem]]
        The loads for ``supports.racking.analyze_racking``, and the warnings.
    """
    layout = layout.unstacked()
    parts = components(layout) if parts is None else parts
    given, most = kg_per_m or {}, rated_kg_per_m or {}
    if unknown := sorted({*given, *most} - {w.name for w in layout.pathways}):
        raise ComponentError(f"No pathway named {', '.join(unknown)}.")
    length_mm, taps = carried_mm(parts), tap_kg_per_m(layout)
    out: list[Carried | Resting] = []
    unrated = set()
    for c in parts:
        if c.kind != "support" or c.mount != f"racking:{racking.name}":
            continue
        if typical_kg_per_m(c) is None and c.pathway not in given and c.pathway not in most:
            unrated.add(c.pathway)
        (x, y, z), (ux, _) = c.points[0], c.arms[0]
        kg = load_kg_per_m(c, given.get(c.pathway), most.get(c.pathway))
        kg = (kg + taps.get(c.pathway, 0.0)) * length_mm[c.key] / 1000
        out.append(Resting(c.key, (x, y), 1 if abs(ux) > 0.5 else 0, z, c.width_mm, kg))
    out += [Carried(r.name, *r.points, r.elevation_mm, r.kg_per_m + taps.get(r.name, 0.0),
                    r.width_mm)
            for r in layout.service_runs if _on(racking, r)]  # fmt: skip
    problems = [Problem("load-unknown", f"{name} has no rated load, so {racking.name} is checked "
                        "without its cables: give its weight in kg_per_m, or what it may "
                        "hold in rated_kg_per_m.", (name, racking.name),
                        "warning") for name in sorted(unrated)]  # fmt: skip
    found, more = _containment(layout, racking)
    return out + found, problems + more


def ratings(racking: Racking, parts: Iterable[Component],
            rated_kg_per_m: Mapping[str, float] | None = None) -> tuple[Rating, ...]:  # fmt: skip
    """The load in each meter of every pathway on a racking that ``loads_on`` counts: what its maker
    gives, or else what is typical of its kind."""
    most = rated_kg_per_m or {}
    out = {}
    for c in parts:
        if c.kind == "support" and c.mount == f"racking:{racking.name}" and c.pathway not in out:
            kg = most.get(c.pathway) or typical_kg_per_m(c)
            if kg is not None:
                out[c.pathway] = Rating(c.pathway, round(kg, 1), c.pathway in most,
                                        round(_own(c), 1))  # fmt: skip
    return tuple(out.values())


def from_slab(layout: Layout, racking: Racking, carried: Iterable[Carried | Resting] = ()
              ) -> tuple[Racking, list[Carried | Resting]]:  # fmt: skip
    """A racking and its loads as they stand on the slab. Over a raised floor the posts go through
    it, so they are longer by its height than the heights over the floor say; the panels don't hold
    them sideways. One whose ``footing`` is the panels stands on those, and comes back as it is.

    Parameters
    ----------
    layout
        The layout. Its ``Structure`` gives the raised floor's height, if it has one.
    racking
        One of its rackings.
    carried
        What it carries, from ``loads_on``; nothing by default.

    Returns
    -------
    tuple[Racking, list[Carried | Resting]]
        Both with every height from the slab, for ``supports.racking.analyze_racking``.
    """
    up = layout.floor.structure.raised_floor_mm or 0.0
    if racking.footing == "panels":
        up = 0.0
    levels = tuple(z + up for z in racking.levels_mm)
    return replace(racking, levels_mm=levels), [replace(c, z_mm=c.z_mm + up) for c in carried]


def cut_list(layout: Layout) -> list[tuple[int, str, int]]:
    """What to cut for every racking in the layout, as ``Racking.cut_list`` has it, with the posts
    measured from where they stand: through a raised floor, from the slab."""
    cuts: dict[tuple[str, int], int] = {}
    for r in layout.racking:
        for n, part, mm in from_slab(layout, r)[0].cut_list():
            cuts[part, mm] = cuts.get((part, mm), 0) + n
    return [(n, part, mm) for (part, mm), n in cuts.items()]


def hung_over(racking: Racking, parts: Sequence[Component]) -> list[Problem]:
    """A warning for each pathway over a racking that rests on none of its levels, so that it goes
    on hanging from the building.

    Parameters
    ----------
    racking
        The racking, put up in the layout.
    parts
        The layout's pathway components.

    Returns
    -------
    list[Problem]
        The warnings.
    """
    x0, y0, x1, y1 = racking.box_mm
    places: dict[tuple[str, float], int] = {}
    for c in parts:
        x, y, z = min(c.points, key=itemgetter(2))
        if (c.kind == "support" and c.mount == "trapeze" and x0 <= x <= x1 and y0 <= y <= y1
                and racking.level_under(z) is None):  # fmt: skip
            places[c.pathway, z] = places.get((c.pathway, z), 0) + 1
    out = []
    for (name, z), n in places.items():
        where = (f"over {racking.name}'s top level" if z > racking.levels_mm[-1]
                 else f"at none of {racking.name}'s levels")  # fmt: skip
        out.append(Problem("racking-missed", f"{name} is {where}, at {z:g} mm: it hangs from the "
                           f"building at {n} place{'' if n == 1 else 's'}.", (name, racking.name),
                           "warning"))  # fmt: skip
    return out


def _on(racking: Racking, run: ServiceRun) -> bool:
    """Whether a busway, busbar or pipe lies over a racking, above the floor and not above its
    top."""
    return (run.elevation_mm >= 0 and boxes_overlap(racking.box_mm, run.box_mm)
            and run.elevation_mm <= racking.levels_mm[-1] + 1.0)  # fmt: skip


def _away(a: float, b: float) -> float:
    return abs(a - b)


def _containment(layout: Layout, racking: Racking) -> tuple[list[Carried | Resting], list[Problem]]:
    """The roof and the doors of each closed aisle under the racking, hung from its beams."""
    from ..spaces.containment import closures

    out: list[Carried | Resting] = []
    problems = []
    for c in closures(layout) if layout.containment else ():
        x0, y0, x1, y1 = c.box_mm
        rx0, ry0, rx1, ry1 = racking.box_mm
        mid = ((x0 + x1) / 2, (y0 + y1) / 2)
        if not (rx0 <= mid[0] <= rx1 and ry0 <= mid[1] <= ry1):
            continue
        top = c.containment.top_mm(layout)
        wide = (x1 - x0) if c.upright else (y1 - y0)
        axis = 0 if c.upright else 1  # the beam over a door runs across the aisle
        lines = racking.across(axis, mid[axis], c.door_mm)
        ends, framed = [], []
        for end in (y0, y1) if c.upright else (x0, x1):
            # A beam this near the end carries the doors, and the roof reaches it.
            near = min(lines, key=partial(_away, end), default=math.inf)
            framed.append(_away(end, near) <= DOOR_REACH_MM)
            at = near if framed[-1] else end
            ends.append((mid[0], at) if c.upright else (at, mid[1]))
        if c.containment.roof:
            out.append(Carried(f"{c.label} roof", ends[0], ends[1], top,
                               rule("roof-weight-kg-m2") * wide / 1000, wide))  # fmt: skip
        if not c.containment.doors:
            continue
        kg = rule("door-weight-kg-m2") * c.door_mm * top / 1e6
        for spot, ok in zip(ends, framed, strict=True):
            if ok:
                out.append(Resting(f"{c.label} doors", spot, axis, top, c.door_mm, kg))
            else:
                problems.append(Problem("containment-door", f"{racking.name} has no beam across "
                                        f"the end of {c.label} at {spot[1 - axis]:g} to hang its "
                                        "doors from.", (c.label, racking.name),
                                        "warning"))  # fmt: skip
    return out, problems


def in_the_way(layout: Layout, racking: Racking) -> list[Problem]:
    """What a racking's steel is in the way of: racks and the room they need to roll under the
    beams, aisles, pathways it does not hold, the building, sprinklers, lights and the ceiling. Its
    base plates are held against the cabinets too, unless they are down on the slab under a raised
    floor.

    Parameters
    ----------
    layout
        The layout, with or without the racking put up.
    racking
        The racking.

    Returns
    -------
    list[Problem]
        The problems, the racking's name first in their ``refs``.
    """
    from ..spaces.hall import top_mm
    from ..spaces.keys import rack_name

    out = []
    posts = _posts(racking)
    own = {name for name, _ in posts}
    top = racking.levels_mm[-1]
    side = tube(racking.beam).side_mm

    def say(kind: str, what: str, *refs: str) -> None:
        out.append(Problem(kind, what, (racking.name, *refs)))

    if top > layout.floor.ceiling_mm:
        say("racking-ceiling", f"{racking.name} is {top:g} mm high, over the ceiling at "
            f"{layout.floor.ceiling_mm:g} mm.")  # fmt: skip
    for p in layout.racks:
        name = rack_name(layout, p)
        for post, box in posts:
            if boxes_overlap(box, p.box_mm):
                say("racking-cabinet", f"{post} stands in {name}.", post, name)
        if boxes_overlap(racking.box_mm, p.box_mm) and top_mm(p) > racking.clear_mm:
            say("racking-low", f"{name} is {top_mm(p):g} mm tall and does not roll in under the "
                f"beams of {racking.name}, {racking.clear_mm:g} mm clear.", name)  # fmt: skip
    for *_, kind, _, aisle in layout.aisles():
        for post, box in posts:
            if boxes_overlap(box, aisle):
                say("racking-aisle", f"{post} stands in a {kind} aisle.", post)
    if racking.footing == "panels" or not layout.floor.structure.raised_floor_mm:
        out += _plates(layout, racking)
    steel = [(box, 0.0, top, post) for post, box in posts]
    for (ax, ay), (bx, by), z in racking.pieces:
        h = side / 2
        steel.append(((ax - h, ay - h, bx + h, by + h), z - side, z, f"a beam of {racking.name}"))
    for k in layout.floor.keepouts:
        if k.kind == POST_KIND and k.name in own:
            continue
        high = layout.floor.ceiling_mm if k.z_max_mm is None else k.z_max_mm
        # A reserved area is floor to keep free: beams pass over it, as trays do.
        solid = steel[: len(posts)] if k.kind == "reserved" else steel
        hit = next((s[3] for s in solid if boxes_overlap(s[0], bounding_box(k.outline))
                    and s[1] < high and k.z_min_mm < s[2]), None)  # fmt: skip
        if hit:
            say("racking-clash", f"{hit[0].upper()}{hit[1:]} runs into {k.name} ({k.kind}).",
                k.name)  # fmt: skip
    for w in layout.unstacked().pathways:
        for hit in touching((Solid(s[3], *s[:3]) for s in steel), solids(w), slack_mm=1)[:1]:
            say("racking-clash", f"{hit[0].upper()}{hit[1:]} runs into {w.name}.", w.name)
    for r in layout.service_runs:
        run = Solid(r.name, r.box_mm, r.elevation_mm, r.elevation_mm + r.height_mm)
        for hit in touching((Solid(x[3], *x[:3]) for x in steel), [run], slack_mm=1)[:1]:
            say("racking-clash", f"{hit[0].upper()}{hit[1:]} runs into {r.name}.", r.name)
    return out


def _plates(layout: Layout, racking: Racking) -> list[Problem]:
    """The base plates that lie under a cabinet, or so near one that a drill doesn't reach their
    anchors with the cabinet in place."""
    from ..spaces.keys import rack_name

    half_x, half_y = (v / 2 for v in racking.plate)
    near = max(rule("drill-room-mm") - rule("anchor-edge-mm"), 0.0)
    under: dict[str, str] = {}
    tight: dict[str, str] = {}
    for post, box in _posts(racking):
        if any(boxes_overlap(box, p.box_mm) for p in layout.racks):
            continue  # the post itself stands in a cabinet, which is said already
        x, y = (box[0] + box[2]) / 2, (box[1] + box[3]) / 2
        for p in layout.racks:
            for found, more in ((under, 0.0), (tight, near)):
                a, b = half_x + more, half_y + more
                if boxes_overlap((x - a, y - b, x + a, y + b), p.box_mm):
                    found.setdefault(post, rack_name(layout, p))
                    break
    size = f"{racking.plate[0]:g} by {racking.plate[1]:g} mm"
    out = []
    if under and racking.plate_mm:
        out += [Problem("racking-plate", f"The base plate of {post}, {size}, lies under {name}.",
                        (racking.name, post, name)) for post, name in under.items()]  # fmt: skip
    elif under:
        post, name = next(iter(under.items()))
        out.append(Problem("racking-plate", f"{racking.name} has no base plate chosen, and one "
                           f"{size} would lie under cabinets at {len(under)} of its "
                           f"{len(racking.posts)} posts ({name} first): give plate_mm, narrow "
                           "along the row.", (racking.name, post, name), "warning"))  # fmt: skip
    if tight and racking.plate_mm:
        post, name = next(iter(tight.items()))
        out.append(Problem("racking-plate", f"A drill has no room beside the cabinets for the "
                           f"anchors at {len(tight)} of the {len(racking.posts)} posts of "
                           f"{racking.name} ({name} first): anchor the racking before they roll "
                           "in.", (racking.name, post, name), "warning"))  # fmt: skip
    return out


def check_racking(layout: Layout, parts: Sequence[Component] | None = None, *,
                  kg_per_m: Mapping[str, float] | None = None,
                  rated_kg_per_m: Mapping[str, float] | None = None
                  ) -> list[tuple[Racking, RackingResult]]:  # fmt: skip
    """Every racking in the layout under all it carries, with what its steel is in the way of.

    Parameters
    ----------
    layout
        The layout.
    parts, kg_per_m, rated_kg_per_m
        As for ``loads_on``.

    Returns
    -------
    list[tuple[Racking, RackingResult]]
        Each racking and its result.
    """
    layout = layout.unstacked()
    parts = components(layout) if parts is None else parts
    out = []
    for r in layout.racking:
        carried, problems = loads_on(layout, r, parts, kg_per_m=kg_per_m,
                                     rated_kg_per_m=rated_kg_per_m)  # fmt: skip
        found = analyze_racking(*from_slab(layout, r, carried))
        out.append((r, replace(found, problems=(*found.problems, *problems,
                                                *in_the_way(layout, r),
                                                *hung_over(r, parts)),
                                ratings=ratings(r, parts, rated_kg_per_m))))  # fmt: skip
    return out
