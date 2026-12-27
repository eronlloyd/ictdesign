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

``ladder`` lists every loss on an ONT's path in order, adding up to its budget;
``assignments`` gives each run a fiber in every cable it rides, in TIA-598 colors; and
``splice_plans`` joins those fibers in each closure: feed to splitter input, outputs to the
runs they feed, one cable to the next. ``network.pon.osp_views`` draws them.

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
from typing import TYPE_CHECKING, Any

from ...problems import Problem as BaseProblem
from .budget import OntBudget, ont_budgets
from .classes import PonError, path_class
from .odn import Odn

if TYPE_CHECKING:
    from ...cabling.splices import SplicePlan
    from ...optical.budget import LossItem
    from ...spaces.site import Site

__all__ = ["Olt", "Splitter", "Ont", "SitePon", "Run", "Problem", "Event", "Assignment", "places",
           "parse_feed", "runs", "check", "odns", "budgets", "port_pathways", "ladder",
           "assignments", "splice_plans"]  # fmt: skip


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
    space, a building or a room inside one), fed from ``feed`` (``"OLT-1/3"``: port 3 of OLT-1,
    or ``"SP-1/5"``: output 5 of splitter SP-1) over the site ``cables`` from the feed's place
    to here, in order (none when it stands in its feed's place, patched to it);
    its balanced ``split`` (``"1:32"``), the mated ``connectors`` on its leg besides the
    splitters' own, and a fixed attenuator on its feed leg (``attenuator_db``, as at an OLT
    port whose shortest path would lose less than its class's floor)."""

    name: str
    at: str
    feed: str
    cables: tuple[str, ...]
    split: str = "1:32"
    connectors: int = 0
    attenuator_db: float = 0.0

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
    ``structure``, ``pole`` and ``room`` (a space of a building's floor layouts,
    ``Site.rooms``).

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
    for name in site.rooms():
        out.setdefault(name, "room")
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
    ``cable`` where ``after`` starts or ends, since a cable is spliced on at its end; failing
    that, the first place past ``here`` that ``after`` also passes."""
    from ...cabling.osp import marks

    on = [m.at for m in marks(site, _placement(site, cable))]
    theirs = [m.at for m in marks(site, _placement(site, after))]
    if here not in on:
        raise PonError(f"Cable {cable} doesn't pass {here}.")
    i = on.index(here)
    ends = {theirs[0], theirs[-1]}
    nxt = set(theirs)
    for order in (on[i + 1 :], on[:i][::-1]):
        for place in order:
            if place in ends:
                return place
    for order in (on[i + 1 :], on[:i][::-1]):
        for place in order:
            if place in nxt:
                return place
    raise PonError(f"Cables {cable} and {after} never meet.")


def _legs(site: Site, part: Splitter | Ont, a: str) -> list[tuple[str, str, str]]:
    """The run to ``part`` from place ``a``, cable by cable: (cable, from, to); none for a part
    patched to its feed in the same place."""
    if not part.cables and part.at == a:
        return []
    if not part.cables:
        raise PonError(f"{part.name} names no cable to its feed {part.feed}.")
    out, here = [], a
    for k, cable in enumerate(part.cables):
        last = k == len(part.cables) - 1
        there = part.at if last else _junction(site, here, cable, part.cables[k + 1])
        out.append((cable, here, there))
        here = there
    return out


def _run(site: Site, part: Splitter | Ont, a: str) -> Run:
    length, splices = 0.0, 2
    ways: tuple[str, ...] = ()
    legs = _legs(site, part, a)
    for k, (cable, here, there) in enumerate(legs):
        m, w, breaks = _leg(site, cable, here, there)
        last = k == len(legs) - 1
        length, ways, splices = length + m, ways + w, splices + breaks + (0 if last else 1)
    drop = part.drop_m if isinstance(part, Ont) else 0.0
    return Run(part.name, part.feed, a, part.at, part.cables, ways, round(length + drop, 3),
               splices)  # fmt: skip


def _stops(site: Site, part: Splitter | Ont, a: str) -> list[tuple[float, str, str]]:
    """The splices inside the run to ``part`` from ``a``, in order: (meters from ``a``, place,
    why), where why is ``"reel break"`` or ``"cable change"``."""
    from ...cabling.osp import marks, reels

    out: list[tuple[float, str, str]] = []
    done = 0.0
    legs = _legs(site, part, a)
    for k, (cable, here, there) in enumerate(legs):
        p = _placement(site, cable)
        ms = marks(site, p)
        at = [m.at for m in ms]
        i, j = at.index(here), at.index(there)
        lo, hi = min(i, j), max(i, j)
        breaks = {r.b for r in reels(site, p)[:-1]}
        inner = [x for x in range(lo + 1, hi) if at[x] in breaks]
        for x in inner if i <= j else inner[::-1]:
            m = ms[x].arrive_m - ms[lo].leave_m if i <= j else ms[hi].arrive_m - ms[x].leave_m
            out.append((round(done + m, 3), at[x], "reel break"))
        done += ms[hi].arrive_m - ms[lo].leave_m
        if k < len(legs) - 1:
            out.append((round(done, 3), there, "cable change"))
    return out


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
                               "site space, structure, pole or room of the site.",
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
    if not out:
        try:
            _assign(site, pon)
        except PonError as e:
            out.append(Problem("fibers", str(e), ()))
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
        return "premises" if kind in ("building", "room") else "terminal"
    if kind == "space":
        return "cabinet"
    if kind in ("building", "room"):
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
                             connectors=p.connectors,
                             attenuation_db=p.attenuator_db)  # fmt: skip
                add(odn, p.name, p.name)
            else:
                odn.ont(p.name, node, length_m=r.length_m, port=port,
                        kind=_kind(where, site, p.at, ont=True), site=p.at, splices=r.splices,
                        connectors=p.connectors)  # fmt: skip

    for olt in pon.olts:
        lit = sorted({parse_feed(p.feed)[1] for p in children.get(olt.name, [])})
        for port in lit:
            root = f"{olt.name}/{port}"
            odn = Odn(root, site=olt.at, kind="telecom-room" if where.get(olt.at) == "room"
                      else "co", name=root)  # fmt: skip
            for p in sorted(children.get(olt.name, []), key=lambda q: q.feed):
                if parse_feed(p.feed)[1] != port or not isinstance(p, Splitter):
                    continue
                r = feeds[p.name]
                odn.splitter(p.name, root, length_m=r.length_m, split=p.split,
                             kind=_kind(where, site, p.at), site=p.at, splices=r.splices,
                             connectors=p.connectors + olts[olt.name].connectors,
                             attenuation_db=p.attenuator_db)  # fmt: skip
                add(odn, p.name, p.name)
            out[root] = odn
    return out


def budgets(site: Site, pon: SitePon, **options: Any) -> dict[str, OntBudget]:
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


@dataclass(frozen=True, slots=True)
class Event:
    """One step of an ONT's loss ladder: what it is (``kind``: ``connector``, ``splice``,
    ``fiber``, ``splitter``, ``attenuator`` or ``margin``), the ``place`` it is at (where a
    fiber span starts), its distance from the OLT (``at_m``), a span's ``length_m``, what it
    loses (``loss_db``), the running loss once it is passed (``total_db``) and a ``label``
    saying why it is there."""

    kind: str
    place: str
    at_m: float
    loss_db: float
    total_db: float
    label: str
    length_m: float = 0.0


def _halves(n: int) -> tuple[int, int]:
    return n - n // 2, n // 2


def ladder(site: Site, pon: SitePon, ont: str, *, direction: str = "downstream",
           connectors_per_splitter: int = 2, end_connectors: int = 2,
           margin_db: float | None = None, **options: Any) -> list[Event]:  # fmt: skip
    """Every loss on the path from the OLT to ``ont``, in order, with the running total: the
    OLT's port and ODF connectors, then for each leg its splices, fiber spans and the next
    splitter (its input connectors, its loss, its output connectors), then the terminal's
    port, the drop, the ONT's connector and the cable margin. The losses are those of
    ``budgets`` at the direction's wavelength, so the last total is its ``max_loss_db``.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.
    ont
        The ONT's name.
    direction
        ``"downstream"`` or ``"upstream"``: whose wavelength (the order is always from the
        OLT).
    connectors_per_splitter, end_connectors, margin_db, **options
        ``ont_budgets``' keywords, as ``budgets`` takes them.

    Returns
    -------
    list[Event]
        The steps, from the OLT.

    Raises
    ------
    PonError
        An ONT the PON doesn't have, or one no OLT port lights.
    """
    from .tree import _splitter_losses

    if margin_db is not None:
        options["margin_db"] = margin_db
    found = budgets(site, pon, connectors_per_splitter=connectors_per_splitter,
                    end_connectors=end_connectors, **options)  # fmt: skip
    if ont not in found:
        raise PonError(f"The PON has no lit ONT named {ont}.")
    b = found[ont]
    link = b.link(direction)  # type: ignore[arg-type]
    loss = link.max_loss
    per: dict[str, LossItem] = {i.key: i for i in loss.items}
    count = {"connectors": loss.inp.connector_count, "splices": loss.inp.splice_count}
    each = {k: (per[k].loss_db / count[k] if count[k] else 0.0) for k in count}
    alpha = loss.attenuation_db_per_km
    root = str(b.path[0])
    graph = odns(site, pon)[root].graph
    split = iter(_splitter_losses(graph, b.path, link.wavelength_nm))
    named = pon.named()
    olt = named[root.rpartition("/")[0]]
    assert isinstance(olt, Olt)
    out: list[Event] = []
    total, at = 0.0, 0.0

    def add(kind: str, place: str, loss_db: float, label: str, length_m: float = 0.0) -> None:
        nonlocal total
        total += loss_db
        out.append(Event(kind, place, round(at, 3), loss_db, total, label, length_m))

    first, last = _halves(end_connectors)
    for _ in range(first):
        add("connector", olt.at, each["connectors"], f"{olt.name} port {root.rpartition('/')[2]}")
    for _ in range(olt.connectors):
        add("connector", olt.at, each["connectors"], "ODF")
    where = olt.at
    for name in b.path[1:]:
        part = named[str(name)]
        assert isinstance(part, Splitter | Ont)
        r = _run(site, part, where)
        drop = part.drop_m if isinstance(part, Ont) else 0.0
        cable_m = r.length_m - drop
        if isinstance(part, Splitter) and part.attenuator_db:
            add("attenuator", where, part.attenuator_db, f"{part.attenuator_db:g} dB attenuator")
        add("splice", where, each["splices"], "splice at the start of the run")
        start, here = at, where
        for m, place, why in _stops(site, part, where):
            span = m - (at - start)
            add("fiber", here, alpha * span / 1000, f"{span:g} m of fiber", span)
            at = start + m
            add("splice", place, each["splices"], f"splice at a {why}")
            here = place
        span = cable_m - (at - start)
        if part.cables or span:
            add("fiber", here, alpha * span / 1000, f"{round(span, 3):g} m of fiber", span)
        at = start + cable_m
        add("splice", part.at, each["splices"], "splice at the end of the run")
        if isinstance(part, Splitter):
            into, out_of = _halves(connectors_per_splitter)
            for _ in range(part.connectors + into):
                add("connector", part.at, each["connectors"], f"{part.name} input")
            add("splitter", part.at, next(split), f"{part.name} {part.split}")
            for _ in range(out_of):
                add("connector", part.at, each["connectors"], f"{part.name} output")
        else:
            for _ in range(part.connectors):
                add("connector", part.at, each["connectors"], "terminal port")
            if drop:
                add("fiber", part.at, alpha * drop / 1000, f"{drop:g} m drop", drop)
                at += drop
            for _ in range(last):
                add("connector", part.at, each["connectors"], f"{part.name}")
        where = part.at
    if loss.margin_db:
        add("margin", where, loss.margin_db, "cable margin")
    return out


@dataclass(frozen=True, slots=True)
class Assignment:
    """The fiber that carries one run on one cable: the ``cable``, its ``fiber`` and ``tube``
    with their TIA-598 colors (``tube_color``, ``color``, ``stripe``), the part it feeds
    (``part``), its ``feed`` and the places it runs between on that cable (``a``, ``b``)."""

    cable: str
    fiber: int
    tube: int
    tube_color: str
    color: str
    stripe: str
    part: str
    feed: str
    a: str
    b: str


def _order(pon: SitePon) -> list[Splitter | Ont]:
    """The fed parts from each OLT port in port order, each splitter followed by what its
    outputs feed, in output order."""
    children: dict[str, list[Splitter | Ont]] = {}
    for p in pon.fed():
        children.setdefault(parse_feed(p.feed)[0], []).append(p)
    out: list[Splitter | Ont] = []

    def walk(name: str) -> None:
        for p in sorted(children.get(name, []), key=lambda q: parse_feed(q.feed)[1]):
            out.append(p)
            walk(p.name)

    for olt in pon.olts:
        walk(olt.name)
    return out


def assignments(site: Site, pon: SitePon) -> list[Assignment]:
    """Which fiber of which cable carries each run: from each OLT port in order, each part
    takes the next free fiber of every cable it rides, so a port's splitter feed and the
    outputs it serves sit together. A fiber carries one run end to end; its far stretch is
    not reused.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.

    Returns
    -------
    list[Assignment]
        In the order assigned.

    Raises
    ------
    PonError
        The PON has a problem ``check`` finds (a cable with too few fibers among them).
    """
    problems = check(site, pon)
    if problems:
        raise PonError(problems[0].message)
    return _assign(site, pon)


def _assign(site: Site, pon: SitePon) -> list[Assignment]:
    from ...cabling.splices import FiberCable, strand

    named = pon.named()
    taken: dict[str, int] = {}
    out: list[Assignment] = []
    for p in _order(pon):
        feed = named[parse_feed(p.feed)[0]]
        for cable, a, b in _legs(site, p, feed.at):
            n = taken.get(cable, 0) + 1
            fibers = _placement(site, cable).type.fibers
            if n > fibers:
                raise PonError(f"Cable {cable} has {fibers} fibers; {p.name} would need fiber "
                               f"{n}.")  # fmt: skip
            taken[cable] = n
            s = strand(FiberCable(cable, fibers), n)
            out.append(Assignment(cable, n, s.tube, s.tube_color, s.color, s.stripe, p.name,
                                  p.feed, a, b))  # fmt: skip
    return out


def _piece(site: Site, cable: str, here: str, other: str) -> tuple[str, bool]:
    """The name of the stretch of ``cable`` at ``here`` that runs toward ``other``, and whether
    it arrives at ``here`` (in the cable's own order) rather than leaving it: a reel's name
    where the cable breaks there or ends there, else the reel's name with the way it runs."""
    from ...cabling.osp import marks, reels

    p = _placement(site, cable)
    at = [m.at for m in marks(site, p)]
    rs = reels(site, p)
    many = len(rs) > 1

    def name(k: int) -> str:
        return f"{cable} reel {rs[k].index}" if many else cable

    i, j = at.index(here), at.index(other)
    arrives = j < i
    for k, r in enumerate(rs):
        if arrives and r.b == here:
            return name(k), True
        if not arrives and r.a == here:
            return name(k), False
    k = next(k for k, r in enumerate(rs) if at.index(r.a) < i < at.index(r.b))
    return f"{name(k)} toward {at[0] if arrives else at[-1]}", arrives


def splice_plans(site: Site, pon: SitePon) -> dict[str, SplicePlan]:
    """Every closure's splice plan with the PON's fibers joined in it: a feed fiber to its
    splitter's input, each output to the fiber of the run it feeds, a run's fiber from one cable
    to the next where it changes cables, and an ONT's fiber to its drop. Each cable whose reels
    break there is spliced straight through as ``cabling.osp.splice_plan`` has it, but for the
    fibers the PON cuts there; a cable the PON opens where it only passes through shows its
    two stretches, named for the way each runs (``"F-1 toward Shop"``). The fibers are those of
    ``assignments``.

    Cables that arrive (in each cable's own order) are on the A side and those that leave on
    the B side, with the splitters; a part spliced from both sides is listed on both, and
    ``cabling.splices.splice_diagram`` draws on each face only what is spliced from it.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.

    Returns
    -------
    dict[str, SplicePlan]
        By closure tag, in the site's order.

    Raises
    ------
    PonError
        The PON has a problem ``check`` finds.
    """
    found = assignments(site, pon)
    fiber = {(a.part, a.cable, a.a): a.fiber for a in found}
    first: dict[str, str] = {}
    for c in site.closures:
        first.setdefault(c.at, c.tag)
    out: dict[str, SplicePlan] = {}
    for closure in site.closures:
        out[closure.tag] = _closure_plan(
            site, pon, closure, fiber, first.get(closure.at) == closure.tag
        )
    return out


def _closure_plan(site: Site, pon: SitePon, closure, fiber: dict, primary: bool) -> SplicePlan:
    """One closure's plan for ``splice_plans``; the PON is joined only in the ``primary``
    closure of its place."""
    from ...cabling.osp import splice_plan as _plan
    from ...cabling.splices import FiberCable, SplicePlan
    from ...cabling.splices import Splitter as SpliceSplitter

    named = pon.named()
    x = closure.at
    base = _plan(site, closure)
    plan = SplicePlan([*base.a], [*base.b], tray_capacity=base.tray_capacity,
                      name=base.name)  # fmt: skip
    items = {i.name: i for i in (*base.a, *base.b)}
    joins: list[tuple[str, int, str, int]] = []
    cut: set[tuple[str, int]] = set()

    def item(name: str, fibers: int, a_side: bool) -> str:
        if name not in items:
            items[name] = FiberCable(name, fibers)
            (plan.a if a_side else plan.b).append(items[name])
        return name

    def end(cable: str, other: str, n: int) -> str:
        name, arrives = _piece(site, cable, x, other)
        cut.add((name, n))
        return item(name, _placement(site, cable).type.fibers, arrives)

    if primary:
        for p in _order(pon):
            feed = named[parse_feed(p.feed)[0]]
            legs = _legs(site, p, feed.at)
            ns = [fiber[p.name, c, a] for c, a, _ in legs]
            for k, (cable, a, b) in enumerate(legs):
                if b == x and k < len(legs) - 1:
                    nxt, _, far = legs[k + 1]
                    joins.append((end(cable, a, ns[k]), ns[k], end(nxt, far, ns[k + 1]),
                                  ns[k + 1]))  # fmt: skip
            if isinstance(feed, Splitter) and feed.at == x:
                cable, _, far = legs[0]
                sp = items.get(feed.name) or SpliceSplitter(feed.name, feed.outputs)
                if feed.name not in items:
                    items[feed.name] = sp
                    plan.b.append(sp)
                assert isinstance(sp, SpliceSplitter)
                port = sp.output(parse_feed(p.feed)[1])
                joins.append((feed.name, port, end(cable, far, ns[0]), ns[0]))
            cable, near, _ = legs[-1]
            if p.at == x and isinstance(p, Splitter):
                sp = items.get(p.name) or SpliceSplitter(p.name, p.outputs)
                if p.name not in items:
                    items[p.name] = sp
                    plan.b.append(sp)
                assert isinstance(sp, SpliceSplitter)
                joins.append((end(cable, near, ns[-1]), ns[-1], p.name, sp.input()))
            elif p.at == x and isinstance(p, Ont):
                drop = item(f"{p.name} drop", 1, False)
                joins.append((end(cable, near, ns[-1]), ns[-1], drop, 1))
    a_side = {i.name for i in plan.a}
    b_side = {i.name for i in plan.b}
    for u, nu, v, nv in joins:
        if u in b_side and v in a_side and not (u in a_side and v in b_side):
            u, nu, v, nv = v, nv, u, nu
        if u not in a_side:
            plan.a.append(items[u])
            a_side.add(u)
        if v not in b_side:
            plan.b.append(items[v])
            b_side.add(v)
        plan.join(u, nu, v, nv)
    for s in base.splices:
        if (s.a_cable, s.a_fiber) not in cut and (s.b_cable, s.b_fiber) not in cut:
            plan.join(s.a_cable, s.a_fiber, s.b_cable, s.b_fiber)
    return plan
