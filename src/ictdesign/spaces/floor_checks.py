"""Checks of a floor layout: racks on the floor and clear of keepouts, each other and their
clearances, on the tile grid, in line with their row, inside their space, within the floor's
load rating, under a pathway; spaces on the floor and clear of each other,
perforated tiles, power separation and row ends.

``Layout.check`` runs them; the names are re-exported from ``spaces.floor``.
"""

from dataclasses import replace

from ..geometry.plan import (
    Box,
    bounding_box,
    box_inside,
    boxes_overlap,
    grow_box,
    polygon_within,
    polygons_overlap,
)
from ..precision import within
from .floor import SERVED_BY, SPACE_KINDS, G, Layout, Pathway, PlacedRack, Problem, Structure
from .keys import duplicates, keepout_key, pathway_key, rack_key, space_key

OFF_FLOOR_MM = 100.0  # a room may reach this far past the floor's edge: into a wall, no more


def over_ratings(structure: Structure, *, spread_kn_m2: float = 0.0, foot_kn: float = 0.0,
                 wheel_kn: float = 0.0) -> tuple[str, ...]:  # fmt: skip
    """Which of a floor's ratings a load is over.

    Parameters
    ----------
    structure
        The floor's ratings. One it doesn't have is not checked.
    spread_kn_m2
        The load spread over the floor it takes.
    foot_kn
        The load on one foot at rest.
    wheel_kn
        The load on one wheel on the move.

    Returns
    -------
    tuple[str, ...]
        ``distributed``, ``concentrated`` and ``rolling``, those it is over.

    >>> over_ratings(Structure(7.2, rolling_kn=4.0), spread_kn_m2=8.3, foot_kn=3.6, wheel_kn=7.2)
    ('distributed', 'rolling')
    """
    pairs = (("distributed", spread_kn_m2, structure.distributed_kn_m2),
             ("concentrated", foot_kn, structure.concentrated_kn),
             ("rolling", wheel_kn, structure.rolling_kn))  # fmt: skip
    return tuple(name for name, load, rating in pairs if rating and not within(load, rating))


def with_rack_keys(layout: Layout, problems: list[Problem]) -> list[Problem]:
    """The problems with the keys of the racks their ``refs`` count, ahead of their other keys.

    Parameters
    ----------
    layout
        The layout the problems are of.
    problems
        The problems.

    Returns
    -------
    list[Problem]
        The problems, in the same order.
    """
    known: dict[int, str] = {}  # a key can take a walk through the racks, so each is made once
    out = []
    for p in problems:
        if p.refs:
            for i in p.refs:
                if i not in known:
                    known[i] = rack_key(layout, layout.racks[i])
            racks = tuple(known[i] for i in p.refs)
            p = replace(p, keys=(*racks, *(k for k in p.keys if k not in racks)))
        out.append(p)
    return out


def check_layout(layout: Layout) -> list[Problem]:
    """Everything in ``layout`` that does not fit or line up; ``Problem.warning`` marks advice.

    ``Layout.check`` calls it.
    """
    fl = layout.floor
    out: list[Problem] = []
    names = [layout.label(p) for p in layout.racks]
    boxes = [p.box_mm for p in layout.racks]  # once: each is compared with every other
    for i, p in enumerate(layout.racks):
        b = boxes[i]
        if not box_inside(b, fl.outline):
            out.append(Problem("floor", f"{names[i]} is not wholly on the floor.", (i,)))
        for k in fl.keepouts:
            if k.on_floor and boxes_overlap(b, bounding_box(k.outline)):
                out.append(Problem("keepout", f"{names[i]} stands on {k.name}.", (i,),
                                   keys=(keepout_key(k),)))  # fmt: skip
        for j in range(i + 1, len(layout.racks)):
            if boxes_overlap(b, boxes[j]):
                out.append(Problem("overlap", f"{names[i]} overlaps {names[j]}.", (i, j)))
        for side, z in p.zones():
            near = [j for j, q in enumerate(boxes) if j != i and boxes_overlap(z, q)]
            kept = [k for k in fl.keepouts
                    if k.on_floor and boxes_overlap(z, bounding_box(k.outline))]  # fmt: skip
            hits = [names[j] for j in near] + [k.name for k in kept]
            if hits:
                out.append(Problem("clearance", f"{names[i]}: {side} clearance is blocked "
                                   f"by {', '.join(hits)}.", (i,),
                                   keys=(*(rack_key(layout, layout.racks[j]) for j in near),
                                         *(keepout_key(k) for k in kept))))  # fmt: skip
            elif not box_inside(z, fl.outline):
                out.append(Problem("clearance", f"{names[i]}: {side} clearance runs past "
                                   "the floor's edge.", (i,)))  # fmt: skip
        g = fl.tiles
        if g:
            (ax, ay), _ = p.front_edge
            if (p.facing in ("north", "south") and not g.on_line(ay, 1)) or (
                p.facing in ("east", "west") and not g.on_line(ax, 0)
            ):
                out.append(Problem("grid", f"{names[i]}: front is not on a tile edge.", (i,)))
        if p.space and not p.space.holds(b):
            out.append(Problem("space", f"{names[i]} is not wholly in {p.space.name}.", (i,),
                               keys=(space_key(p.space),)))  # fmt: skip
        if over_ratings(fl.structure, spread_kn_m2=p.load_kn_m2):
            out.append(Problem("load", f"{names[i]}: {p.load_kn_m2:.1f} kN/m² over its "
                               f"footprint is more than the floor's "
                               f"{fl.structure.distributed_kn_m2:g} kN/m².", (i,)))  # fmt: skip
        telecom = [w for w in layout.pathways if w.service != "power"]
        if layout.pathways and not any(
            boxes_overlap(grow_box(b, 50), pb) for w in telecom for pb in w.boxes()
        ):
            out.append(Problem("pathway", f"{names[i]} has no pathway over or under it.",
                               (i,)))  # fmt: skip
    out += _check_more(layout, names)
    from .hall import check_heights

    out += check_heights(layout, names)
    if layout.profile:
        from .hall import check_profile

        out += check_profile(layout, names=names)
    groups: dict[str, list[int]] = {}
    for i, p in enumerate(layout.racks):
        if p.group:
            groups.setdefault(p.group.slug, []).append(i)
    for slug, idx in groups.items():
        fronts = {round(layout.racks[i].front_edge[0][1 if layout.racks[i].facing in
                                                     ("north", "south") else 0])
                  for i in idx}  # fmt: skip
        facings = {layout.racks[i].facing for i in idx}
        if len(fronts) > 1 or len(facings) > 1:
            out.append(Problem("alignment", f"Row {slug}: fronts are not in one line.",
                               tuple(idx)))  # fmt: skip
    from .racks import rack_height

    for slug, idx in _by_type(layout.racks).items():
        h = rack_height(layout.racks[idx[0]].rack.rack_type)
        if h.basis != "published":
            which = names[idx[0]] if len(idx) == 1 else f"{len(idx)} racks"
            out.append(Problem("derived-height", f"{which} ({slug}): height {h.mm:g} mm is "
                               f"derived from {h.source}; give the rack type's "
                               "outer_height_mm for 3D export.", tuple(idx)))  # fmt: skip
    return with_rack_keys(layout, out) + duplicates(layout)


def _check_more(layout: Layout, names: list[str]) -> list[Problem]:
    """Point and rolling loads, tile seams, spaces, perforated tiles and separation."""
    from .raised_floor import floor_rule

    fl, st = layout.floor, layout.floor.structure
    out: list[Problem] = []
    g = fl.tiles
    for i, p in enumerate(layout.racks):
        per_caster = p.weight_kg * G / 1000 / max(st.casters, 1)
        foot_kn = per_caster
        if st.raised_floor_mm:  # it rarely stands evenly, and a panel has one foot on it
            foot_kn = max(per_caster, p.weight_kg * G / 1000 * floor_rule("uneven-foot-share"))
        over = over_ratings(st, foot_kn=foot_kn, wheel_kn=per_caster)
        if "concentrated" in over:
            out.append(
                Problem(
                    "load",
                    f"{names[i]}: up to {foot_kn:.2f} kN on one of its "
                    f"{st.casters} feet is more than a tile's "
                    f"{st.concentrated_kn:g} kN concentrated load.",
                    (i,),
                )
            )
        if "rolling" in over:
            out.append(Problem("load", f"{names[i]}: {per_caster:.2f} kN a caster is more "
                               f"than the {st.rolling_kn:g} kN rolling load; roll it in "
                               "empty or over plates.", (i,)))  # fmt: skip
        if g:
            w = p.size_mm[0] if p.facing in ("north", "south") else p.size_mm[1]
            pitch = g.pitch_mm if p.facing in ("north", "south") else g.py
            edge = p.box_mm[0] if p.facing in ("north", "south") else p.box_mm[1]
            axis = 0 if p.facing in ("north", "south") else 1
            if abs(w / pitch - round(w / pitch)) < 1e-6 and not g.on_line(edge, axis):
                out.append(Problem("grid", f"{names[i]} straddles a tile seam: its sides "
                                   "are off the tile lines.", (i,)))  # fmt: skip
    # spaces: overlaps, size and the cabling hierarchy
    for n, sa in enumerate(layout.spaces):
        if not polygon_within(sa.outline, fl.outline, tol=OFF_FLOOR_MM):
            part = "wholly " if polygons_overlap(sa.outline, fl.outline) else ""
            out.append(Problem("floor", f"{sa.name} is not {part}on the floor.",
                               keys=(space_key(sa),)))  # fmt: skip
        for sb in layout.spaces[n + 1 :]:
            if sa.within(sb) or sb.within(sa):
                continue
            if polygons_overlap(sa.outline, sb.outline):
                out.append(Problem("space", f"{sa.name} and {sb.name} overlap.",
                                   keys=(space_key(sa), space_key(sb))))  # fmt: skip
        if sa.min_area_m2 and sa.area_m2 < sa.min_area_m2:
            out.append(Problem("space", f"{sa.name} is {sa.area_m2:g} m², less than the "
                               f"{sa.min_area_m2:g} m² it needs.",
                               keys=(space_key(sa),)))  # fmt: skip
        allowed = SERVED_BY[sa.kind]
        sources = " or ".join(SPACE_KINDS[k][0] for k in allowed) or "no other space"
        if sa.served_by is not None and sa.served_by.kind not in allowed:
            by = sa.served_by
            out.append(Problem("hierarchy", f"{sa.name} ({sa.abbreviation}) is cabled from "
                               f"{by.name} ({by.abbreviation}), but {sa.abbreviation}s are "
                               f"cabled from {sources}.",
                               keys=(space_key(sa), space_key(by))))  # fmt: skip
        elif sa.served_by is None and allowed and any(s.kind in allowed for s in layout.spaces):
            out.append(Problem("hierarchy", f"{sa.name} ({sa.abbreviation}) has no space "
                               "it is cabled from.", keys=(space_key(sa),)))  # fmt: skip
    # perforated tiles belong in cold aisles
    cold = [box for *_, kind, _, box in layout.aisles() if kind == "cold"]
    for x, y in layout.perforated:
        if not any(b[0] <= x <= b[2] and b[1] <= y <= b[3] for b in cold):
            where = g.location(x, y) if g else f"({x:g}, {y:g})"
            out.append(Problem("airflow", f"Perforated tile {where} is not in a cold aisle."))
    # telecom kept apart from power
    if layout.power_separation_mm:
        power = [w for w in layout.pathways if w.service == "power"]
        telecom = [w for w in layout.pathways if w.service != "power"]
        for tw in telecom:
            for pw in power:
                gap = _pathway_gap(tw, pw)
                if gap < layout.power_separation_mm:
                    out.append(Problem("separation", f"{tw.name} is {gap:g} mm from "
                                       f"{pw.name}; keep {layout.power_separation_mm:g} mm "
                                       "between telecom and power.",
                                       keys=(pathway_key(tw), pathway_key(pw))))  # fmt: skip
    # rows facing each other should start and end together
    for a, b, kind, _, _ in layout.aisles():
        ra = [p for p in layout.racks if p.group and p.group.slug == a]
        rb = [p for p in layout.racks if p.group and p.group.slug == b]
        axis = 0 if ra[0].facing in ("north", "south") else 1  # the axis the rows run along
        ends_a = (min(p.box_mm[axis] for p in ra), max(p.box_mm[axis + 2] for p in ra))
        ends_b = (min(p.box_mm[axis] for p in rb), max(p.box_mm[axis + 2] for p in rb))
        if any(abs(u - v) > 1 for u, v in zip(ends_a, ends_b, strict=True)):
            out.append(Problem("alignment", f"Rows {a} and {b} across the {kind} aisle do "
                               "not start and end together.",
                               tuple(layout.racks.index(p) for p in ra + rb)))  # fmt: skip
    return out


def _by_type(racks: list[PlacedRack]) -> dict[str, list[int]]:
    """Rack indexes by rack type (its slug, else its model), in order."""
    out: dict[str, list[int]] = {}
    for i, p in enumerate(racks):
        out.setdefault(p.rack.rack_type.slug or p.rack.rack_type.model, []).append(i)
    return out


def _box_gap(a: Box, b: Box) -> float:
    """The clear distance between two boxes in plan (0 where they touch or overlap)."""
    dx = max(b[0] - a[2], a[0] - b[2], 0.0)
    dy = max(b[1] - a[3], a[1] - b[3], 0.0)
    return (dx * dx + dy * dy) ** 0.5


def _pathway_gap(a: Pathway, b: Pathway) -> float:
    """The clear distance between two pathways: in plan, or between their heights where one
    runs over the other."""
    plan = min(_box_gap(x, y) for x in a.boxes() for y in b.boxes())
    lo, hi = sorted((a, b), key=lambda w: w.elevation_mm)
    vertical = max(hi.elevation_mm - (lo.elevation_mm + lo.depth_mm), 0.0)
    return round(max(plan, vertical), 1)
