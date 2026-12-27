"""Testing an installed PON: the OTDR events to expect through its splitters, the loss limit
a power meter may read at each ONT, and the acceptance of those readings.

* **Expected OTDR events** (``otdr_events``): along one ONT's path, from the ONT end or the
  OLT end, each connection, splitter and the far end, with the step it should show. From the
  ONT end a splitter shows its one-way loss, as any event does. From the OLT end the
  backscatter of every lit output comes back together, so a balanced 1:n splitter shows its
  loss less 5·log10(n), about half of it, and every event past it is seen in the sum of the
  branches, not on its own. Events closer together than the OTDR's ``dead_zone_m`` read as
  one.
* **Power meter limits** (``power_meter_limits``): the most a light source and power meter
  may read from the OLT port to each ONT at 1270, 1310, 1490, 1550 and 1577 nm: the path's
  designed loss without the cable margin, as ``ont_budgets`` counts it.
* **Acceptance** (``acceptance``): each reading against its limit, as the library's
  ``Problem`` type. IEC 61280-4-3 sets the methods for installed PONs; it is cited, not
  quoted, and its clauses need validation against a copy.

>>> from ictdesign.network.pon import cascaded
>>> from ictdesign.network.pon.testing import acceptance, otdr_events, power_meter_limits
>>> odn = cascaded([4, 8], 2000, distribution_m=[800], drop_m=50)
>>> trace = otdr_events(odn, "ont-1", side="ont", wavelength_nm=1310)
>>> [(e.position_m, e.kind, e.loss_db) for e in trace.events]
[(0.0, 'launch', 0.0), (50.0, 'splitter', 11.6), (850.0, 'splitter', 8.4), (2850.0, 'end', 0.0)]

From the ONT end each splitter shows its loss and the connections at it (the 1:8 is 10.6 dB at
1310 nm, plus 1 dB). From the OLT end the same 1:8 shows 5·log10(8) = 4.5 dB less, and the
trace past it sums the backscatter of all 32 branches:

>>> trace = otdr_events(odn, "ont-1", side="olt", wavelength_nm=1310)
>>> for e in trace.events:
...     print(e.position_m, e.kind, e.loss_db, e.branches)
0.0 launch 0.0 1
2000.0 splitter 5.39 1
2800.0 splitter 7.08 4
2850.0 end 0.0 32
>>> limits = power_meter_limits(odn)
>>> limits["ont-1"][1310], limits["ont-1"][1577]
(22.74, 22.45)
>>> [p.kind for p in acceptance(odn, {"ont-1": {1310: 22.5, 1577: 23.4}})]
['loss', 'missing']
"""

import itertools
import math
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ...draw.graph import Graph
from ...optical.budget import WAVELENGTHS
from ...optical.components import PLANNING_CONNECTION_DB
from ...precision import within
from ...problems import Problem as BaseProblem
from .classes import PonError
from .odn import Odn
from .tree import _edge_map, _hop_loss, _path_loss, _paths

POWER_METER_NM = (1270, 1310, 1490, 1550, 1577)
OTDR_NM = (1310, 1550, 1625)
SOURCE = "IEC 61280-4-3 (installed PON loss and return loss); cited, clauses need validation"


class Problem(BaseProblem):
    """Something an acceptance found: its ``kind`` (``loss``, ``missing``, ``unknown``), a
    ``message`` and the ONT it concerns."""


@dataclass(frozen=True, slots=True)
class OtdrEvent:
    """An event an OTDR trace should show: its distance from the OTDR, the node it is, its
    ``kind`` (``launch``, ``connection``, ``splitter``, ``end``), the step it should show, the
    number of branches whose backscatter the trace sums there, and the event it reads as one
    with inside the dead zone (``merged_with``)."""

    position_m: float
    node: Hashable
    kind: str
    loss_db: float
    branches: int = 1
    merged_with: Hashable | None = None


@dataclass(frozen=True, slots=True)
class OtdrPlan:
    """The events one ONT's path should show from ``side`` at ``wavelength_nm``, and the
    one-way loss the OTDR must see through to reach the far end."""

    ont: Hashable
    side: str
    wavelength_nm: int
    events: tuple[OtdrEvent, ...]
    total_db: float


def _graph(odn: Odn | Graph) -> tuple[Graph, Hashable]:
    if isinstance(odn, Odn):
        return odn.graph, odn.olt
    return odn, "olt"


def _r(x: float) -> float:
    return round(x, 2) + 0.0


def _lit(g: Graph, splitter: Hashable, parent: Hashable) -> list[Hashable]:
    return sorted((n for n in g.neighbors()[splitter] if n != parent), key=str)


def otdr_events(odn: Odn | Graph, ont: Hashable, *, side: str = "ont",
                wavelength_nm: int = 1310, root: Hashable | None = None,
                connectors_per_splitter: int = 2,
                dead_zone_m: float = 0.0) -> OtdrPlan:  # fmt: skip
    """The events an OTDR should show on the path to ``ont``, shot from the ``ont`` end or
    the ``olt`` end at ``wavelength_nm`` (1310, 1550 or 1625).

    Parameters
    ----------
    odn
        The ODN, or its graph.
    ont
        The ONT whose path is traced.
    side
        ``ont`` or ``olt``: where the OTDR is.
    wavelength_nm
        The OTDR's wavelength.
    root
        The OLT node; by default the ODN's.
    connectors_per_splitter
        Connections at each splitter, each at the planning loss.
    dead_zone_m
        The OTDR's event dead zone: events closer than this read as one.

    Returns
    -------
    OtdrPlan
        The events, from the OTDR outward.

    Raises
    ------
    PonError
        An unknown side, wavelength or ONT.
    """
    g, olt = _graph(odn)
    root = olt if root is None else root
    if side not in ("ont", "olt"):
        raise PonError(f"“{side}” is not a side (use ont or olt).")
    if wavelength_nm not in OTDR_NM:
        raise PonError(f"{wavelength_nm} nm is not an OTDR wavelength here (use "
                       f"{', '.join(map(str, OTDR_NM))}).")  # fmt: skip
    if dead_zone_m < 0:
        raise PonError("A dead zone is not negative.")
    paths = _paths(g, root)
    if ont not in paths:
        raise PonError(f"{ont!r} is not an ONT on the port at {root!r}.")
    path, _ = paths[ont]
    edges = _edge_map(g)
    coef = WAVELENGTHS[wavelength_nm][1]
    conn = connectors_per_splitter * PLANNING_CONNECTION_DB
    # Distance from the OLT to each node on the path.
    at = {path[0]: 0.0}
    for a, b in itertools.pairwise(path):
        at[b] = at[a] + float(edges[a, b].get("length_m", 0.0))
    length = at[path[-1]]

    raw: list[tuple[float, Hashable, str, float, int]] = []
    fiber_db = length / 1000 * coef
    total = fiber_db
    if side == "ont":
        raw.append((0.0, ont, "launch", 0.0, 1))
        for i in range(len(path) - 2, 0, -1):
            n = path[i]
            if g.nodes[n].get("role") != "splitter":
                continue
            step = _hop_loss(g, n, path[i + 1], wavelength_nm, edges=edges) + conn
            total += step
            raw.append((length - at[n], n, "splitter", step, 1))
        raw.append((length, path[0], "end", 0.0, 1))
    else:
        raw.append((0.0, path[0], "launch", 0.0, 1))
        branches = 1
        for i in range(1, len(path) - 1):
            n = path[i]
            if g.nodes[n].get("role") != "splitter":
                continue
            lit = _lit(g, n, path[i - 1])
            returned = sum(10 ** (-2 * _hop_loss(g, n, c, wavelength_nm, edges=edges) / 10)
                           for c in lit)  # fmt: skip
            step = -5 * math.log10(returned) + conn if returned else math.inf
            total += _hop_loss(g, n, path[i + 1], wavelength_nm, edges=edges) + conn
            raw.append((at[n], n, "splitter", step, branches))
            branches *= max(1, len(lit))
        raw.append((length, ont, "end", 0.0, branches))
    events: list[OtdrEvent] = []
    for pos, node, kind, step, n in raw:
        merged = None
        if events and pos - events[-1].position_m < dead_zone_m:
            merged = events[-1].merged_with or events[-1].node
        events.append(OtdrEvent(_r(pos), node, kind, _r(step), n, merged))
    return OtdrPlan(ont, side, wavelength_nm, tuple(events), _r(total))


def power_meter_limits(odn: Odn | Graph, root: Hashable | None = None, *,
                       wavelengths: Sequence[int] = POWER_METER_NM,
                       connectors_per_splitter: int = 2, end_connectors: int = 2,
                       splices_per_run: int = 2) -> dict[Hashable, dict[int, float]]:  # fmt: skip
    """The most a light source and power meter may read from the OLT port to each ONT at each
    of ``wavelengths``: fiber, connections, splices and each splitter at its G.671 maximum,
    without the cable margin.

    Parameters
    ----------
    odn
        The ODN, or its graph.
    root
        The OLT node; by default the ODN's.
    wavelengths
        The wavelengths to test at.
    connectors_per_splitter
        Connections at each splitter.
    end_connectors
        Connections at the two ends of each path.
    splices_per_run
        Splices in each run.

    Returns
    -------
    dict[Hashable, dict[int, float]]
        The limit, dB, by ONT and wavelength.
    """
    g, olt = _graph(odn)
    root = olt if root is None else root
    for nm in wavelengths:
        if nm not in WAVELENGTHS:
            raise PonError(f"{nm} nm is not a supported wavelength (use "
                           f"{', '.join(map(str, WAVELENGTHS))}).")  # fmt: skip
    out: dict[Hashable, dict[int, float]] = {}
    for ont, (path, meters) in _paths(g, root).items():
        out[ont] = {nm: _r(_path_loss(g, path, meters, nm,
                                      connectors_per_splitter=connectors_per_splitter,
                                      end_connectors=end_connectors,
                                      splices_per_run=splices_per_run, margin_db=0.0,
                                      budget_db=100.0).total_db)
                    for nm in wavelengths}  # fmt: skip
    return out


def acceptance(
    odn: Odn | Graph,
    readings: Mapping[Hashable, Mapping[int, float]],
    root: Hashable | None = None,
    **options: Any,
) -> list[Problem]:
    """Each power meter reading (dB of loss, by ONT and wavelength) against its limit from
    ``power_meter_limits``: a reading over it (``loss``), an ONT of the port with no reading
    (``missing``, a warning) and a reading for no ONT of the port (``unknown``).

    Parameters
    ----------
    odn
        The ODN, or its graph.
    readings
        The measured loss, dB, by ONT and wavelength.
    root
        The OLT node; by default the ODN's.
    **options
        ``connectors_per_splitter``, ``end_connectors``, ``splices_per_run``.

    Returns
    -------
    list[Problem]
        The problems.
    """
    nms = sorted({int(nm) for r in readings.values() for nm in r}) or list(POWER_METER_NM)
    limits = power_meter_limits(odn, root, wavelengths=nms, **options)
    out: list[Problem] = []
    for ont, by_nm in readings.items():
        ref = (str(ont),)
        if ont not in limits:
            out.append(Problem("unknown", f"{ont} is not an ONT of this port.", ref,
                               source=SOURCE))  # fmt: skip
            continue
        for nm, measured in sorted(by_nm.items()):
            limit = limits[ont][int(nm)]
            if not within(measured, limit):
                out.append(Problem("loss", f"{ont} at {nm} nm reads {measured:g} dB, over its "
                                   f"limit of {limit:g} dB.", ref, source=SOURCE))  # fmt: skip
    missing = [o for o in limits if o not in readings]
    if missing:
        out.append(Problem("missing", f"{len(missing)} ONT(s) have no reading: "
                           f"{', '.join(map(str, missing[:5]))}"
                           f"{' …' if len(missing) > 5 else ''}.",
                           tuple(map(str, missing)), severity="warning",
                           source=SOURCE))  # fmt: skip
    return out


__all__ = [
    "OTDR_NM",
    "POWER_METER_NM",
    "OtdrEvent",
    "OtdrPlan",
    "Problem",
    "acceptance",
    "otdr_events",
    "power_meter_limits",
]
