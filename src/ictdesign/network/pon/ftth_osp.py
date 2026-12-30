"""A generated FTTH design (``network.pon.ftth``) carried over to the outside plant site model
(``spaces.site``) as a ``network.pon.osp.SitePon``, so the designs of #758 reach every
diagram of #768: the pathway schematic with its PON layer, the PON tree, loss ladders, fiber
assignments, cable schematic, splice diagrams and sheet set.

``to_site_pon(d)`` gives a copy of the design's site with its plant, and the PON on it:

* **Places.** The central office is the site's building ``CO`` (one over its street node
  when the site has none); each hub
  (FDH) an outdoor cabinet over its node; each FAT a pedestal; every other street node where
  the design's cables meet, part or end a hand hole (``HH-1`` …).
* **Pathways.** A duct route for each run of street between two places that any F1, F2 or
  distribution cable takes, along the centerline, 610 mm deep with 48 in sweeps.
* **Cables.** Each F1, F2 and distribution cable is placed through those pathways, as the
  smallest cable type of ``data/osp_cables.toml`` that holds its fibers and goes where it
  runs (no fewer than 72 fibers in duct). The design's slack (``slack_pct``) is coiled at the
  middle place on the cable's way, so each cable is as long as the design has it and the runs
  through it count it (a cable with no place between its ends keeps it at its far end, where
  no run counts it).
* **Closures.** A splice closure in each splice case's hand hole, and one where each
  distribution cable is spliced onto the cable it branches from.
* **PON.** One ``Olt`` per OLT of the design at the central office; each splitter in its hub,
  fed from its OLT port over its F1 and F2, with its attenuator; each ONT at its FAT, fed from
  its splitter output over the distribution cables from the hub, with its drop.

**On pole lines.** A design routed with ``guide="aerial"`` keeps the site's poles and spans
(``pathways.pole_lines``) and lashes each F1, F2 and distribution cable to the spans it runs on
(``network.pon.ftth.lashed``, so ``pathways.aerial`` and ``pathways.pole_loading`` check the
strand and the poles with them). The central office reaches the pole line by a duct route to
the first pole its cables climb. Each hub, splice case and FAT stands on a pole: a FAT the
design hangs mid-span goes to the nearer pole of its span, and the cable that ends there with
it, so the fiber it no longer runs is coiled as slack. A cable's slack hangs in a snowshoe at
the middle pole on its way.

The losses are then the site model's own (``network.pon.osp.budgets``): its splices are the
run's two ends, its cable changes and reel breaks, not the design's count, so a budget can
differ from ``FtthDesign.budgets`` by a few tenths of a decibel.

>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.network.pon.osp import check
>>> from ictdesign.spaces.streets import neighborhood
>>> d = design(neighborhood(parcels=40, seed=3))
>>> site, pon = to_site_pon(d)
>>> check(site, pon)
[]
>>> len(pon.olts), len(pon.splitters), len(pon.onts)
(1, 2, 40)
"""

from __future__ import annotations

import copy
import dataclasses
import itertools
from typing import TYPE_CHECKING

from .classes import PonError

if TYPE_CHECKING:
    from ...spaces.site import Site
    from .ftth import FtthDesign
    from .osp import SitePon

__all__ = ["to_site_pon", "HAND_HOLE", "PEDESTAL"]

HAND_HOLE = "handhole-30x48x36-t22"  # a street node where the design's cables meet or part
PEDESTAL = "pedestal-10x10x36"  # a FAT
_CO_SIZE_MM = (20000.0, 14000.0)  # the central office's footprint over its node
_CABINET_SIZE_MM = (1200.0, 600.0)  # a hub's cabinet over its node
_DUCT_ELEVATION_MM = -610.0  # 24 in of cover, inside a hand hole's walls
_SWEEP_MM = 1219.2  # 48 in sweeps: ten times a 4 in duct's inside diameter
_MIN_DUCT_FIBERS = 72  # feeders and distribution cables in duct are no smaller


def _point(graph, node: str) -> tuple[float, float]:
    at = graph.graph.nodes[node].at
    return float(at[0]), float(at[1])


def _box(x: float, y: float, w: float, h: float):
    from ...spaces.floor import rect

    return rect(x - w / 2, y - h / 2, w, h)


def _cable_type(fibers: int, *placements: str) -> str:
    from ...cabling.osp import osp_cables

    least = _MIN_DUCT_FIBERS if placements == ("duct",) else 1
    fit = [c for c in osp_cables(placement=placements[0])
           if c.fibers >= max(fibers, least) and set(placements) <= set(c.placements)
           and not c.slug.startswith("drop")]  # fmt: skip
    if not fit:
        raise PonError(f"No outside plant cable type of {fibers} fibers goes "
                       f"{' and '.join(placements)}.")  # fmt: skip
    return min(fit, key=lambda c: (c.fibers, c.slug)).slug


def to_site_pon(d: FtthDesign) -> tuple[Site, SitePon]:
    """The design's plant on a copy of its site, and its PON defined on that plant.

    Parameters
    ----------
    d
        A design from ``network.pon.ftth.design``.

    Returns
    -------
    tuple[Site, SitePon]
        The site, with its new places, pathways, placed cables and closures, and the PON.

    Raises
    ------
    PonError
        A cable whose fibers no cable type holds, or, on pole lines, a part off the line or a
        cable between two poles no span joins.
    """
    from ...cabling.osp import Closure, Placement, Slack, length_m, marks
    from ...pathways.structures import Structure
    from ...pathways.underground import DuctRoute
    from ...spaces.site import SiteBuilding, SiteSpace
    from .osp import Olt, Ont, SitePon, Splitter

    if d.guide == "aerial":
        return _aerial(d)
    site = copy.deepcopy(d.site)
    g = d.graph
    cables = [c for c in d.cables if c.level != "drop"]
    # every node where cables meet, part or end, and every part's node, is a place
    degree: dict[str, set[str]] = {}
    for c in cables:
        for a, b in zip(c.nodes, c.nodes[1:], strict=False):
            degree.setdefault(a, set()).add(b)
            degree.setdefault(b, set()).add(a)
    named: dict[str, str] = {g.nodes[d_co]: d_co for d_co in ("CO",) if d_co in g.nodes}
    named |= {h.node: h.name for h in d.fdhs}
    named |= {f.node: f.name for f in d.fats}
    keep = set(named) | {c.nodes[0] for c in cables} | {c.nodes[-1] for c in cables}
    keep |= {n for n, nb in degree.items() if len(nb) != 2}
    place: dict[str, str] = {}
    k = 0
    for n in sorted(keep, key=lambda n: _point(g, n)):
        if n in named:
            place[n] = named[n]
        else:
            k += 1
            place[n] = f"HH-{k}"
    for n, name in place.items():
        x, y = _point(g, n)
        if name == "CO":
            if not any(b.name == "CO" for b in site.buildings):
                site.buildings.append(SiteBuilding("CO", _box(x, y, *_CO_SIZE_MM)))
        elif name in {h.name for h in d.fdhs}:
            site.spaces.append(SiteSpace("outdoor-cabinet", name, _box(x, y, *_CABINET_SIZE_MM)))
        else:
            kind = PEDESTAL if name in {f.name for f in d.fats} else HAND_HOLE
            site.structures.append(Structure(name, x, y, kind))
    # one pathway for each run of street between two places
    ways: dict[tuple[str, ...], str] = {}

    def pathways(c) -> tuple[str, ...]:
        out: list[str] = []
        run = [c.nodes[0]]
        pts: list[tuple[float, float]] = [_point(g, c.nodes[0])]
        for here, e in zip(c.nodes, c.edges, strict=False):
            nxt = e.b if e.a == here else e.a
            trace = e.points if e.a == here else e.points[::-1]
            pts += [(float(q[0]), float(q[1])) for q in trace[1:]]
            run.append(nxt)
            if nxt not in place:
                continue
            key = tuple(run) if run[0] <= run[-1] else tuple(run[::-1])
            if key not in ways:
                name = f"D-{len(ways) + 1}"
                ways[key] = name
                a, b = place[run[0]], place[run[-1]]
                line = pts if key == tuple(run) else pts[::-1]
                ends = (a, b) if key == tuple(run) else (b, a)
                site.pathways.append(DuctRoute(name, tuple(line), a=ends[0], b=ends[1],
                                               elevation_mm=_DUCT_ELEVATION_MM,
                                               sweep_radius_mm=_SWEEP_MM))  # fmt: skip
            out.append(ways[key])
            run, pts = [nxt], [pts[-1]]
        return tuple(out)

    for c in cables:
        path = pathways(c)
        p = Placement(c.name, _cable_type(c.fibers, "duct"), path, a=place[c.nodes[0]])
        site.cables.append(p)
        extra = c.length_m - length_m(site, p)
        if extra > 0.05:
            stops = [m.at for m in marks(site, p)]
            at = stops[len(stops) // 2] if len(stops) > 2 else stops[-1]
            site.cables[-1] = Placement(p.name, p.cable, p.path, a=p.a,
                                        slack=(Slack(at, round(extra, 1)),))  # fmt: skip
    for sc in d.splice_cases:
        site.closures.append(Closure(sc.name, place[sc.node]))
    by_name = {c.name: c for c in cables}
    for c in cables:
        if c.level == "distribution" and c.parent:
            at = place[c.nodes[0]]
            if not any(x.at == at for x in site.closures):
                site.closures.append(Closure(f"BC-{c.name}", at))
    # the PON
    olts = [Olt(f"OLT-{i}", "CO", ports=d.olt_ports, pon_class=d.pon_class)
            for i in range(1, d.olts + 1)]  # fmt: skip
    hubs = {h.name: h for h in d.fdhs}
    f1 = {c.b: c.name for c in cables if c.level == "F1"}
    f2 = {c.b: c.name for c in cables if c.level == "F2"}
    splitters = []
    for s in d.splitters:
        h = hubs[s.fdh]
        splitters.append(Splitter(s.name.replace("/", "-"), h.name, s.olt_port,
                                  (f1[h.splice_case], f2[h.name]), split=f"1:{d.split}",
                                  attenuator_db=s.attenuator_db))  # fmt: skip
    serving = {f: c.name for c in cables if c.level == "distribution" for f in c.fats}
    fats = {f.name: f for f in d.fats}
    onts = []
    for o in d.onts:
        chain = [serving[o.fat]]
        while by_name[chain[-1]].parent:
            chain.append(by_name[chain[-1]].parent)
        onts.append(Ont(o.name, place[fats[o.fat].node], f"{o.splitter.replace('/', '-')}/"
                        f"{o.output}", tuple(chain[::-1]), drop_m=o.drop_m))  # fmt: skip
    return site, SitePon(olts, splitters, onts)


def _aerial(d: FtthDesign) -> tuple[Site, SitePon]:
    """``to_site_pon`` for a design routed on pole lines: the cables lashed to the spans."""
    import math

    from ...cabling.osp import Closure, Placement, Slack, length_m, marks
    from ...pathways.underground import DuctRoute
    from ...spaces.site import SiteBuilding
    from .ftth import _seg_gap, lashed
    from .osp import Olt, Ont, SitePon, Splitter

    site = copy.deepcopy(lashed(d))
    g = d.graph
    at_xy = {(round(p.x_mm), round(p.y_mm)): p.tag for p in site.poles}
    spans = [w for w in site.pathways if getattr(w, "kind", "") == "aerial"]
    between = {frozenset((w.a, w.b)): w.name for w in spans}
    co = g.nodes.get("CO")

    def pole(node: str) -> str | None:
        x, y = _point(g, node)
        return at_xy.get((round(x), round(y)))

    def nearest(node: str) -> str:
        """The pole at ``node``, or the nearer end of the span it lies on."""
        tag = pole(node)
        if tag is not None:
            return tag
        xy = _point(g, node)
        w = min(spans, key=lambda w: (_seg_gap(xy, *w.points), w.name))
        if _seg_gap(xy, *w.points) > 1:
            raise PonError(f"{node} is not on a pole line.")
        ends = {w.a: w.points[0], w.b: w.points[-1]}
        return min(ends, key=lambda t: (math.dist(xy, ends[t]), t))

    if co is not None and not any(b.name == "CO" for b in site.buildings):
        x, y = _point(g, co)
        site.buildings.append(SiteBuilding("CO", _box(x, y, *_CO_SIZE_MM)))
    risers: dict[str, str] = {}  # pole -> the duct route from the CO to it
    cables = [c for c in d.cables if c.level != "drop"]
    where: dict[str, str] = {}  # cable -> the place it starts
    for c in cables:
        stops: list[str] = []
        for i, n in enumerate(c.nodes):
            tag = pole(n) if 0 < i < len(c.nodes) - 1 else (
                None if n == co else nearest(n))  # fmt: skip
            if tag is not None and (not stops or stops[-1] != tag):
                stops.append(tag)
        path: list[str] = []
        if c.nodes[0] == co:
            first = stops[0]
            if first not in risers:
                risers[first] = f"D-{len(risers) + 1}"
                x, y = _point(g, co)
                p = next(q for q in site.poles if q.tag == first)
                site.pathways.append(DuctRoute(risers[first], ((x, y), (p.x_mm, p.y_mm)),
                                               a="CO", b=first,
                                               elevation_mm=_DUCT_ELEVATION_MM,
                                               sweep_radius_mm=_SWEEP_MM))  # fmt: skip
            path.append(risers[first])
            where[c.name] = "CO"
        else:
            where[c.name] = stops[0]
        for a, b in itertools.pairwise(stops):
            if frozenset((a, b)) not in between:
                raise PonError(f"{c.name} runs from pole {a} to {b}, which no span joins.")
            path.append(between[frozenset((a, b))])
        kinds = ("lashed", "duct") if c.nodes[0] == co else ("lashed",)
        placed = Placement(c.name, _cable_type(c.fibers, *kinds), tuple(path), a=where[c.name])
        site.cables.append(placed)
        extra = c.length_m - length_m(site, placed)
        tags = [m.at for m in marks(site, placed)]
        poles_on = [t for t in tags if t != "CO"]
        if extra > 0.05 and poles_on:
            here = poles_on[len(poles_on) // 2]
            site.cables[-1] = dataclasses.replace(
                placed, slack=(Slack(here, round(extra, 1), kind="snowshoe"),)
            )
    for sc in d.splice_cases:
        site.closures.append(Closure(sc.name, nearest(sc.node)))
    by_name = {c.name: c for c in cables}
    for c in cables:
        if c.level == "distribution" and c.parent:
            at = where[c.name]
            if not any(x.at == at for x in site.closures):
                site.closures.append(Closure(f"BC-{c.name}", at))
    olts = [Olt(f"OLT-{i}", "CO", ports=d.olt_ports, pon_class=d.pon_class)
            for i in range(1, d.olts + 1)]  # fmt: skip
    hubs = {h.name: h for h in d.fdhs}
    f1 = {c.b: c.name for c in cables if c.level == "F1"}
    f2 = {c.b: c.name for c in cables if c.level == "F2"}
    splitters = [Splitter(s.name.replace("/", "-"), nearest(hubs[s.fdh].node), s.olt_port,
                          (f1[hubs[s.fdh].splice_case], f2[s.fdh]), split=f"1:{d.split}",
                          attenuator_db=s.attenuator_db)
                 for s in d.splitters]  # fmt: skip
    serving = {f: c.name for c in cables if c.level == "distribution" for f in c.fats}
    fats = {f.name: f for f in d.fats}
    onts = []
    for o in d.onts:
        chain = [serving[o.fat]]
        while by_name[chain[-1]].parent:
            chain.append(by_name[chain[-1]].parent)
        onts.append(Ont(o.name, nearest(fats[o.fat].node),
                        f"{o.splitter.replace('/', '-')}/{o.output}", tuple(chain[::-1]),
                        drop_m=o.drop_m))  # fmt: skip
    return site, SitePon(olts, splitters, onts)
