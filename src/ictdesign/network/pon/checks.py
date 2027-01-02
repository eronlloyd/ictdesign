"""One check of a whole ODN, returning the library's ``Problem`` type (``ictdesign.problems``).

``check`` runs every analysis of ``network.pon`` on one OLT port's tree against a path loss
class and reports what each found as ``Problem``\\s with a ``kind``, so one renderer, one JSON
shape and one severity filter serve a PON as they serve a rack or a DAS:

* ``loss``: a path can lose more than the class's maximum attenuation;
* ``attenuator``: a path can lose less than the class's minimum: it needs an attenuator;
* ``sensitivity``: a receiver may see less than its sensitivity with the path penalty;
* ``margin``: a path works but leaves less than the cable margin to spare (a warning);
* ``overload``: a receiver may see more than its overload;
* ``orl``: the ODN returns less than the class's minimum optical return loss, from the OLT or
  from an ONU;
* ``reach``: an ONT is past its fiber distance, logical reach or power budget;
* ``differential``: the ONTs differ by more fiber than the differential distance allows;
* ``unused``: a splitter with no ONT below it (a warning);
* ``wavelengths``: two services on the fiber overlap in wavelength, or (a warning) no example
  coexistence element carries them all.

Each problem's ``refs`` names the ONT, splitter or OLT it concerns and its ``source`` the
class row of ``data/pon.toml`` behind the limit.

>>> from ictdesign.network.pon import cascaded, check
>>> from ictdesign.problems import errors
>>> odn = cascaded([4, 8], 2000, distribution_m=[800], drop_m=50)
>>> [p.kind for p in check(odn, pon_class="gpon-b-plus")]
[]

The same ODN on XGS-PON class N1, with no fiber loss counted in the least loss (the safe
assumption), loses less than the class floor, so every ONT needs an attenuator and its
receivers may overload in both directions:

>>> found = check(odn, pon_class="xgs-pon-n1")
>>> sorted({p.kind for p in found}), len(errors(found))
(['attenuator', 'overload'], 96)
>>> for p in found[:2]:
...     print(p.message)
ont-1: the path can lose as little as 13.6 dB, under the class minimum of 14 dB: add an attenuator.
ont-1, downstream at 1577 nm: the ONU may see -8.6 dBm, 0.4 dB over its overload.
>>> found[0].refs
('ont-1',)

Given the cable's lowest attenuation, they pass:

>>> check(odn, pon_class="xgs-pon-n1", min_fiber_db_per_km=0.25)
[]
"""

from collections.abc import Hashable, Sequence

from ...draw.graph import Graph
from ...optical.budget import DEFAULT_MARGIN_DB
from ...precision import at_least, fmt, within
from ...problems import Problem as BaseProblem
from .budget import ont_budgets
from .classes import path_class
from .odn import Odn
from .orl import DEFAULT_BACKSCATTER_DB, odn_return_loss
from .reach import port_reach
from .wavelengths import wavelength_plan

KINDS = ("loss", "attenuator", "sensitivity", "margin", "overload", "orl", "reach",
         "differential", "unused", "wavelengths")  # fmt: skip


class Problem(BaseProblem):
    """Something wrong with a PON: its ``kind`` (one of ``KINDS``), a ``message``, what it
    concerns (``refs``: ONT, splitter or OLT names) and the class row behind the limit
    (``source``)."""


def check(odn: Odn | Graph, root: Hashable | None = None, *, pon_class: str = "gpon-b-plus",
          differential: str = "", services: Sequence[str] = (),
          min_fiber_db_per_km: float = 0.0, rl_grade: str = "1",
          backscatter_db: float | None = DEFAULT_BACKSCATTER_DB,
          connectors_per_splitter: int = 2, end_connectors: int = 2,
          splices_per_run: int = 2,
          margin_db: float = DEFAULT_MARGIN_DB) -> list[Problem]:  # fmt: skip
    """What a review of the ODN from ``root`` would find against ``pon_class``: the power
    budget of every ONT in both directions (``ont_budgets``), the return loss from the OLT and
    each ONU (``odn_return_loss``), each ONT's reach and the port's differential distance
    (``port_reach``), splitters with no ONT below them, and, with ``services``, the wavelength
    plan of the fiber (``wavelength_plan``). Nothing is written to the graph.

    Parameters
    ----------
    odn
        The ODN, or its graph (``gpon`` builds one).
    root
        The OLT node; by default the ODN's OLT, or ``"olt"`` for a graph.
    pon_class
        The path loss class of ``data/pon.toml`` (``gpon-b-plus``, ``xgs-pon-n1`` …).
    differential
        The differential distance category the port is planned to (``dd20``, ``dd40``); by
        default the smallest it fits.
    services
        Every service the feeder fiber carries (``gpon``, ``xgs-pon``, ``video``, ``otdr``),
        to check their wavelengths; empty skips that check.
    min_fiber_db_per_km
        The cable's lowest attenuation coefficient, for the least loss; 0 errs safe.
    rl_grade
        The connectors' return loss grade.
    backscatter_db
        The long-fiber backscatter; ``None`` leaves it out.
    connectors_per_splitter
        Connectors at each splitter.
    end_connectors
        Connectors at the two ends of each path.
    splices_per_run
        Splices in each run.
    margin_db
        The cable margin to keep; a path that works without keeping it gets a warning.

    Returns
    -------
    list[Problem]
        The problems, ONT by ONT, then the ODN's own.
    """
    g = odn.graph if isinstance(odn, Odn) else odn
    if root is None:
        root = odn.olt if isinstance(odn, Odn) else "olt"
    cls = path_class(pon_class)
    src = cls.source
    budgets = ont_budgets(g, root, pon_class=pon_class, min_fiber_db_per_km=min_fiber_db_per_km,
                          connectors_per_splitter=connectors_per_splitter,
                          end_connectors=end_connectors, splices_per_run=splices_per_run,
                          margin_db=margin_db, write=False)  # fmt: skip
    out: list[Problem] = []
    low, high = cls.range_db
    for node, b in budgets.items():
        ont = _ref(node)
        if not within(b.max_loss_db, high):
            out.append(Problem("loss", f"{ont}: the path can lose {fmt(b.max_loss_db, 'db')}, "
                               f"over the class maximum of {high:g} dB.", (ont,),
                               source=src))  # fmt: skip
        if not at_least(b.min_loss_db, low):
            out.append(Problem("attenuator", f"{ont}: the path can lose as little as "
                               f"{fmt(b.min_loss_db, 'db')}, under the class minimum of {low:g} "
                               "dB: add an attenuator.", (ont,), source=src))  # fmt: skip
        if at_least(b.spare_db, 0.0) and not at_least(b.spare_db, margin_db):
            out.append(Problem("margin", f"{ont}: the path works with {fmt(b.spare_db, 'db')} to "
                               f"spare, less than the {margin_db:g} dB margin to keep.", (ont,),
                               severity="warning", source=src))  # fmt: skip
        for link in (b.downstream, b.upstream):
            receiver = "ONU" if link.direction == "downstream" else "OLT"
            where = f"{ont}, {link.direction} at {link.wavelength_nm} nm"
            if not at_least(link.sensitivity_margin_db, 0.0):
                out.append(Problem("sensitivity", f"{where}: the {receiver} may see "
                                   f"{fmt(link.rx_min_dbm, 'dbm')}, "
                                   f"{fmt(-link.sensitivity_margin_db, 'db')} short of its "
                                   "sensitivity with the path penalty.", (ont,),
                                   source=src))  # fmt: skip
            if not at_least(link.overload_headroom_db, 0.0):
                out.append(Problem("overload", f"{where}: the {receiver} may see "
                                   f"{fmt(link.rx_max_dbm, 'dbm')}, "
                                   f"{fmt(-link.overload_headroom_db, 'db')} over its overload.",
                                   (ont,), source=src))  # fmt: skip

    reach = port_reach(g, root, pon_class=pon_class, differential=differential,
                       connectors_per_splitter=connectors_per_splitter,
                       end_connectors=end_connectors, splices_per_run=splices_per_run,
                       write=False)  # fmt: skip
    for o in reach.onts.values():
        if not o.passes:
            out.append(Problem("reach", f"{o.ont} at {o.fiber_km:g} km is {-o.spare_km:.2f} "
                               f"km past its {o.limit}.", (_ref(o.ont),),
                               source=src))  # fmt: skip
    olt = _ref(root)
    if reach.onts and (reach.category is None
                       or not within(reach.differential_km, reach.category.max_km)):  # fmt: skip
        out.append(Problem("differential", reach.problems[0], (olt,), source=src))

    orl = odn_return_loss(g, root, pon_class=pon_class, rl_grade=rl_grade,
                          connectors_per_splitter=connectors_per_splitter,
                          end_connectors=end_connectors, backscatter_db=backscatter_db,
                          write=False)  # fmt: skip
    floor = orl.min_orl_db
    if not at_least(orl.from_olt_db, floor):
        out.append(Problem("orl", f"From {olt} the ODN returns {fmt(orl.from_olt_db, 'db')}, "
                           f"under the class minimum of {floor:g} dB.", (olt,),
                           source=src))  # fmt: skip
    for n, rl in orl.from_onu_db.items():
        if not at_least(rl, floor):
            out.append(Problem("orl", f"From {n} the ODN returns {fmt(rl, 'db')}, under the "
                               f"class minimum of {floor:g} dB.", (_ref(n),),
                               source=src))  # fmt: skip

    for name in _bare_splitters(g, root):
        out.append(Problem("unused", f"Splitter {name} has no ONT below it.", (_ref(name),),
                           severity="warning"))  # fmt: skip

    if services:
        plan = wavelength_plan(services)
        for a, z in plan.clashes:
            out.append(Problem("wavelengths", f"{a.slug} ({a.low_nm:g} to {a.high_nm:g} "
                               f"nm) overlaps {z.slug} ({z.low_nm:g} to {z.high_nm:g} nm).",
                               (olt,), source=a.source))  # fmt: skip
        if len(plan.services) > 1 and not plan.elements:
            out.append(Problem("wavelengths", "No example coexistence element has a port for "
                               "every service; give the multiplexer's data sheet.", (olt,),
                               severity="warning"))  # fmt: skip
    return out


def _ref(node: Hashable) -> int | str:
    return node if isinstance(node, int | str) else str(node)


def _bare_splitters(g: Graph, root: Hashable) -> list[Hashable]:
    """The splitters reached from ``root`` with no ONT anywhere below them."""
    nbrs = g.neighbors()
    parent: dict[Hashable, Hashable | None] = {root: None}
    order = [root]
    for n in order:
        for m in sorted(nbrs[n], key=str):
            if m not in parent:
                parent[m] = n
                order.append(m)
    feeds: set[Hashable] = set()
    for n in reversed(order):
        if g.nodes[n].get("role") == "ont" or n in feeds:
            up = parent[n]
            if up is not None:
                feeds.add(up)
    return [n for n in order if g.nodes[n].get("role") == "splitter" and n not in feeds]


__all__ = ["KINDS", "Problem", "check"]
