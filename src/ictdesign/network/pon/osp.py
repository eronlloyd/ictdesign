"""A PON defined on a site's outside plant: OLTs, splitters and ONTs at its places, fed over its
placed cables, so the ODN, its losses and every diagram come from the one model (#768).

A ``SitePon`` names where each part of the network is on a ``spaces.site.Site`` and how it is
fed:

* an ``Olt`` stands in a building or site space (``at``), with its ``ports`` and PON class;
* a ``Splitter`` stands at a closure's structure or pole, a site space or a building, fed from
  an OLT port (``"OLT-1/3"``) or another splitter's output (``"SP-1/5"``) over the site cables
  named in ``cables``, in order from the feed to the splitter;
* an ``Ont`` is a subscriber's ONT (or the port of a terminal it hangs off) at a place, fed from
  a splitter output over ``cables`` and a ``drop_m`` beyond the last one.

The fiber between a part and its feed is measured along the cables' sequential length marks
(``cabling.osp.marks``), so slack stored on the way counts. Its splices are one at each end
(the splitter's or ODF's pigtail, the terminal), one at each place the run changes from one
cable to the next, and one at each reel break it passes (``cabling.osp.reels``); a cable
expressed through a closure is not spliced there. ``odns`` builds one ``network.pon.Odn`` for
each lit OLT port, so ``ont_budgets``, ``odn_return_loss`` and ``port_reach`` run on it as on
any other, and ``budgets`` gives every ONT's power budget against its OLT's class. ``check``
finds what doesn't fit: a part at a place the site doesn't have, a feed that isn't there, a
cable that doesn't pass both ends, an output or port used twice, a port past the OLT's count.

>>> from ictdesign.cabling.osp import Closure, Placement
>>> from ictdesign.pathways.structures import Structure
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> site = Site("Campus")
>>> site.buildings += [SiteBuilding("HQ", rect(-15000, -10000, 12000, 20000)),
...                    SiteBuilding("Lab", rect(240000, -10000, 12000, 20000))]
>>> site.structures.append(Structure("HH-1", 100000, 0, "handhole-30x48x36-t22"))
>>> site.pathways += [DuctRoute("D-1", ((-3000, 0), (100000, 0)), a="HQ", b="HH-1"),
...                   DuctRoute("D-2", ((100000, 0), (240000, 0)), a="HH-1", b="Lab")]
>>> site.cables += [Placement("F-1", "loose-tube-144", ("D-1",)),
...                 Placement("F-2", "loose-tube-72", ("D-2",))]
>>> site.closures.append(Closure("SC-1", "HH-1"))
>>> pon = SitePon([Olt("OLT-1", "HQ")],
...               [Splitter("SP-1", "HH-1", "OLT-1/1", ("F-1",), split="1:8")],
...               [Ont("ONT-1", "Lab", "SP-1/1", ("F-2",), drop_m=30)])
>>> check(site, pon)
[]
>>> [(r.a, r.b, r.length_m, r.splices) for r in runs(site, pon)]
[('HQ', 'HH-1', 103.0, 2), ('HH-1', 'Lab', 170.0, 2)]
>>> b = budgets(site, pon)["ONT-1"]
>>> b.length_m, round(b.max_loss_db, 2)
(273.0, 17.13)
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ...problems import Problem as BaseProblem
from .budget import OntBudget, ont_budgets
from .classes import PonError, path_class
from .odn import Odn

if TYPE_CHECKING:
    from ...spaces.site import Site

__all__ = ["Olt", "Splitter", "Ont", "SitePon", "Run", "Problem", "places", "parse_feed",
           "runs", "check", "odns", "budgets", "port_pathways"]  # fmt: skip


@dataclass(frozen=True, slots=True)
class Olt:
    """An OLT in a building or site space (``at``): its ``name``, its PON ``ports`` and the
    optical path loss class every port runs (``pon_class``, a row of ``data/pon.toml``), and the
    mated connectors at its ODF on each port's leg (``connectors``)."""

    name: str
    at: str
    ports: int = 16
    pon_class: str = "xgs-pon-n1"
    connectors: int = 1

    def __post_init__(self):
        if self.ports < 1:
            raise PonError(f"OLT {self.name} has at least one port, not {self.ports}.")
        path_class(self.pon_class)


@dataclass(frozen=True, slots=True)
class Splitter:
    """A splitter at a place of the site (``at``: a structure or pole with a closure, a site
    space or a building), fed from ``feed`` (``"OLT-1/3"``: port 3 of OLT-1, or ``"SP-1/5"``:
    output 5 of splitter SP-1) over the site ``cables`` from the feed's place to here, in order;
    its balanced ``split`` (``"1:32"``) and the mated ``connectors`` on its leg besides the
    splitters' own."""

    name: str
    at: str
    feed: str
    cables: tuple[str, ...]
    split: str = "1:32"
    connectors: int = 0

    @property
    def outputs(self) -> int:
        """How many outputs it has."""
        return int(self.split.split(":")[1])


@dataclass(frozen=True, slots=True)
class Ont:
    """An ONT at a place of the site (``at``), fed from a splitter output (``feed``, as
    ``"SP-1/5"``) over the site ``cables`` from the splitter's place, then ``drop_m`` of drop
    beyond the last one; ``connectors`` counts the mated pairs on its leg (a terminal's port)."""

    name: str
    at: str
    feed: str
    cables: tuple[str, ...]
    drop_m: float = 0.0
    connectors: int = 1


@dataclass
class SitePon:
    """A PON on a site: its ``olts``, ``splitters`` and ``onts``, each at a place of the site and
    fed over its cables."""

    olts: list[Olt] = field(default_factory=list)
    splitters: list[Splitter] = field(default_factory=list)
    onts: list[Ont] = field(default_factory=list)

    def parts(self) -> list[Olt | Splitter | Ont]:
        """Every part: the OLTs, then the splitters, then the ONTs."""
        return [*self.olts, *self.splitters, *self.onts]

    def fed(self) -> list[Splitter | Ont]:
        """Every part with a feed: the splitters, then the ONTs."""
        return [*self.splitters, *self.onts]

    def named(self) -> dict[str, Olt | Splitter | Ont]:
        """Every part by name."""
        return {p.name: p for p in self.parts()}


@dataclass(frozen=True, slots=True)
class Run:
    """The fiber that feeds part ``name``: from ``a`` (its feed's place) to ``b`` (its own),
    over ``cables``, through the site ``pathways`` it rides in order, ``length_m`` long with the
    drop, with ``splices`` along it."""

    name: str
    feed: str
    a: str
    b: str
    cables: tuple[str, ...]
    pathways: tuple[str, ...]
    length_m: float
    splices: int


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """Something wrong with a PON on a site: its ``kind`` (``name``, ``place``, ``feed``,
    ``cable``, ``port``), a ``message`` and the names it concerns."""


def places(site: Site) -> dict[str, str]:
    """Every place a PON part can stand at on the site, by name: ``building``, ``space``,
    ``structure`` and ``pole``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.

    Returns
    -------
    dict[str, str]
        Place name to its kind.
    """
    out = {b.name: "building" for b in site.buildings}
    out |= {s.name: "space" for s in site.spaces}
    out |= {s.tag: "structure" for s in site.structures}
    out |= {p.tag: "pole" for p in site.poles}
    return out


def parse_feed(feed: str) -> tuple[str, int]:
    """A feed's part and port: ``"OLT-1/3"`` is ``("OLT-1", 3)``.

    Parameters
    ----------
    feed
        The feed, as ``"<part>/<port>"``.

    Returns
    -------
    tuple[str, int]
        The part's name and the port, from 1.

    Raises
    ------
    PonError
        It isn't a part and a port.
    """
    name, _, port = feed.rpartition("/")
    if not name or not port.isdigit() or int(port) < 1:
        raise PonError(f"A feed is a part and a port from 1, as OLT-1/3, not {feed!r}.")
    return name, int(port)


def _placement(site: Site, name: str):
    for c in site.cables:
        if c.name == name:
            return c
    raise PonError(f"{site.name} places no cable {name!r}.")


def _leg(site: Site, cable: str, a: str, b: str) -> tuple[float, tuple[str, ...], int]:
    """Along ``cable`` from place ``a`` to ``b``: its length, the pathways and the reel
    breaks between."""
    from ...cabling.osp import marks, reels, segments

    p = _placement(site, cable)
    ms = marks(site, p)
    at = [m.at for m in ms]
    if a not in at or b not in at:
        missing = a if a not in at else b
        raise PonError(f"Cable {cable} doesn't pass {missing}; it runs {' – '.join(at)}.")
    i, j = at.index(a), at.index(b)
    lo, hi = min(i, j), max(i, j)
    length = ms[hi].arrive_m - ms[lo].leave_m
    ways = tuple(s.pathway for s in segments(site, p)[lo:hi])
    breaks = {r.b for r in reels(site, p)[:-1]}
    passed = sum(1 for k in range(lo + 1, hi) if at[k] in breaks)
    return round(length, 3), ways if i <= j else ways[::-1], passed


def _junction(site: Site, here: str, cable: str, after: str) -> str:
    """Where the run leaves ``cable`` for ``after``: the first place past ``here`` on
    ``cable`` that ``after`` also passes."""
    from ...cabling.osp import marks

    on = [m.at for m in marks(site, _placement(site, cable))]
    nxt = {m.at for m in marks(site, _placement(site, after))}
    if here not in on:
        raise PonError(f"Cable {cable} doesn't pass {here}.")
    i = on.index(here)
    for order in (on[i + 1 :], on[:i][::-1]):
        for place in order:
            if place in nxt:
                return place
    raise PonError(f"Cables {cable} and {after} never meet.")


def _run(site: Site, part: Splitter | Ont, a: str) -> Run:
    if not part.cables:
        raise PonError(f"{part.name} names no cable to its feed {part.feed}.")
    here, length, splices = a, 0.0, 2
    ways: tuple[str, ...] = ()
    for k, cable in enumerate(part.cables):
        last = k == len(part.cables) - 1
        there = part.at if last else _junction(site, here, cable, part.cables[k + 1])
        m, w, breaks = _leg(site, cable, here, there)
        length, ways, splices = length + m, ways + w, splices + breaks + (0 if last else 1)
        here = there
    drop = part.drop_m if isinstance(part, Ont) else 0.0
    return Run(part.name, part.feed, a, part.at, part.cables, ways, round(length + drop, 3),
               splices)  # fmt: skip


def _feed_place(pon: SitePon, feed: str) -> str:
    name, _ = parse_feed(feed)
    part = pon.named().get(name)
    if part is None or isinstance(part, Ont):
        raise PonError(f"Feed {feed} names no OLT or splitter.")
    return part.at


def runs(site: Site, pon: SitePon) -> list[Run]:
    """The fiber run that feeds each splitter and ONT, in that order.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.

    Returns
    -------
    list[Run]
        One run for each splitter, then each ONT.

    Raises
    ------
    PonError
        A feed, cable or place that doesn't fit (``check`` lists them all).
    """
    return [_run(site, p, _feed_place(pon, p.feed)) for p in pon.fed()]


def check(site: Site, pon: SitePon) -> list[Problem]:
    """What is wrong with the PON on the site: two parts with one name, a part at a place the
    site doesn't have, a feed that isn't an OLT port or splitter output, a port past its OLT's
    or splitter's count or used twice, and a run its cables can't make.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.

    Returns
    -------
    list[Problem]
        The problems found.
    """
    out: list[Problem] = []
    seen: set[str] = set()
    for p in pon.parts():
        if p.name in seen:
            out.append(Problem("name", f"Two parts are named {p.name}.", (p.name,)))
        seen.add(p.name)
    where = places(site)
    for p in pon.parts():
        if p.at not in where:
            out.append(Problem("place", f"{p.name} is at {p.at}, which is not a building, "
                               "site space, structure or pole of the site.",
                               (p.name, p.at)))  # fmt: skip
    named = pon.named()
    used: dict[str, str] = {}
    for p in pon.fed():
        try:
            src, port = parse_feed(p.feed)
        except PonError as e:
            out.append(Problem("feed", f"{p.name}: {e}", (p.name,)))
            continue
        feed = named.get(src)
        if feed is None or isinstance(feed, Ont):
            out.append(Problem("feed", f"{p.name} is fed from {p.feed}, but {src} is no OLT or "
                               "splitter.", (p.name, src)))  # fmt: skip
            continue
        if isinstance(p, Ont) and isinstance(feed, Olt):
            out.append(Problem("feed", f"{p.name} is fed straight from OLT port {p.feed}; feed "
                               "an ONT from a splitter.", (p.name, src)))  # fmt: skip
        count = feed.ports if isinstance(feed, Olt) else feed.outputs
        if port > count:
            out.append(Problem("port", f"{p.name} is fed from {p.feed}, past {src}'s {count} "
                               f"{'ports' if isinstance(feed, Olt) else 'outputs'}.",
                               (p.name, src)))  # fmt: skip
        if p.feed in used:
            out.append(Problem("port", f"{p.name} and {used[p.feed]} are both fed from "
                               f"{p.feed}.", (p.name, used[p.feed])))  # fmt: skip
        used.setdefault(p.feed, p.name)
        if p.at in where and feed.at in where:
            try:
                _run(site, p, feed.at)
            except PonError as e:
                out.append(Problem("cable", f"{p.name}: {e}", (p.name, *p.cables)))
    return out


def _root(pon: SitePon, part: Splitter | Ont) -> tuple[Olt, int]:
    named = pon.named()
    seen: set[str] = set()
    src, port = parse_feed(part.feed)
    while not isinstance(named[src], Olt):
        if src in seen:
            raise PonError(f"{part.name}'s feed runs in a loop through {src}.")
        seen.add(src)
        src, port = parse_feed(named[src].feed)  # type: ignore[union-attr]
    olt = named[src]
    assert isinstance(olt, Olt)
    return olt, port


def _kind(where: dict[str, str], site: Site, at: str, ont: bool = False) -> str:
    kind = where.get(at, "")
    if ont:
        return "premises" if kind == "building" else "terminal"
    if kind == "space":
        return "cabinet"
    if kind == "building":
        return "telecom-room"
    return "closure"


def odns(site: Site, pon: SitePon) -> dict[str, Odn]:
    """One ODN for each lit OLT port, named ``"<OLT>/<port>"``, with every splitter and ONT
    under it and the fiber, splices and connectors of each leg as the site gives them.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.

    Returns
    -------
    dict[str, Odn]
        The ODNs, by OLT port, in port order.

    Raises
    ------
    PonError
        The PON has a problem ``check`` finds.
    """
    problems = check(site, pon)
    if problems:
        raise PonError(problems[0].message)
    where = places(site)
    feeds = {r.name: r for r in runs(site, pon)}
    olts = {o.name: o for o in pon.olts}
    out: dict[str, Odn] = {}
    children: dict[str, list[Splitter | Ont]] = {}
    for p in pon.fed():
        children.setdefault(parse_feed(p.feed)[0], []).append(p)

    def add(odn: Odn, parent: str, node: str) -> None:
        for p in sorted(children.get(parent, []), key=lambda q: parse_feed(q.feed)[1]):
            port = parse_feed(p.feed)[1]
            r = feeds[p.name]
            if isinstance(p, Splitter):
                odn.splitter(p.name, node, length_m=r.length_m, split=p.split, port=port,
                             kind=_kind(where, site, p.at), site=p.at, splices=r.splices,
                             connectors=p.connectors)  # fmt: skip
                add(odn, p.name, p.name)
            else:
                odn.ont(p.name, node, length_m=r.length_m, port=port,
                        kind=_kind(where, site, p.at, ont=True), site=p.at, splices=r.splices,
                        connectors=p.connectors)  # fmt: skip

    for olt in pon.olts:
        lit = sorted({parse_feed(p.feed)[1] for p in children.get(olt.name, [])})
        for port in lit:
            root = f"{olt.name}/{port}"
            odn = Odn(root, site=olt.at, kind="co", name=root)
            for p in sorted(children.get(olt.name, []), key=lambda q: q.feed):
                if parse_feed(p.feed)[1] != port or not isinstance(p, Splitter):
                    continue
                r = feeds[p.name]
                odn.splitter(p.name, root, length_m=r.length_m, split=p.split,
                             kind=_kind(where, site, p.at), site=p.at, splices=r.splices,
                             connectors=p.connectors + olts[olt.name].connectors)  # fmt: skip
                add(odn, p.name, p.name)
            out[root] = odn
    return out


def budgets(site: Site, pon: SitePon, **options) -> dict[str, OntBudget]:
    """Every ONT's power budget in both directions, against its OLT's class
    (``network.pon.ont_budgets``, which takes the ``options``).

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.
    **options
        ``ont_budgets``' keywords, such as ``margin_db``.

    Returns
    -------
    dict[str, OntBudget]
        By ONT name, in ONT order.
    """
    olts = {o.name: o for o in pon.olts}
    found: dict[str, OntBudget] = {}
    for root, odn in odns(site, pon).items():
        olt = olts[root.rpartition("/")[0]]
        for name, b in ont_budgets(odn.graph, root, pon_class=olt.pon_class,
                                   **options).items():  # fmt: skip
            found[str(name)] = b
    return {o.name: found[o.name] for o in pon.onts if o.name in found}


def port_pathways(site: Site, pon: SitePon) -> dict[str, tuple[str, ...]]:
    """The site pathways each lit OLT port's fibers ride, by port (``"OLT-1/3"``), each in the
    order first reached.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.

    Returns
    -------
    dict[str, tuple[str, ...]]
        Port to pathway names.
    """
    out: dict[str, list[str]] = {}
    for r in runs(site, pon):
        part = pon.named()[r.name]
        assert isinstance(part, Splitter | Ont)
        olt, port = _root(pon, part)
        ways = out.setdefault(f"{olt.name}/{port}", [])
        ways += [w for w in r.pathways if w not in ways]
    return {k: tuple(v) for k, v in sorted(out.items(), key=lambda kv: _port_key(kv[0]))}


def _port_key(port: str) -> tuple[str, int]:
    name, n = parse_feed(port)
    return name, n
