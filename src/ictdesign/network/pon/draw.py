"""Drawings of a PON: the split plan with the loss at every stage, and the budget charts.

``split_plan`` draws one OLT port's tree left to right: each leg with its length, each
splitter with its ratio and the most the path has lost at its outputs, each ONT with its
most loss, and the worst ONT (the one that loses most) marked. ``budget_charts`` charts every
ONT's loss against the class's attenuation range, and the power each receiver sees against
its sensitivity and overload, downstream and upstream; ``budget_drawing`` sets the three on
one drawing.

At the first splitter of that tree, 2 km out, the path has lost 0.6 dB of fiber at 1490 nm,
three connectors (1.5 dB), two splices (0.2 dB) and the 1:4 splitter's G.671 maximum (7.4 dB);
each ONT adds the rest of the path and the 3 dB cable margin.

The losses are those of ``ont_budgets``: fiber at the class's wavelength, connectors and
splices at their planning loss and each splitter at the most ITU-T G.671 lets it lose. The
cable margin counts once, at the ONT, so a splitter's figure is the loss without it.

>>> from ictdesign.network.pon import cascaded
>>> from ictdesign.network.pon.draw import budget_charts, split_plan, stage_losses
>>> odn = cascaded([4, 8], 2000, distribution_m=[800], drop_m=50)
>>> losses = stage_losses(odn, pon_class="gpon-b-plus")
>>> losses["s1-1"], losses["s2-1"], losses["ont-1"]
(9.7, 21.74, 25.45)
>>> d = split_plan(odn, pon_class="gpon-b-plus")
>>> d.title
'Split plan, GPON class B+: worst ONT ont-1, 25.4 dB'
>>> for c in budget_charts(odn, pon_class="gpon-b-plus"):
...     print(c.title)
Loss per ONT against GPON class B+
Downstream at 1490 nm, at the ONU
Upstream at 1310 nm, at the OLT
"""

import itertools
import re
from collections.abc import Hashable

from ...draw import Drawing
from ...draw.chart import Axis, LineChart, Series
from ...draw.drawing import Style
from ...draw.graph import Graph, topology
from ...optical.budget import DEFAULT_MARGIN_DB, POWER_PRESETS, LossInput, calculate_loss
from ...precision import fmt
from .budget import OntBudget, ont_budgets
from .classes import Direction, PathClass, path_class
from .odn import Odn
from .tree import _paths, _splitter_losses

WORST = "#c92a2a"
WINDOW = "#868e96"


def _graph(odn: Odn | Graph) -> tuple[Graph, Hashable]:
    if isinstance(odn, Odn):
        return odn.graph, odn.olt
    return odn, "olt"


def _natural(n: Hashable) -> tuple:
    """Sort key that puts ont-2 before ont-10."""
    return tuple((0, int(p), "") if p.isdigit() else (1, 0, p)
                 for p in re.split(r"(\d+)", str(n)) if p)  # fmt: skip


def _full(cls: PathClass) -> str:
    """``GPON class B+``."""
    return f"{cls.system.name} class {cls.name}"


def stage_losses(odn: Odn | Graph, root: Hashable | None = None, *,
                 pon_class: str = "gpon-b-plus", direction: Direction = "downstream",
                 connectors_per_splitter: int = 2, end_connectors: int = 2,
                 splices_per_run: int = 2,
                 margin_db: float = DEFAULT_MARGIN_DB) -> dict[Hashable, float]:  # fmt: skip
    """The most the path from the OLT has lost at each splitter's outputs and at each ONT, at
    ``direction``'s wavelength of ``pon_class``. Splitters leave out the cable margin; ONTs
    count it, as ``ont_budgets`` does.

    Parameters
    ----------
    odn
        The ODN, or its graph.
    root
        The OLT node; by default the ODN's.
    pon_class
        The path loss class of ``data/pon.toml``.
    direction
        ``downstream`` or ``upstream``.
    connectors_per_splitter
        Connectors at each splitter.
    end_connectors
        Connectors at the two ends of each path.
    splices_per_run
        Splices in each run.
    margin_db
        The cable margin, counted at the ONTs.

    Returns
    -------
    dict[Hashable, float]
        The loss, dB, by node.
    """
    g, olt = _graph(odn)
    root = olt if root is None else root
    cls = path_class(pon_class)
    slug = cls.slug if direction == "downstream" else f"{cls.slug}-up"
    cls.link(direction)  # refuses an unknown direction
    nm = POWER_PRESETS[slug].wavelength_nm or 1490
    budgets = ont_budgets(g, root, pon_class=pon_class,
                          connectors_per_splitter=connectors_per_splitter,
                          end_connectors=end_connectors, splices_per_run=splices_per_run,
                          margin_db=margin_db, write=False)  # fmt: skip
    out: dict[Hashable, float] = {}
    for ont, (path, _) in _paths(g, root).items():
        for i, n in enumerate(path[1:-1], start=1):
            if n in out or g.nodes[n].get("role") != "splitter":
                continue
            through = path[: i + 2]  # to the next node, so the splitter's own output counts
            splitters = _splitter_losses(g, through, nm)
            loss = calculate_loss(LossInput(
                wavelength_nm=nm, length_km=_length(g, path[: i + 1]) / 1000,
                connector_count=end_connectors // 2 + connectors_per_splitter * len(splitters),
                splice_count=splices_per_run * i, other_loss_db=sum(splitters), margin_db=0.0,
            ))  # fmt: skip
            out[n] = round(loss.total_db, 2)
        out[ont] = round(budgets[ont].link(direction).max_loss_db, 2)
    return out


def _length(g: Graph, path) -> float:
    edges = {}
    for e in g.edges:
        edges[e.u, e.v] = edges[e.v, e.u] = float(e.attrs.get("length_m", 0.0))
    return sum(edges[a, b] for a, b in itertools.pairwise(path))


def split_plan(odn: Odn | Graph, root: Hashable | None = None, *,
               pon_class: str = "gpon-b-plus", direction: Direction = "downstream",
               **options) -> Drawing:  # fmt: skip
    """The split plan of one OLT port, left to right: each leg's length, each splitter's
    ratio (or tap ratios) and site with the most loss at its outputs, each ONT's most loss,
    and the worst ONT in red. ``options`` are those of ``stage_losses``.

    Parameters
    ----------
    odn
        The ODN, or its graph.
    root
        The OLT node; by default the ODN's.
    pon_class
        The path loss class of ``data/pon.toml``.
    direction
        The direction whose wavelength the losses are at.
    **options
        ``connectors_per_splitter``, ``end_connectors``, ``splices_per_run``, ``margin_db``.

    Returns
    -------
    Drawing
        The split plan, in millimeters.
    """
    g, olt = _graph(odn)
    root = olt if root is None else root
    cls = path_class(pon_class)
    losses = stage_losses(g, root, pon_class=pon_class, direction=direction, **options)
    onts = [n for n in losses if g.nodes[n].get("role") == "ont"]
    lengths = {e.v if g.nodes[e.u].get("role") != "ont" else e.u: float(e.attrs.get("length_m", 0))
               for e in g.edges}  # fmt: skip
    # Losses are shown to 0.01 dB; of ONTs that tie there, the longest leg loses most.
    worst = min(onts, key=lambda n: (-losses[n], -lengths.get(n, 0.0), _natural(n)), default=None)

    def node_label(n, a) -> str:
        role = a.get("role")
        if role == "olt":
            return str(a.get("label") or n)
        name = str(a.get("label") or n)
        site = a.get("site") or ""
        head = f"{name} {site}".strip() if role == "splitter" else name
        meters = f"{lengths.get(n, 0):g} m"
        return (
            f"{head} · {meters} · {fmt(losses[n], 'loss_db', places=1)}"
            if n in losses
            else f"{head} · {meters}"
        )

    def node_style(n, a) -> str | None:
        if n == worst:
            return "worst ONT"
        return {"olt": "OLT", "splitter": "splitter", "ont": "ONT"}.get(a.get("role", ""))

    styles = {
        "node-worst-ont": Style(fill=WORST, stroke=WORST, width=0.35),
        "node-olt": Style(fill="#343a40", stroke="#343a40", width=0.35),
        "node-splitter": Style(fill="#d0ebff", stroke="#1971c2", width=0.35),
        "node-ont": Style(fill="#f4f3ef", stroke="#52514e", width=0.35),
    }
    title = f"Split plan, {_full(cls)}"
    if worst is not None:
        title += f": worst ONT {worst}, {fmt(losses[worst], 'loss_db', places=1)}"
    return topology(g, layout="tree", root=root, direction="right", node_size=(56.0, 7.0),
                    gap=(3.0, 14.0), node_label=node_label, node_style=node_style,
                    styles=styles, title=title)  # fmt: skip


def budget_charts(odn: Odn | Graph, root: Hashable | None = None, *,
                  pon_class: str = "gpon-b-plus", min_fiber_db_per_km: float = 0.0,
                  **options) -> tuple[LineChart, LineChart, LineChart]:  # fmt: skip
    """Three charts over every ONT, in order of most loss: its most and least loss against
    the class's attenuation range; the lowest and highest power at the ONU downstream against
    its sensitivity with the path penalty and its overload; and the same at the OLT upstream.

    Parameters
    ----------
    odn
        The ODN, or its graph.
    root
        The OLT node; by default the ODN's.
    pon_class
        The path loss class of ``data/pon.toml``.
    min_fiber_db_per_km
        The cable's lowest attenuation coefficient, for the least loss.
    **options
        ``connectors_per_splitter``, ``end_connectors``, ``splices_per_run``, ``margin_db``.

    Returns
    -------
    tuple[LineChart, LineChart, LineChart]
        The loss chart, the downstream chart and the upstream chart.
    """
    g, olt = _graph(odn)
    root = olt if root is None else root
    cls = path_class(pon_class)
    found = ont_budgets(g, root, pon_class=pon_class, min_fiber_db_per_km=min_fiber_db_per_km,
                        write=False, **options)  # fmt: skip
    order: list[OntBudget] = sorted(found.values(),
                                    key=lambda b: (-b.max_loss_db, _natural(b.ont)))  # fmt: skip
    n = len(order)
    named = n <= 12
    x: tuple = tuple(str(b.ont) for b in order) if named else tuple(range(1, n + 1))
    axis = Axis("ONT") if named else Axis("ONT, from most loss to least", lo=1, hi=n)
    notes = () if named or not order else (
        f"1 is {order[0].ont}; {n} is {order[-1].ont}.",)  # fmt: skip
    width = 160.0
    markers = n <= 12
    low, high = cls.range_db

    def flat(v: float) -> tuple[float, ...]:
        return (v,) * n

    loss = LineChart(x, (
        Series("Most loss", tuple(b.max_loss_db for b in order), color="#1971c2"),
        Series("Least loss", tuple(b.min_loss_db for b in order), color="#2f9e44"),
        Series(f"Class maximum ({high:g} dB)", flat(high), color=WINDOW, dash=True),
        Series(f"Class minimum ({low:g} dB)", flat(low), color=WINDOW, dash=True),
    ), title=f"Loss per ONT against {_full(cls)}", y_axis=Axis("Loss (dB)"),
        x_axis=axis, markers=markers, width_mm=width, notes=notes)  # fmt: skip

    def power(direction: Direction, receiver: str) -> LineChart:
        links = [b.link(direction) for b in order]
        k = cls.link(direction)
        floor = k.sensitivity_dbm + k.penalty_db
        nm = links[0].wavelength_nm if links else ""
        return LineChart(x, (
            Series(f"Lowest at the {receiver}", tuple(lk.rx_min_dbm for lk in links),
                   color="#1971c2"),
            Series(f"Highest at the {receiver}", tuple(lk.rx_max_dbm for lk in links),
                   color="#2f9e44"),
            Series(f"{receiver} overload ({k.overload_dbm:g} dBm)", flat(k.overload_dbm),
                   color=WINDOW, dash=True),
            Series(f"{receiver} sensitivity with penalty ({floor:g} dBm)", flat(floor),
                   color=WORST, dash=True),
        ), title=f"{direction.capitalize()} at {nm} nm, at the {receiver}",
            y_axis=Axis("Mean power (dBm)"), x_axis=axis, markers=markers,
            width_mm=width, notes=notes)  # fmt: skip

    return loss, power("downstream", "ONU"), power("upstream", "OLT")


def budget_drawing(odn: Odn | Graph, root: Hashable | None = None, *,
                   pon_class: str = "gpon-b-plus", min_fiber_db_per_km: float = 0.0,
                   **options) -> Drawing:  # fmt: skip
    """The three ``budget_charts`` one under another on one drawing.

    Parameters
    ----------
    odn
        The ODN, or its graph.
    root
        The OLT node; by default the ODN's.
    pon_class
        The path loss class of ``data/pon.toml``.
    min_fiber_db_per_km
        The cable's lowest attenuation coefficient, for the least loss.
    **options
        ``connectors_per_splitter``, ``end_connectors``, ``splices_per_run``, ``margin_db``.

    Returns
    -------
    Drawing
        The charts, in millimeters.
    """
    charts = budget_charts(odn, root, pon_class=pon_class,
                           min_fiber_db_per_km=min_fiber_db_per_km, **options)  # fmt: skip
    cls = path_class(pon_class)
    layers: dict = {}
    for c in charts:
        layers |= c.layers()
    d = Drawing(title=f"Power budget per ONT, {_full(cls)}", layers=layers)
    y, gap, m = 0.0, 8.0, 4.0
    for c in charts:
        d.add(c.group(0.0, y))
        y += c.height_mm + gap
    width = max(c.width_mm for c in charts)
    d.view = (-m, -m, width + 2 * m, y - gap + 2 * m)
    return d


__all__ = ["budget_charts", "budget_drawing", "split_plan", "stage_losses"]
