"""A fiber-to-the-home design for a neighborhood: from a central office to every parcel,
routed along its streets, with the PON tree, the loss to every ONT and an IP plan.

``design(site)`` lays out a centralized-split XGS-PON (or GPON) network on a site with
streets and parcels (``spaces.streets``), and routes every cable with the routing engine along
the street centerlines (``routing.streets``), before any duct route or pole line is drawn:

1. **Terminals.** Each block face's parcels, in order along the street, are shared out among
   fiber access terminals (FATs) of ``fat_ports`` ports, as evenly as the face allows, each
   FAT on the street centerline midway along its parcels. A drop runs from the FAT along the
   street to the parcel's frontage and in to its centroid.
2. **Hubs.** The FATs are split into fiber distribution hub (FDH) areas by halving the set
   across its longer side, as evenly as the count allows, until each area fits a hub: its
   FATs' ports within the hub's distribution ports and its splitters within its slots. The hub
   stands at the street node with the least total street distance to its area's FATs.
3. **Splice cases.** The hubs are grouped in the same way, ``fdhs_per_splice_case`` at most
   to a group; each group's splice case stands at the street node that keeps the F1 cable from
   the central office and the F2 cables on to its hubs shortest together (the farthest from
   the central office, of nodes as short).
4. **Cables.** One F1 feeder runs from the central office to each splice case, one F2 feeder
   from the splice case to each hub, and distribution cables from each hub along the tree of
   shortest street routes to its FATs: one cable for each branch leaving the hub, on along the
   branch with the most FATs at each fork, and a new cable, spliced on in a branch closure,
   for each lighter branch.
5. **Splitters and ports.** Each hub's ONTs, in FAT order, share out among 1:``split``
   splitters, and the splitters, hub by hub, among OLT ports, ``olt_ports`` to an OLT.

**On pole lines.** With ``guide="aerial"`` the same steps run on the site's pole lines
(``pathways.pole_lines``) in place of the centerlines: each line, pole to pole, is a street of
its own, each lot is served from the line nearest it (the alley behind a row of rowhouses), two
lines meet only at the poles they share (a span crossing another passes over it), and every
cable runs on the spans. ``lashed`` lashes each feeder and distribution cable to its spans, so
``pathways.aerial`` checks the strand's tension and clearances and ``pathways.pole_loading``
the poles and guys.

**Spares.** Every stage keeps ``spare_pct`` of its capacity spare: a FAT serves at most
``fat_ports`` less that share (6 of 8 ports at 15 %), a splitter feeds at most that share of
its outputs (27 of 32), an OLT lights that share of its ports (13 of 16), a hub fills that
share of its distribution ports and splitter slots, and a cable's working fibers fill at most
that share of its count, rounded up to a standard count (``FIBER_COUNTS``). A distribution
cable's working fibers are all its FATs' ports; an F2's are its hub's splitters; an F1's are
its F2s' working fibers.

**Loss.** Each splitter's tree is an ``Odn`` from its OLT port: the feeder leg is the F1 and
F2 route, with a splice at the central office, at the splice case and at the hub, and an ODF
connector; each ONT's leg is its distribution route and drop, with a splice at the hub's
output, at each branch closure and at the FAT, and the FAT port's connector. Lengths are the
route lengths with ``slack_pct`` more for slack and sag. ``FtthDesign.budgets`` gives every
ONT's budget in both directions (``ont_budgets``).

**Attenuators.** The least a path can lose counts its splitters' G.671 minimum and no fiber,
splice or connector, so a short ODN can fall under its class's floor. Each OLT port whose
least-loss path does gets the smallest fixed attenuator on hand (``attenuators``) that lifts
it over, so long as its farthest ONT still closes with it.

**Addresses.** The address plan (``network.ipam.allocate``) counts every host, in IPv4
(``ip``, from ``block``) and IPv6 (``ip6``, from ``block6``): a central office management
subnet for the OLTs and the aggregation switch; for each OLT an ONT management subnet and a
subscriber subnet (the WAN side of each gateway), each with an address for every splitter
output it feeds, spares included; a routed uplink (/31, /127); and in IPv6 a pool of
delegated prefixes (/56 by default), one for every output. An ONT's addresses follow from its
OLT port and splitter output, so lighting a spare output never moves one
(``address_schedule``).

>>> from ictdesign.spaces.streets import neighborhood
>>> d = design(neighborhood(parcels=120, seed=7))
>>> len(d.fats), len(d.fdhs), len(d.splice_cases), len(d.splitters), d.olts
(24, 1, 1, 5, 1)
>>> [(c.name, c.fibers, c.working) for c in d.cables if c.level != "drop"][:3]
[('F1-1', 12, 5), ('F2-1', 12, 5), ('D-1.1', 96, 80)]
>>> o = d.onts[0]
>>> o.parcel, o.fat, o.splitter, o.olt_port, o.ip
('P-0001', 'FAT-1.24', 'FDH-1/S5', 'OLT-1/5', '10.64.0.141')
>>> o.ip6, o.wan, o.prefix
('2001:db8:6401:1::8d', '10.64.1.141', '2001:db8:6400:8b00::/56')
>>> b = d.budgets()[o.name]
>>> round(b.downstream.max_loss_db, 2), round(b.downstream.sensitivity_margin_db, 2)
(25.17, 3.83)

The least a path can lose counts the 1:32 splitter's G.671 minimum and no fiber, splice or
connector: 13.3 dB, under the XGS-PON N1 floor of 14 dB. So each OLT port gets the smallest
fixed attenuator (``ATTENUATOR_DB``) that lifts it over, and its losses count it:

>>> d.splitters[0].attenuator_db, round(b.min_loss_db, 1), d.check()
(1.0, 14.3, [])
>>> len(design(neighborhood(parcels=120, seed=7), attenuators=()).check())
120
"""

from __future__ import annotations

import ipaddress
import itertools
import math
from collections import defaultdict
from dataclasses import dataclass, field, replace
from functools import cached_property
from typing import TYPE_CHECKING, Any

from ...precision import EPS
from ...problems import Problem as BaseProblem
from .classes import PonError, path_class

if TYPE_CHECKING:
    from ...draw.sheets import Table
    from ...routing.graph import Edge
    from ...routing.streets import StreetGraph
    from ...spaces.site import Site
    from ..ipam.plan import Plan
    from .budget import OntBudget
    from .odn import Odn

__all__ = ["FIBER_COUNTS", "Fat", "Fdh", "SpliceCase", "Splitter", "Cable", "Ont", "Problem",
           "FtthDesign", "design", "usable", "ATTENUATOR_DB", "BOM_HEADER", "bom", "bom_table",
           "CABLE_HEADER", "cable_schedule", "ONT_HEADER", "ont_schedule", "SPLITTER_HEADER",
           "ADDRESS_HEADER", "address_schedule", "address_table",
           "splitter_schedule", "lashed"]  # fmt: skip

Point = tuple[float, float]

# Fiber counts cables are commonly made in; a cable takes the smallest that holds its working
# fibers with the spare share left over.
FIBER_COUNTS = (12, 24, 48, 72, 96, 144, 216, 288, 432, 576, 864)
# Fixed in-line attenuators are commonly made in these values, dB; an OLT port whose nearest
# ONT could lose less than its class's floor gets the smallest that lifts it over.
ATTENUATOR_DB = (1.0, 2.0, 3.0, 5.0, 7.0, 10.0, 15.0)


@dataclass(frozen=True)
class Fat:
    """A fiber access terminal: its ``name``, its ``node`` and ``point`` on the street
    centerline, the ``street`` it stands on, the ``parcels`` it serves (by id, port 1 on), and
    its ``fdh``."""

    name: str
    node: str
    point: Point
    street: str
    parcels: tuple[str, ...]
    fdh: str


@dataclass(frozen=True)
class Fdh:
    """A fiber distribution hub: its ``name``, ``node`` and ``point``, its ``fats`` in order,
    its ``splitters`` (by name) and the ``splice_case`` its F2 feeder comes from."""

    name: str
    node: str
    point: Point
    fats: tuple[str, ...]
    splitters: tuple[str, ...]
    splice_case: str


@dataclass(frozen=True)
class SpliceCase:
    """A splice case where F2 feeders break out of an F1: its ``name``, ``node``, ``point``
    and the ``fdhs`` it feeds."""

    name: str
    node: str
    point: Point
    fdhs: tuple[str, ...]


@dataclass(frozen=True)
class Splitter:
    """A 1:n splitter in a hub: its ``name``, ``fdh``, the OLT port it hangs on
    (``olt_port``, such as ``OLT-1/3``), the ONTs on its outputs (``onts``, output 1 on) and the
    fixed attenuator at its OLT port (``attenuator_db``, 0 for none)."""

    name: str
    fdh: str
    olt_port: str
    onts: tuple[str, ...]
    attenuator_db: float = 0.0


@dataclass(frozen=True)
class Cable:
    """A cable of the design: its ``name``; its ``level`` (``F1``, ``F2``, ``distribution`` or
    ``drop``); where it starts (``a``) and ends (``b``); the street-graph ``edges`` it runs
    along, in order from ``a``; its fiber count (``fibers``) and ``working`` fibers; its
    ``length_m`` with slack; for a distribution cable, the cable it is spliced onto
    (``parent``, "" for one leaving the hub) and the FATs it serves on its way (``fats``); and
    the street-graph ``nodes`` it passes, from ``a``."""

    name: str
    level: str
    a: str
    b: str
    edges: tuple[Edge, ...]
    fibers: int
    working: int
    length_m: float
    parent: str = ""
    fats: tuple[str, ...] = ()
    nodes: tuple[str, ...] = ()  # the street-graph nodes it passes, from a

    @property
    def points(self) -> tuple[tuple[int, int], ...]:
        """Its route traced from ``a`` as (x, y) points, mm, for drawing."""
        out: list[tuple[int, int]] = []
        for here, e in zip(self.nodes, self.edges, strict=False):
            pts = e.points if e.a == here else e.points[::-1]
            for q in pts:
                if not out or out[-1] != q[:2]:
                    out.append(q[:2])
        return tuple(out)


@dataclass(frozen=True)
class Ont:
    """An ONT at a parcel: its ``name``; the ``parcel`` (by id) and its ``address``; the
    ``fat`` and its ``fat_port``; the ``fdh``, ``splitter`` and ``output``; the ``olt_port``;
    the lengths of its feeder (F1 and F2), distribution and drop legs, with slack, in m; the
    splices on its distribution leg; its management addresses (``ip``, ``ip6``); the WAN
    addresses of the subscriber's gateway behind it (``wan``, ``wan6``); and the IPv6 prefix
    delegated to that gateway (``prefix``)."""

    name: str
    parcel: str
    address: str
    fat: str
    fat_port: int
    fdh: str
    splitter: str
    output: int
    olt_port: str
    feeder_m: float
    distribution_m: float
    drop_m: float
    distribution_splices: int
    ip: str
    ip6: str = ""
    wan: str = ""
    wan6: str = ""
    prefix: str = ""

    @property
    def length_m(self) -> float:
        """Its fiber length from the OLT, m."""
        return self.feeder_m + self.distribution_m + self.drop_m


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something the design found: ``capacity`` (a stage over its usable share), ``route``
    (a distribution route longer than the engine's shortest route), ``budget`` (an ONT that
    fails its budget) or ``attenuator`` (a warning: one that loses less than its class's
    minimum), a ``message`` and the names it concerns."""


def usable(capacity: int, spare_pct: float) -> int:
    """How much of a stage's ``capacity`` may be used when ``spare_pct`` of it is kept spare.

    Parameters
    ----------
    capacity
        Ports, outputs, slots or fibers.
    spare_pct
        The share kept spare, in percent.

    Returns
    -------
    int
        The most that may be used.

    >>> usable(8, 15), usable(32, 15), usable(16, 15)
    (6, 27, 13)
    """
    return math.floor(capacity * (1 - spare_pct / 100) + EPS)


def _count(working: int, spare_pct: float, counts=FIBER_COUNTS) -> int:
    for n in counts:
        if working <= usable(n, spare_pct):
            return n
    raise PonError(f"{working} working fibers need more than {counts[-1]} fibers with "
                   f"{spare_pct:g} % spare; split the cable.")  # fmt: skip


@dataclass
class FtthDesign:
    """A neighborhood's FTTH design (see ``design``): the ``site``; the street ``graph`` it was
    routed on; the ``fats``, ``fdhs``, ``splice_cases``, ``splitters``, ``cables`` and
    ``onts``; how many ``olts``; the PON class; the IPv4 address plan (``ip``); the
    ``problems`` found; the sizes of the parts it was designed with; and the IPv6 address plan
    (``ip6``)."""

    site: Site
    graph: StreetGraph
    fats: list[Fat]
    fdhs: list[Fdh]
    splice_cases: list[SpliceCase]
    splitters: list[Splitter]
    cables: list[Cable]
    onts: list[Ont]
    olts: int
    pon_class: str
    split: int
    ip: Plan
    problems: list[Problem] = field(default_factory=list)
    fat_ports: int = 8
    olt_ports: int = 16
    fdh_ports: int = 288
    fdh_splitter_slots: int = 9
    ip6: Plan | None = None
    guide: str = "streets"

    @cached_property
    def odns(self) -> dict[str, Odn]:
        """Each splitter's tree from its OLT port, by splitter name."""
        from .odn import Odn

        fdh = {h.name: h for h in self.fdhs}
        onts = {o.name: o for o in self.onts}
        out: dict[str, Odn] = {}
        for s in self.splitters:
            odn = Odn(s.olt_port, site="CO", name=s.name)
            first = onts[s.onts[0]]
            odn.splitter(s.name, s.olt_port, split=f"1:{self.split}", length_m=first.feeder_m,
                         kind="fdh", site=fdh[s.fdh].name, splices=3, connectors=1,
                         attenuation_db=s.attenuator_db)  # fmt: skip
            for k, name in enumerate(s.onts):
                o = onts[name]
                odn.ont(name, s.name, length_m=round(o.distribution_m + o.drop_m, 1), port=k,
                        site=o.address, splices=o.distribution_splices, connectors=1)  # fmt: skip
            out[s.name] = odn
        return out

    def budgets(self, **kw: Any) -> dict[str, OntBudget]:
        """Every ONT's power budget in both directions (``ont_budgets`` on each splitter's
        tree), by ONT name.

        Parameters
        ----------
        **kw
            Passed to ``ont_budgets`` (``margin_db``, ``min_fiber_db_per_km`` …).

        Returns
        -------
        dict[str, OntBudget]
            The budgets.
        """
        from .budget import ont_budgets

        out: dict[str, OntBudget] = {}
        for s in self.splitters:
            got = ont_budgets(self.odns[s.name].graph, s.olt_port, pon_class=self.pon_class,
                              write=False, **kw)  # fmt: skip
            out |= {str(k): v for k, v in got.items()}
        return out

    def check(self, **kw: Any) -> list[Problem]:
        """The design's problems and every ONT's budget problems.

        Parameters
        ----------
        **kw
            Passed to ``budgets``.

        Returns
        -------
        list[Problem]
            What was found.
        """
        out = list(self.problems)
        for name, b in self.budgets(**kw).items():
            if not b.passes:
                # too little loss shows as the floor and as overload: an attenuator fixes both
                low = [p for p in b.problems if "attenuator" in p or "overload" in p]
                kind = "attenuator" if len(low) == len(b.problems) else "budget"
                out.append(Problem(kind, f"{name}: {' '.join(b.problems)}", (name,),
                                   "warning" if kind == "attenuator" else "error"))  # fmt: skip
        return out


def _halves(items: list, k: int, point) -> list[list]:
    """``items`` split into ``k`` groups by halving across the longer side, as evenly as the
    count allows."""
    if k <= 1 or len(items) <= 1:
        return [items]
    xs = [point(i)[0] for i in items]
    ys = [point(i)[1] for i in items]
    axis = 0 if max(xs) - min(xs) >= max(ys) - min(ys) else 1
    ordered = sorted(items, key=lambda i: (point(i)[axis], point(i)[1 - axis]))
    k1 = k // 2
    cut = round(len(ordered) * k1 / k)
    return _halves(ordered[:cut], k1, point) + _halves(ordered[cut:], k - k1, point)


def _shares(n: int, most: int) -> list[int]:
    """``n`` shared into as few groups of at most ``most`` as can hold it, as evenly as can be."""
    k = math.ceil(n / most)
    return [n // k + (1 if i < n % k else 0) for i in range(k)]


def _served(site: Site) -> list:
    """The parcels to serve: every one but the central office's own."""
    return [p for p in site.parcels if p.use != "central office"]


def _faces(site: Site, graph: StreetGraph) -> list[tuple[str, list]]:
    """Each block face's parcels, in order along its street: (street, parcels)."""
    from ...routing.streets import along
    from ...spaces.streets import frontage

    junctions: dict[str, list[float]] = defaultdict(list)
    streets = {s.name: s for s in site.streets}
    for e in graph.graph.edges:
        if e.key.startswith("street:"):
            for n in (e.a, e.b):
                if n.startswith("junction:"):
                    at = graph.graph.nodes[n].at[:2]
                    junctions[e.pathway].append(along(streets[e.pathway].points, at)[0])
    faces: dict[tuple[str, int], list] = defaultdict(list)
    for p in _served(site):
        s = streets[p.street]
        run = along(s.points, frontage(site, p))[0]
        face = sum(1 for j in sorted(set(junctions[p.street])) if j <= run)
        faces[p.street, face].append((run, p))
    order = {s.name: i for i, s in enumerate(site.streets)}
    return [(street, [p for _, p in sorted(faces[street, f], key=lambda t: (t[0], t[1].id))])
            for street, f in sorted(faces, key=lambda k: (order[k[0]], k[1]))]  # fmt: skip


def lashed(d: FtthDesign, *, cable_type: str = "fiber-osp") -> Site:
    """The design's site with every feeder and distribution cable lashed to the spans it runs
    on (``pathways.aerial.Span.cables``), for ``pathways.aerial`` and ``pathways.pole_loading``
    to check: each a ``cabling.cables.CableLine`` of ``cable_type`` labeled with the cable's
    name. Drops leave the strand at their FAT and are not lashed. Spans of a pole line that
    carry the same cables in a row are strung as one tension section, named for the line and
    numbered along it (``Main Alley pole line/2``), since a section's spans carry one bundle.

    Parameters
    ----------
    d
        A design routed on pole lines (``guide="aerial"``).
    cable_type
        The cable type of ``cabling.cables`` each cable is drawn and weighed as.

    Returns
    -------
    Site
        A copy of the site with its spans' cables and sections set.

    Raises
    ------
    PonError
        The design was not routed on pole lines.
    """
    import dataclasses

    from ...cabling.cables import CableLine

    if d.guide != "aerial":
        raise PonError("Only a design routed on pole lines (guide='aerial') runs on spans.")
    spans = [w for w in d.site.pathways if getattr(w, "kind", "") == "aerial"]
    line_of = {n: s.name for s in d.site.systems for n in s.pathways}
    by_line: dict[str, list] = defaultdict(list)
    for w in spans:
        by_line[line_of.get(w.name, "")].append(w)
    on: dict[str, list[str]] = defaultdict(list)
    for c in d.cables:
        if c.level == "drop":
            continue
        for e in c.edges:
            pts = [q[:2] for q in e.points]
            for p, q in itertools.pairwise(pts):
                mid = ((p[0] + q[0]) / 2, (p[1] + q[1]) / 2)
                w = min(by_line.get(e.pathway, spans), key=lambda x: _seg_gap(mid, *x.points))
                if _seg_gap(mid, *w.points) < 1 and c.name not in on[w.name]:
                    on[w.name].append(c.name)
    out = []
    for line, members in by_line.items():
        k, last = 0, None
        for w in members:
            names = tuple(on.get(w.name, ()))
            if names != last:
                k, last = k + 1, names
            cables = tuple(CableLine.of(cable_type, 1, label=n) for n in names)
            out.append(dataclasses.replace(w, cables=cables, section=f"{line}/{k}",
                                           width_mm=0.0, depth_mm=0.0))  # fmt: skip
    done = {w.name: w for w in out}
    pathways = [done.get(getattr(w, "name", ""), w) for w in d.site.pathways]
    return dataclasses.replace(d.site, pathways=pathways)


def _aerial_guide(site: Site) -> Site:
    """The site as the design routes it on its pole lines: each pole line a street, through
    its poles in order, of the kind of the street it runs along, and each lot fronting the
    pole line nearest it."""
    import dataclasses

    from ...spaces.streets import Street

    spans = {w.name: w for w in site.pathways if getattr(w, "kind", "") == "aerial"}
    kinds = {s.name: s.kind for s in site.streets}
    lines = []
    for sys_ in site.systems:
        members = [spans[n] for n in sys_.pathways if n in spans]
        if not sys_.name.endswith(" pole line") or not members:
            continue
        pts = [members[0].points[0]]
        for w in members:
            pts.append(w.points[1] if math.dist(w.points[0], pts[-1]) < 1 else w.points[0])
        street = sys_.name.removesuffix(" pole line")
        lines.append(Street(sys_.name, tuple(pts), kinds.get(street, "local")))
    if not lines:
        raise PonError(f"{site.name} has no pole lines; set them with pathways.pole_lines.")

    def gap(p, line) -> float:
        return min(_seg_gap(p.centroid, a, b) for a, b in itertools.pairwise(line.points))

    parcels = [dataclasses.replace(p, street=min(lines, key=lambda ln: (gap(p, ln), ln.name)).name)
               for p in site.parcels]  # fmt: skip
    return dataclasses.replace(site, streets=lines, parcels=parcels)


def _seg_gap(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if n == 0 else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.dist(p, (a[0] + t * dx, a[1] + t * dy))


def _median(graph: StreetGraph, sources: list[str], candidates: list[str]) -> str:
    """The candidate node with the least total distance to ``sources``, then the first."""
    fields = [graph.reach(s) for s in sources]
    return min(candidates, key=lambda n: (sum(f.get(n, math.inf) for f in fields), n))


def design(site: Site, *, co: str = "CO", pon_class: str = "xgs-pon-n1", split: int = 32,
           fat_ports: int = 8, olt_ports: int = 16, fdh_ports: int = 288,
           fdh_splitter_slots: int = 9, fdhs_per_splice_case: int = 3, spare_pct: float = 15.0,
           slack_pct: float = 5.0, block: str = "10.64.0.0/16",
           block6: str = "2001:db8:6400::/40", vlan: int = 100, subscriber_vlan: int = 200,
           management_vlan: int = 10, delegated_prefixlen: int = 56,
           counts: tuple[int, ...] = FIBER_COUNTS,
           attenuators: tuple[float, ...] = ATTENUATOR_DB, guide: str = "streets"
           ) -> FtthDesign:  # fmt: skip
    """A centralized-split FTTH design for every parcel of a site, routed along its streets
    (see the module).

    Parameters
    ----------
    site
        A ``spaces.site.Site`` with ``streets``, ``parcels`` and the central office building.
    co
        The central office: a building or site space of the site, by name.
    pon_class
        The optical path loss class (``data/pon.toml``).
    split
        The splitters' outputs (1:``split``).
    fat_ports
        The ports of a fiber access terminal.
    olt_ports
        The PON ports of an OLT.
    fdh_ports
        The distribution ports of a hub.
    fdh_splitter_slots
        The splitters a hub holds.
    fdhs_per_splice_case
        The most hubs one splice case feeds.
    spare_pct
        The share of every stage kept spare, in percent.
    slack_pct
        What every cable's length gets over its route, for slack and sag, in percent.
    block
        The IPv4 block every subnet is carved from.
    block6
        The IPv6 block every subnet and delegated prefix pool is carved from.
    vlan
        The first OLT's ONT management VLAN; each next OLT takes the next.
    subscriber_vlan
        The first OLT's subscriber VLAN; each next OLT takes the next.
    management_vlan
        The VLAN of the central office's management subnet (the OLTs and the aggregation
        switch).
    delegated_prefixlen
        The IPv6 prefix delegated to each subscriber's gateway (/56 by default).
    counts
        The fiber counts cables are made in.
    attenuators
        The fixed attenuators on hand, dB; empty to plan none.
    guide
        What the cables follow: ``streets``, the street centerlines, or ``aerial``, the site's
        pole lines (``pathways.pole_lines``): every cable runs pole to pole on the spans, and
        each lot is served from the pole line nearest it, the alley behind it where there is
        one.

    Returns
    -------
    FtthDesign
        The design.

    Raises
    ------
    PonError
        The site has no parcels, the central office is not on it, a number is out of range,
        or a stage can't hold what it must at the spare share asked for.
    """
    from ...routing.streets import Stop, along, build
    from ...spaces.streets import frontage

    path_class(pon_class)
    if guide not in ("streets", "aerial"):
        raise PonError(f"Route along streets or aerial pole lines, not {guide!r}.")
    given = site
    if guide == "aerial":
        site = _aerial_guide(site)
    meet = guide == "streets"  # pole lines meet only at the poles they share
    if not _served(site):
        raise PonError(f"{site.name} has no parcels to serve.")
    if not 0 <= spare_pct < 100:
        raise PonError("Keep 0 to 100 % spare.")
    per_fat, per_splitter = usable(fat_ports, spare_pct), usable(split, spare_pct)
    per_olt, fdh_slots = usable(olt_ports, spare_pct), usable(fdh_splitter_slots, spare_pct)
    fats_per_fdh = usable(fdh_ports, spare_pct) // fat_ports
    if min(per_fat, per_splitter, per_olt, fdh_slots, fats_per_fdh) < 1:
        raise PonError(f"With {spare_pct:g} % spare a FAT, splitter, OLT or hub can't serve "
                       "anything; keep less spare or use larger parts.")  # fmt: skip
    places = {b.name: b.footprint for b in site.buildings} | {s.name: s.outline
                                                             for s in site.spaces}  # fmt: skip
    if co not in places:
        raise PonError(f"{co} is not a building or site space of {site.name}.")
    xs, ys = zip(*places[co], strict=True)
    co_point = (sum(xs) / len(xs), sum(ys) / len(ys))
    parcels = {p.id: p for p in _served(site)}
    address = {p.id: p.address for p in given.parcels}
    own = [p.street for p in site.parcels if p.use == "central office"]  # the CO's own lot
    stops = [Stop(co, co_point, own[0] if len(own) == 1 else "")] + [
        Stop(p.id, p.centroid, p.street) for p in parcels.values()]  # fmt: skip
    g0 = build(site, stops, crossings=meet)

    # 1. FATs along each block face
    groups: list[tuple[str, Point, list]] = []
    line = {s.name: s.points for s in site.streets}
    for street, face in _faces(site, g0):
        k = 0
        for n in _shares(len(face), per_fat):
            these = face[k : k + n]
            a, b = frontage(site, these[0]), frontage(site, these[-1])
            # midway between its first and last lot, on the centerline (a curve's chord isn't)
            q = along(line[street], ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2))[1]
            groups.append((street, (round(q[0], 3), round(q[1], 3)), these))
            k += n

    # 2. FDH areas, halved until each fits a hub
    def fits(area) -> bool:
        drops = sum(len(g[2]) for g in area)
        return len(area) <= fats_per_fdh and math.ceil(drops / per_splitter) <= fdh_slots

    k = math.ceil(len(groups) / fats_per_fdh)
    areas = _halves(groups, k, lambda g: g[1])
    while not all(fits(a) for a in areas):
        k += 1
        areas = _halves(groups, k, lambda g: g[1])
    areas.sort(key=lambda a: (math.dist(co_point, _mean([g[1] for g in a])),
                              _mean([g[1] for g in a])))  # fmt: skip
    fat_stops = []
    names: dict[int, str] = {}
    for hub_no, area in enumerate(areas, start=1):
        area.sort(key=lambda grp: (math.dist(co_point, grp[1]), grp[1]))
        for fat_no, grp in enumerate(area, start=1):
            names[id(grp)] = f"FAT-{hub_no}.{fat_no:02d}"
            fat_stops.append(Stop(names[id(grp)], grp[1], grp[0]))
    g1 = build(site, stops + fat_stops, crossings=meet)
    alleys = {s.name for s in site.streets if s.kind == "alley"}  # hubs stand on streets
    # a hub stands at a junction or bend, never on a FAT's or a parcel's own node, so every FAT
    # hangs on a distribution cable of its own
    street_nodes = sorted({n for e in g1.graph.edges if e.key.startswith("street:")
                           and e.pathway not in alleys for n in (e.a, e.b)
                           if not n.startswith(("stop:", "tap:"))})  # fmt: skip
    hubs = []
    for hub_no, area in enumerate(areas, start=1):
        node = _median(g1, [names[id(grp)] for grp in area], street_nodes)
        hubs.append((f"FDH-{hub_no}", node, area))

    # 3. splice cases
    hub_node = {name: node for name, node, _ in hubs}
    hub_point = {name: g1.graph.nodes[node].at[:2] for name, node, _ in hubs}
    cases_of = _halves([h[0] for h in hubs], math.ceil(len(hubs) / fdhs_per_splice_case),
                       hub_point.__getitem__)  # fmt: skip
    cases_of.sort(key=lambda c: (min(g1.reach(co).get(hub_node[x], 0) for x in c), c))
    taken = {node for _, node, _ in hubs} | {g1.taps[co]}
    from_co = g1.reach(co)
    case_nodes = []
    for group in cases_of:
        fields = [g1.reach(hub_node[x]) for x in group]
        pool = [n for n in street_nodes if n not in taken]
        best = min(pool, key=lambda n: (from_co.get(n, math.inf) + sum(f.get(n, math.inf)
                                                                       for f in fields),
                                        -from_co.get(n, 0), n))  # fmt: skip
        taken.add(best)
        case_nodes.append(best)

    # the final graph: every stop
    at = g1.graph.nodes
    hub_stops = [Stop(name, at[node].at[:2]) for name, node, _ in hubs]
    case_stops = [Stop(f"SC-{i}", at[n].at[:2]) for i, n in enumerate(case_nodes, start=1)]
    g = build(site, stops + fat_stops + hub_stops + case_stops, crossings=meet)
    grow = 1 + slack_pct / 100

    def meters(edges) -> float:
        return round(sum(e.length_mm for e in edges) / 1000 * grow, 1)

    cables: list[Cable] = []
    problems: list[Problem] = []
    fats: list[Fat] = []
    fdhs: list[Fdh] = []
    cases: list[SpliceCase] = []
    splitters: list[Splitter] = []
    onts: list[Ont] = []
    hub_case = {h: f"SC-{i}" for i, grp in enumerate(cases_of, start=1) for h in grp}
    hub_splitters = {}
    for name, _, area in hubs:
        drops = sum(len(x[2]) for x in area)
        hub_splitters[name] = len(_shares(drops, per_splitter))

    # 4. feeders
    feeder_m: dict[str, float] = {}
    for i, group in enumerate(cases_of, start=1):
        sc = f"SC-{i}"
        f2s = []
        for h in group:
            r = g.route(sc, h)
            working = hub_splitters[h]
            cables.append(Cable(f"F2-{h.split('-')[1]}", "F2", sc, h, r.edges,
                                _count(working, spare_pct, counts), working, meters(r.edges),
                                nodes=r.nodes))  # fmt: skip
            f2s.append(cables[-1])
        r = g.route(co, sc)
        working = sum(c.working for c in f2s)
        f1 = Cable(f"F1-{i}", "F1", co, sc, r.edges, _count(working, spare_pct, counts),
                   working, meters(r.edges), nodes=r.nodes)  # fmt: skip
        cables.insert(len(cables) - len(f2s), f1)
        for c in f2s:
            feeder_m[c.b] = round(f1.length_m + c.length_m, 1)
        cases.append(SpliceCase(sc, g.nodes[sc], at[case_nodes[i - 1]].at[:2], tuple(group)))

    # 5. distribution, splitters, ports and drops; ports in splice case order, so each splice
    # case's PONs come from consecutive OLT ports
    port = 0
    in_case = {h: (i, j) for i, grp in enumerate(cases_of) for j, h in enumerate(grp)}
    for name, _, area in sorted(hubs, key=lambda t: in_case[t[0]]):
        number = name.split("-")[1]
        tree = g.tree(name)
        fat_names = [names[id(x)] for x in area]
        fat_node = {f: g.nodes[f] for f in fat_names}
        children: dict[str, list[tuple[str, Edge]]] = defaultdict(list)
        below: dict[str, int] = defaultdict(int)
        for f in fat_names:
            nd = fat_node[f]
            below[nd] += 1
            route = g.route(name, f)
            got = tree[nd][0]
            if got > route.length_mm:  # pragma: no cover (one search, one answer)
                problems.append(
                    Problem(
                        "route",
                        f"{f}: the hub's tree reaches it in {got} mm, "
                        f"the engine's route in {route.length_mm} mm.",
                        (f,),
                    )
                )
            while (e := tree[nd][1]) is not None:
                up = e.other(nd)
                if (nd, e) not in children[up]:
                    children[up].append((nd, e))
                    below.setdefault(up, 0)
                nd = up
        for nd in sorted(below, key=lambda m: -tree[m][0]):
            for kid, _ in children[nd]:
                below[nd] += below[kid]  # nodes come deepest first, so each child is done
        fats_at: dict[str, list[str]] = defaultdict(list)
        for f in fat_names:
            fats_at[fat_node[f]].append(f)
        root = g.nodes[name]
        serial = 0
        splices_to: dict[str, int] = {}
        dist_m: dict[str, float] = {}
        starts = [
            (kid, e, "", 1) for kid, e in sorted(children[root], key=lambda t: (-below[t[0]], t[0]))
        ]
        for f in fats_at.get(root, []):  # a FAT at the hub itself
            splices_to[f], dist_m[f] = 2, 0.0
        while starts:
            node, edge, parent, splices = starts.pop(0)
            serial += 1
            cname = f"D-{number}.{serial}"
            edges, served, path_nodes = [edge], [], [edge.other(node), node]
            here = node
            while True:
                for f in fats_at.get(here, []):
                    served.append(f)
                    splices_to[f] = splices + 1
                    dist_m[f] = meters(g.path(name, tree, here))
                kids = sorted(children[here], key=lambda t: (-below[t[0]], t[0]))
                if not kids:
                    break
                for kid, e in kids[1:]:
                    starts.append((kid, e, cname, splices + 1))
                here, nxt = kids[0]
                edges.append(nxt)
                path_nodes.append(here)
            working = fat_ports * below[node]
            cables.append(Cable(cname, "distribution", parent or name, served[-1], tuple(edges),
                                _count(working, spare_pct, counts), working, meters(edges),
                                parent, tuple(served), tuple(path_nodes)))  # fmt: skip
        # splitters in FAT order, then ports
        ordered = sorted(fat_names, key=lambda f: (tree[fat_node[f]][0], f))
        slots = [(f, k, pid) for f in ordered for k, pid in enumerate(
            [p.id for p in next(x for x in area if names[id(x)] == f)[2]], start=1)]  # fmt: skip
        names_s, k = [], 0
        for s_i, size in enumerate(_shares(len(slots), per_splitter), start=1):
            sname = f"{name}/S{s_i}"
            olt_i, port_i = divmod(port, per_olt)
            olt_port = f"OLT-{olt_i + 1}/{port_i + 1}"
            port += 1
            these = slots[k : k + size]
            k += size
            ont_names = []
            for out, (f, fport, pid) in enumerate(these, start=1):
                route = g.route(f, pid)
                oname = f"ONT-{pid}"
                ont_names.append(oname)
                onts.append(Ont(oname, pid, address[pid], f, fport, name, sname, out,
                                olt_port, feeder_m[name], dist_m[f], meters(route.edges),
                                splices_to[f], ""))  # fmt: skip
                cables.append(Cable(f"DR-{pid}", "drop", f, pid, route.edges, 1, 1,
                                    meters(route.edges), nodes=route.nodes))  # fmt: skip
            splitters.append(Splitter(sname, name, olt_port, tuple(ont_names)))
            names_s.append(sname)
        for x in area:
            fats.append(Fat(names[id(x)], g.nodes[names[id(x)]], x[1], x[0],
                            tuple(p.id for p in x[2]), name))  # fmt: skip
        fdhs.append(Fdh(name, g.nodes[name], at[hub_node[name]].at[:2], tuple(ordered),
                        tuple(names_s), hub_case[name]))  # fmt: skip
    fdhs.sort(key=lambda h: int(h.name.split("-")[1]))
    fats.sort(key=lambda f: [int(v) for v in f.name.split("-")[1].split(".")])

    # 6. addresses: every host of the network, dual stack
    olts = math.ceil(port / per_olt)
    plan, plan6, onts = _addresses(onts, olts, [min(per_olt, port - i * per_olt) * split
                                                for i in range(olts)], split, block, block6,
                                   vlan, subscriber_vlan, management_vlan,
                                   delegated_prefixlen)  # fmt: skip
    for c in cables:
        if c.level != "drop" and c.working > usable(c.fibers, spare_pct):  # pragma: no cover
            problems.append(Problem("capacity", f"{c.name} works {c.working} of {c.fibers} "
                                    "fibers, past its spare share.", (c.name,)))  # fmt: skip
    d = FtthDesign(given, g, fats, fdhs, cases, splitters, cables, onts, olts, pon_class,
                   split, plan, problems, fat_ports, olt_ports, fdh_ports,
                   fdh_splitter_slots, plan6, guide)  # fmt: skip
    if attenuators:
        _attenuate(d, sorted(attenuators))
    return d


def _addresses(onts: list[Ont], olts: int, outputs: list[int], split: int, block: str,
               block6: str, vlan: int, subscriber_vlan: int, management_vlan: int,
               delegated_prefixlen: int) -> tuple[Plan, Plan, list[Ont]]:  # fmt: skip
    """The IPv4 and IPv6 plans of every host, and the ONTs with their addresses."""
    from ..ipam.plan import IpamError, Need, allocate

    def needs(version: int) -> list[Need]:
        link = 31 if version == 4 else 127
        out = [Need("CO management", hosts=olts + 1, vlan=management_vlan)]
        for i, n in enumerate(outputs, start=1):
            out += [Need(f"OLT-{i} ONT management", hosts=n, vlan=vlan + i - 1, growth_pct=0),
                    Need(f"OLT-{i} subscribers", hosts=n, vlan=subscriber_vlan + i - 1,
                         growth_pct=0),
                    Need(f"OLT-{i} uplink", hosts=2, reserved=0, growth_pct=0,
                         prefixlen=link)]  # fmt: skip
            if version == 6:  # a pool of delegated prefixes, one for every splitter output
                pool = delegated_prefixlen - math.ceil(math.log2(n))
                out.append(Need(f"OLT-{i} delegated prefixes", hosts=n, reserved=0,
                                prefixlen=pool))  # fmt: skip
        return out

    try:
        if (ipaddress.ip_network(block).version, ipaddress.ip_network(block6).version) != (4, 6):
            raise PonError(f"{block} must be an IPv4 block and {block6} an IPv6 one.")
        plan, plan6 = allocate(block, needs(4)), allocate(block6, needs(6))
    except (IpamError, ValueError) as e:
        raise PonError(f"The address plan doesn't fit: {e}") from e

    def net(p: Plan, name: str):
        return ipaddress.ip_network(p.subnet(name).network)

    out = []
    for o in onts:
        olt, port_no = o.olt_port.split("/")
        n = (int(port_no) - 1) * split + o.output - 1  # the gateway takes the first address
        pool = net(plan6, f"{olt} delegated prefixes")
        out.append(replace(
            o,
            ip=str(net(plan, f"{olt} ONT management").network_address + 2 + n),
            ip6=str(net(plan6, f"{olt} ONT management").network_address + 2 + n),
            wan=str(net(plan, f"{olt} subscribers").network_address + 2 + n),
            wan6=str(net(plan6, f"{olt} subscribers").network_address + 2 + n),
            prefix=f"{pool.network_address + n * 2 ** (128 - delegated_prefixlen)}"
                   f"/{delegated_prefixlen}",
        ))  # fmt: skip
    return plan, plan6, sorted(out, key=lambda o: o.parcel)


def _attenuate(d: FtthDesign, values: list[float]) -> None:
    """Give each OLT port whose least-loss path is under its class's floor the smallest fixed
    attenuator that lifts it over, if its worst path still closes with it; a port none fits
    is a ``budget`` problem."""
    floor = path_class(d.pon_class).min_loss_db
    budgets = d.budgets()
    out = []
    for s in d.splitters:
        mine = [budgets[o] for o in s.onts]
        short = floor - min(b.min_loss_db for b in mine)
        if short <= EPS:
            out.append(s)
            continue
        room = min(min(b.downstream.sensitivity_margin_db, b.upstream.sensitivity_margin_db)
                   for b in mine)  # fmt: skip
        pick = next((v for v in values if v >= short - EPS and v <= room + EPS), None)
        if pick is None:
            d.problems.append(Problem("budget", f"{s.olt_port}: its nearest ONT loses "
                                      f"{short:.1f} dB under the {floor:g} dB floor, and no "
                                      f"attenuator on hand fits the {room:.1f} dB its farthest "
                                      "ONT has to spare.", (s.olt_port, s.name)))  # fmt: skip
            out.append(s)
            continue
        out.append(Splitter(s.name, s.fdh, s.olt_port, s.onts, pick))
    d.splitters = out
    d.__dict__.pop("odns", None)  # the trees change with their attenuators


def _mean(points) -> Point:
    xs, ys = zip(*points, strict=True)
    return (sum(xs) / len(xs), sum(ys) / len(ys))


CABLE_HEADER = ("Cable", "Level", "From", "To", "Fibers", "Working", "Length (m)")


def cable_schedule(d: FtthDesign, *, drops: bool = False) -> list[tuple]:
    """The cable schedule: each cable's name, level, ends, fiber count, working fibers and
    length with slack (``CABLE_HEADER``), drops left out unless asked for.

    Parameters
    ----------
    d
        The design.
    drops
        Whether to list the drops.

    Returns
    -------
    list[tuple]
        The rows.
    """
    return [(c.name, c.level, c.a, c.b, c.fibers, c.working, f"{c.length_m:.0f}")
            for c in d.cables if drops or c.level != "drop"]  # fmt: skip


SPLITTER_HEADER = ("Splitter", "Hub", "OLT port", "ONTs", "Spare outputs", "Feeder (m)",
                   "Farthest ONT (m)", "Attenuator (dB)")  # fmt: skip


def splitter_schedule(d: FtthDesign) -> list[tuple]:
    """Each splitter's hub, OLT port, ONTs, spare outputs, feeder length, farthest ONT and the
    attenuator at its OLT port (``SPLITTER_HEADER``).

    Parameters
    ----------
    d
        The design.

    Returns
    -------
    list[tuple]
        The rows.
    """
    onts = {o.name: o for o in d.onts}
    return [(s.name, s.fdh, s.olt_port, len(s.onts), d.split - len(s.onts),
             f"{onts[s.onts[0]].feeder_m:.0f}",
             f"{max(onts[o].length_m for o in s.onts):.0f}",
             f"{s.attenuator_db:g}" if s.attenuator_db else "-") for s in d.splitters]  # fmt: skip


ONT_HEADER = ("ONT", "Address", "FAT/port", "Splitter/output", "OLT port", "Length (m)",
              "Loss down (dB)", "Margin down (dB)", "IP")  # fmt: skip


def ont_schedule(d: FtthDesign, budgets: dict[str, OntBudget] | None = None) -> list[tuple]:
    """Each ONT's address, FAT port, splitter output, OLT port, fiber length, the most it
    loses downstream and the margin left, and its management address (``ONT_HEADER``).

    Parameters
    ----------
    d
        The design.
    budgets
        The budgets, from ``d.budgets()`` when None.

    Returns
    -------
    list[tuple]
        The rows, by parcel.
    """
    b = budgets if budgets is not None else d.budgets()
    return [
        (
            o.name,
            o.address,
            f"{o.fat}/{o.fat_port}",
            f"{o.splitter}/{o.output}",
            o.olt_port,
            f"{o.length_m:.0f}",
            f"{b[o.name].downstream.max_loss_db:.2f}",
            f"{b[o.name].downstream.sensitivity_margin_db:.2f}",
            o.ip,
        )
        for o in d.onts
    ]


BOM_HEADER = ("Item", "Description", "Qty", "Unit")


def bom(d: FtthDesign, *, connector: str = "SC/APC") -> list[tuple[str, str, float, str]]:
    """The design's bill of materials (``BOM_HEADER``): the active equipment, the passive
    parts in the plant, the cable by level and fiber count (length with slack, m), the fusion
    splices and the patch cords. Parts are generic, named by what they must do.

    Fusion splices count each fiber spliced: every F1 fiber onto the central office's ODF
    pigtails, each F2's working fibers onto its F1 in the splice case, every F2 fiber and every
    distribution fiber onto pigtails in the hub, each branch cable's fibers onto its parent in
    its branch closure, and each FAT's tail onto its distribution cable.

    Parameters
    ----------
    d
        The design.
    connector
        The connector the patch cords, FATs and attenuators take.

    Returns
    -------
    list[tuple[str, str, float, str]]
        (item, description, quantity, unit), in order.
    """
    cls = path_class(d.pon_class)
    system = cls.system.name
    used_ports = len(d.splitters)
    rows: list[tuple[str, str, float, str]] = [
        ("OLT", f"{system} OLT, {d.olt_ports} PON ports", d.olts, "each"),
        ("OLT optic", f"{system} OLT transceiver, class {cls.name}", used_ports, "each"),
        ("ONT", f"{system} ONT, class {cls.name}", len(d.onts), "each"),
        ("FDH", f"Fiber distribution hub, {d.fdh_ports} distribution ports, "
         f"{d.fdh_splitter_slots} splitter slots", len(d.fdhs), "each"),
        ("Splitter", f"1:{d.split} PLC splitter module, {connector}", len(d.splitters), "each"),
        ("FAT", f"Fiber access terminal, {d.fat_ports} hardened ports, {connector} adapters",
         len(d.fats), "each"),
        ("Splice case", "Feeder splice case (F1 to F2)", len(d.splice_cases), "each"),
    ]  # fmt: skip
    branches = sum(1 for c in d.cables if c.level == "distribution" and c.parent)
    if branches:
        rows.append(("Branch closure", "Distribution branch splice closure", branches, "each"))
    att: dict[float, int] = {}
    for s in d.splitters:
        if s.attenuator_db:
            att[s.attenuator_db] = att.get(s.attenuator_db, 0) + 1
    for v in sorted(att):
        rows.append(("Attenuator", f"Fixed in-line attenuator, {v:g} dB, {connector}", att[v],
                     "each"))  # fmt: skip
    cable: dict[tuple[str, int], list[float]] = {}
    for c in d.cables:
        cable.setdefault((c.level, c.fibers), []).append(c.length_m)
    names = {"F1": "F1 feeder cable", "F2": "F2 feeder cable",
             "distribution": "Distribution cable", "drop": "Drop cable"}  # fmt: skip
    for level in ("F1", "F2", "distribution", "drop"):
        for (lv, fibers), lengths in sorted(cable.items(), key=lambda t: t[0][1]):
            if lv == level:
                what = (f"1 fiber, hardened preconnectorized drop, {connector}" if level == "drop"
                        else f"{fibers} fibers, single-mode G.652.D")  # fmt: skip
                rows.append((names[level], f"{what} ({len(lengths)} pieces)",
                             round(sum(lengths)), "m"))  # fmt: skip
    f1 = sum(c.fibers for c in d.cables if c.level == "F1")
    f2 = [c for c in d.cables if c.level == "F2"]
    dist = [c for c in d.cables if c.level == "distribution"]
    splices = (f1 + sum(c.working for c in f2) + sum(c.fibers for c in f2)
               + sum(c.fibers for c in dist if not c.parent)
               + sum(c.fibers for c in dist if c.parent) + d.fat_ports * len(d.fats))  # fmt: skip
    rows.append(("Fusion splice", "Fusion splice with protection sleeve", splices, "each"))
    rows.append(("Patch cord", f"OLT port to ODF, {connector}, single-mode", used_ports, "each"))
    rows.append(("Patch cord", f"Splitter output to distribution port in the hub, {connector}",
                 len(d.onts), "each"))  # fmt: skip
    return rows


def bom_table(
    d: FtthDesign, *, title: str = "FTTH bill of materials", size_mm: float = 2.0
) -> Table:
    """The bill of materials as a schedule (``draw.sheets.Table``).

    Parameters
    ----------
    d
        The design.
    title
        Its title.
    size_mm
        Its text size.

    Returns
    -------
    Table
        The schedule.
    """
    from ...draw.sheets import Column, Table

    cols = [Column("Item", 30), Column("Description", 104), Column("Qty", 18, "end"),
            Column("Unit", 12)]  # fmt: skip
    rows = [(i, desc, f"{q:,.0f}", u) for i, desc, q, u in bom(d)]
    notes = ["Cable lengths are route lengths with the design's slack. Parts are generic, "
             "named by what they must do: use the project's own products."]  # fmt: skip
    return Table(title, cols, rows, size_mm, notes)


ADDRESS_HEADER = ("ONT", "OLT port/output", "Mgmt VLAN", "Mgmt IPv4", "Mgmt IPv6",
                  "Subscriber VLAN", "WAN IPv4", "WAN IPv6", "Delegated prefix")  # fmt: skip


def address_schedule(d: FtthDesign) -> list[tuple]:
    """Each ONT's address assignments (``ADDRESS_HEADER``): its OLT port and splitter output,
    its management VLAN and addresses, and the subscriber VLAN, WAN addresses and delegated
    IPv6 prefix of the gateway behind it.

    Parameters
    ----------
    d
        The design.

    Returns
    -------
    list[tuple]
        The rows, by parcel.
    """
    vlans = {s.name: s.vlan for s in d.ip.subnets}
    return [(o.name, f"{o.olt_port}/{o.output}",
             vlans[f"{o.olt_port.split('/')[0]} ONT management"], o.ip, o.ip6,
             vlans[f"{o.olt_port.split('/')[0]} subscribers"], o.wan, o.wan6, o.prefix)
            for o in d.onts]  # fmt: skip


def address_table(d: FtthDesign, *, title: str = "ONT address assignments",
                  size_mm: float = 2.0, rows: int | None = None) -> Table:  # fmt: skip
    """The address assignments as a schedule (``draw.sheets.Table``), every ONT or the first
    ``rows`` of them; ``draw.sheets.flow`` sets a long one on as many sheets as it takes.

    Parameters
    ----------
    d
        The design.
    title
        Its title.
    size_mm
        Its text size.
    rows
        How many ONTs to list, all when None.

    Returns
    -------
    Table
        The schedule.
    """
    from ...draw.sheets import Column, Table

    k = size_mm / 2
    widths = (24, 22, 14, 22, 46, 18, 22, 46, 46)
    cols = [Column(h, w * k, "end" if "VLAN" in h else "start")
            for h, w in zip(ADDRESS_HEADER, widths, strict=True)]  # fmt: skip
    body = address_schedule(d)[:rows]
    notes = [f"{len(body)} of {len(d.onts)} ONTs. Each address follows from the ONT's OLT port "
             "and splitter output, so lighting a spare output never moves one."]  # fmt: skip
    return Table(title, cols, [tuple(map(str, r)) for r in body], size_mm, notes)
