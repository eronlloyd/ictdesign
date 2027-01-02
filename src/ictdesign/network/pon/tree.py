"""A PON split plan as a graph, and the loss to every ONT.

``gpon`` builds the tree from the OLT port through splitter stages to the ONTs, with the fiber
length of each run on its edge, as a ``draw.graph.Graph`` (``to_networkx()`` hands it to
networkx). ``ont_losses`` walks every path from the OLT and works out its link attenuation with
``optical.budget`` (fiber, splices, connectors, the splitters on the path and the cable
margin), against the attenuation range of a PON class, so each ONT can be drawn and listed with
its loss and margin. The losses are written back on the ONT nodes (``loss_db``, ``margin_db``,
``passes``), ready for ``draw.graph.topology``.

>>> plan = gpon([8, 4], feeder_m=2000, distribution_m=[400], drop_m=60)
>>> len([n for n, a in plan.nodes.items() if a["role"] == "ont"])
32
>>> losses = ont_losses(plan)
>>> round(losses["ont-1"].loss.nominal_db, 2), losses["ont-1"].passes
(22.34, True)
>>> xgs = ont_losses(plan, pon_class="xgs-pon-n1-up", write=False)
>>> round(xgs["ont-1"].loss.nominal_db, 2), round(xgs["ont-1"].margin_db, 2)
(22.76, 6.24)
"""

import itertools
from collections.abc import Hashable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ...draw.graph import Graph
from ...optical.budget import (
    DEFAULT_MARGIN_DB,
    POWER_PRESETS,
    SPLITTERS,
    LossInput,
    LossResult,
    OpticalError,
    calculate_loss,
)
from ...optical.components import ComponentError, pon_splitter
from ...precision import at_least, within
from .classes import PonError

PON_CLASSES = {k: v for k, v in POWER_PRESETS.items() if v.attenuation_range_db}


def gpon(splits: Sequence[int], feeder_m: float, *, distribution_m: Sequence[float] = (),
         drop_m: float = 50.0, olt: str = "olt", ont_prefix: str = "ont") -> Graph:  # fmt: skip
    """A split plan as a tree: ``splits`` are the splitter ratios from the OLT out (``[8, 4]``
    is a 1:8 then a 1:4 in each of its legs, 32 ONTs); ``feeder_m`` runs from the OLT to the
    first splitter, ``distribution_m`` from each stage to the next (one length per gap), and
    ``drop_m`` from the last splitter to each ONT. Node attributes: ``role`` (``olt``,
    ``splitter``, ``ont``), ``tier``, and ``split`` on splitters; edge attribute ``length_m``.

    Parameters
    ----------
    splits
        The splitter ratios from the OLT out.
    feeder_m
        The length from the OLT to the first splitter.
    distribution_m
        The length from each stage to the next, one per gap.
    drop_m
        The length from the last splitter to each ONT.
    olt
        The OLT node's name.
    ont_prefix
        The prefix of the ONT nodes' names.

    Returns
    -------
    Graph
        The tree.
    """
    for ratio in splits:
        if f"1x{ratio}" not in SPLITTERS:
            raise PonError(f"1:{ratio} is not a supported splitter ratio.")
    total = 1
    for ratio in splits:
        total *= ratio
    if total > 128:
        raise PonError(f"A 1:{total} split is more than a GPON port serves (1:128).")
    if len(distribution_m) not in (0, max(len(splits) - 1, 0)):
        raise PonError("Give one distribution length per gap between splitter stages.")
    gaps = list(distribution_m) or [0.0] * max(len(splits) - 1, 0)

    g = Graph()
    g.add_node(olt, role="olt", tier=0, label=olt.upper())
    # The first stage hangs off the OLT port; each later stage puts a splitter on every output
    # of each splitter before it; the ONTs take the last stage's outputs.
    level: list[tuple[Hashable, int]] = [(olt, 1)]  # (node, outputs)
    for stage, ratio in enumerate(splits):
        length = feeder_m if stage == 0 else gaps[stage - 1]
        nxt: list[tuple[Hashable, int]] = []
        for parent, outputs in level:
            for _ in range(outputs):
                name = f"s{stage + 1}-{len(nxt) + 1}"
                g.add_node(name, role="splitter", tier=stage + 1, split=f"1:{ratio}",
                           label=f"1:{ratio}")  # fmt: skip
                g.add_edge(parent, name, length_m=length)
                nxt.append((name, ratio))
        level = nxt
    count = 0
    for parent, outputs in level:
        for _ in range(outputs):
            count += 1
            name = f"{ont_prefix}-{count}"
            g.add_node(name, role="ont", tier=len(splits) + 1, label=f"ONT {count}")
            g.add_edge(parent, name, length_m=drop_m)
    return g


@dataclass(frozen=True, slots=True)
class OntLoss:
    """The path from the OLT to one ONT, its loss, and the class's range."""

    ont: Hashable
    path: tuple[Hashable, ...]
    loss: LossResult
    range_db: tuple[float, float]  # the class's attenuation range

    @property
    def margin_db(self) -> float:
        """What the path's own loss leaves of the class maximum (negative: over)."""
        return self.range_db[1] - self.loss.nominal_db

    @property
    def passes(self) -> bool:
        """Whether the path's own loss is within the class's range."""
        low, high = self.range_db
        return at_least(self.loss.nominal_db, low) and within(self.loss.nominal_db, high)

    @property
    def keeps_margin(self) -> bool:
        """Whether the path passes and still has the cable margin to spare."""
        return self.passes and at_least(self.margin_db, self.loss.margin_db)


def ont_losses(g: Graph, root: Hashable = "olt", *, pon_class: str = "gpon-b-plus",
               wavelength_nm: int | None = None, connectors_per_splitter: int = 2,
               end_connectors: int = 2, splices_per_run: int = 2,
               margin_db: float = DEFAULT_MARGIN_DB,
               write: bool = True) -> dict[Hashable, OntLoss]:  # fmt: skip
    """The loss from ``root`` to every ONT (``role == "ont"``): fiber over the path's ``length_m``,
    ``splices_per_run`` on each run (or the leg's own ``splices``), a connector pair at each end,
    ``connectors_per_splitter`` at each splitter and a leg's own ``connectors``, the splitters'
    insertion loss (the most ITU-T G.671 clause 6.6 allows a ``split`` of ``"1:n"`` or ``"2:n"`` at
    the wavelength, for the node's ``reach``, or its own ``insertion_loss_db``: a tap or an
    unbalanced splitter, which G.671 sets no values for, needs one); checked against the
    attenuation range of ``pon_class`` (``gpon-b-plus``, ``gpon-c-plus``, ``xgs-pon-n1`` …; ``-up``
    for the upstream), at ``wavelength_nm`` (the class's own by default: 1490 nm for GPON
    downstream, 1577 nm for XGS-PON, 1270 nm for its upstream). With ``write`` the results go on
    the ONT nodes as ``loss_db``, ``margin_db`` and ``passes``.

    Parameters
    ----------
    g
        The tree.
    root
        The OLT node.
    pon_class
        The optical path loss class.
    wavelength_nm
        The wavelength; the class's own by default.
    connectors_per_splitter
        The connectors at each splitter.
    end_connectors
        The connectors at the two ends.
    splices_per_run
        The splices on each run (a leg's own ``splices``, from ``Odn``, wins).
    margin_db
        The cable margin to keep, which ``OntLoss.keeps_margin`` reports; it isn't counted as
        loss.
    write
        Whether to write the results on the ONT nodes.

    Returns
    -------
    dict[Hashable, OntLoss]
        Each ONT's loss, by node.
    """
    if pon_class not in PON_CLASSES:
        raise PonError(f"Unknown PON class “{pon_class}” (use {', '.join(PON_CLASSES)}).")
    # PON_CLASSES keeps the presets with a range, so there is always one.
    low, high = PON_CLASSES[pon_class].attenuation_range_db or (0.0, 0.0)
    if wavelength_nm is None:
        wavelength_nm = PON_CLASSES[pon_class].wavelength_nm or 1490
    out = {}
    for n, (path, meters) in _paths(g, root).items():
        loss = _path_loss(g, path, meters, wavelength_nm,
                          connectors_per_splitter=connectors_per_splitter,
                          end_connectors=end_connectors, splices_per_run=splices_per_run,
                          margin_db=margin_db, budget_db=high)  # fmt: skip
        out[n] = OntLoss(n, path, loss, (low, high))
        if write:
            g.nodes[n].update(loss_db=round(loss.nominal_db, 2),
                              margin_db=round(out[n].margin_db, 2),
                              passes=out[n].passes)  # fmt: skip
    return out


def _paths(g: Graph, root: Hashable) -> dict[Hashable, tuple[tuple[Hashable, ...], float]]:
    """Each ONT reachable from ``root``: its path from ``root`` and the path's ``length_m``."""
    nbrs = g.neighbors()
    length = {}
    for e in g.edges:
        length[e.u, e.v] = length[e.v, e.u] = float(e.attrs.get("length_m", 0.0))
    parent: dict[Hashable, Hashable | None] = {root: None}
    order = [root]
    for n in order:
        for m in sorted(nbrs[n], key=str):
            if m not in parent:
                parent[m] = n
                order.append(m)
    out = {}
    for n, attrs in g.nodes.items():
        if attrs.get("role") != "ont" or n not in parent:
            continue
        path = [n]
        while (up := parent[path[-1]]) is not None:
            path.append(up)
        path.reverse()
        out[n] = tuple(path), sum(length[a, b] for a, b in itertools.pairwise(path))
    return out


def _path_loss(g: Graph, path, meters: float, wavelength_nm: int, *,
               connectors_per_splitter: int, end_connectors: int, splices_per_run: int,
               margin_db: float, budget_db: float) -> LossResult:  # fmt: skip
    """The most a path loses: fiber, connectors, splices and splitters."""
    losses = _splitter_losses(g, path, wavelength_nm)
    edges = _edge_map(g)
    legs = [edges[a, b] for a, b in itertools.pairwise(path)]
    try:
        return calculate_loss(LossInput(
            wavelength_nm=wavelength_nm, length_km=meters / 1000,
            connector_count=(end_connectors + connectors_per_splitter * len(losses)
                             + sum(int(x.get("connectors", 0)) for x in legs)),
            splice_count=sum(int(x.get("splices", splices_per_run)) for x in legs),
            other_loss_db=sum(losses) + sum(float(x.get("attenuation_db", 0.0)) for x in legs),
            margin_db=margin_db, budget_db=budget_db,
        ))  # fmt: skip
    except PonError:
        raise
    except OpticalError as e:
        raise PonError(str(e)) from None


def _edge_map(g: Graph) -> dict[tuple[Hashable, Hashable], Mapping[str, Any]]:
    out = {}
    for e in g.edges:
        out[e.u, e.v] = out[e.v, e.u] = e.attrs
    return out


def _hop_loss(g: Graph, splitter: Hashable, child: Hashable, wavelength_nm: float, *,
              least: bool = False, edges: dict | None = None) -> float:  # fmt: skip
    """The loss through ``splitter`` on the way to ``child``: the loss of the output port the
    edge to ``child`` names, for an unbalanced splitter or tap (``port_loss_db``, or
    ``port_min_loss_db`` with ``least``), else the splitter's loss per path."""
    attrs = g.nodes[splitter]
    ports = attrs.get("port_loss_db")
    if ports is None:
        return _splitter_loss(attrs, wavelength_nm, least=least)
    port = (edges if edges is not None else _edge_map(g))[splitter, child].get("port")
    if port is None or not 0 <= int(port) < len(ports):
        raise PonError(f"The edge from {splitter} to {child} names no port of its unbalanced "
                       f"splitter (0 to {len(ports) - 1}).")  # fmt: skip
    if least and "port_min_loss_db" in attrs:
        ports = attrs["port_min_loss_db"]
    return float(ports[int(port)])


def _attenuation(g: Graph, path) -> float:
    """The fixed attenuators on the legs of ``path`` (``Odn``'s ``attenuation_db``), dB."""
    edges = _edge_map(g)
    return sum(float(edges[a, b].get("attenuation_db", 0.0)) for a, b in itertools.pairwise(path))


def _splitter_losses(g: Graph, path, wavelength_nm: float, *, least: bool = False) -> list[float]:
    """The loss through each splitter on ``path``, in order from the root."""
    edges = _edge_map(g)
    return [_hop_loss(g, a, b, wavelength_nm, least=least, edges=edges)
            for a, b in itertools.pairwise(path)
            if g.nodes[a].get("role") == "splitter"]  # fmt: skip


def _splitter_loss(attrs, wavelength_nm: float, *, least: bool = False) -> float:
    """A splitter's loss per path: its ``insertion_loss_db``, else the most G.671 clause 6.6
    lets a ``split`` of ``"1:n"`` or ``"2:n"`` lose at ``wavelength_nm``, for its ``reach``
    (``normal`` unless set). With ``least``, the least it may lose: its
    ``min_insertion_loss_db``, else its ``insertion_loss_db``, else the G.671 minimum."""
    if least and "min_insertion_loss_db" in attrs:
        return float(attrs["min_insertion_loss_db"])
    if "insertion_loss_db" in attrs:
        return float(attrs["insertion_loss_db"])
    split = str(attrs.get("split", ""))
    try:
        inputs, outputs = (int(x) for x in split.split(":"))
        limits = pon_splitter(outputs, inputs=inputs)
        return limits.il_db(wavelength_nm, reach=attrs.get("reach", "normal"))[0 if least else 1]
    except ComponentError as e:
        raise PonError(f"Splitter {split!r}: {e} Set insertion_loss_db.") from None
    except ValueError:
        raise PonError(f"Splitter {split!r} is not a ratio such as 1:32; set "
                           "insertion_loss_db.") from None  # fmt: skip


__all__ = ["PON_CLASSES", "OntLoss", "gpon", "ont_losses"]
