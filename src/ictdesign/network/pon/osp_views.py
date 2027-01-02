"""Diagrams of a PON defined on a site (``network.pon.osp``, #768): the logical tree of each lit
OLT port, the loss ladder of an ONT's path and the fiber each run takes in each cable.

* ``pon_tree`` draws each lit OLT port as a tree from the port through its splitter stages to
  the ONTs, left to right. Each part's box names its place; each leg is labeled with the
  cables it rides, its fiber length and its splices; each ONT is colored by its downstream
  margin and shows its worst loss and margin; a splitter's unused outputs are counted.
* ``loss_ladder`` lays one ONT's path out straight: every connector, splice, fiber span
  and splitter in order, under it the running loss stepping down to the
  total, against the PON class's attenuation window.
* ``assignment_diagram`` lists, cable by cable, the fibers the PON takes, with their buffer
  tube and fiber in TIA-598 colors and the run each one carries; ``assignment_table`` gives the
  same as a sheet table.

Every diagram is drawn in mm on paper, not to scale, and carries the notice
"© <year> ictdesign.dev · CC BY 4.0" in its footer and its description.

>>> from ictdesign.cabling.osp import Placement
>>> from ictdesign.network.pon.osp import Olt, Ont, SitePon, Splitter
>>> from ictdesign.pathways.underground import DuctRoute
>>> from ictdesign.spaces.floor import rect
>>> from ictdesign.spaces.site import Site, SiteBuilding
>>> site = Site("Campus")
>>> site.buildings += [SiteBuilding("HQ", rect(-15000, -10000, 12000, 20000)),
...                    SiteBuilding("Lab", rect(240000, -10000, 12000, 20000))]
>>> site.pathways.append(DuctRoute("D-1", ((-3000, 0), (240000, 0)), a="HQ", b="Lab"))
>>> site.cables.append(Placement("F-1", "loose-tube-144", ("D-1",)))
>>> pon = SitePon([Olt("OLT-1", "HQ")], [Splitter("SP-1", "HQ", "OLT-1/1", ("F-1",))],
...               [Ont("ONT-1", "Lab", "SP-1/1", ("F-1",))])
>>> d = pon_tree(site, pon)
>>> sorted({s.layer for s in d.items} - {""})
['labels', 'legend', 'pon']
>>> [r[:3] for r in assignment_table(site, pon).rows]
[('F-1', '1', 'Blue'), ('F-1', '2', 'Blue')]
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ...draw import INK, MUTED, Drawing, Line, Polygon, Polyline, Rect, Text
from ...draw.drawing import Layer
from ...draw.shapes import Circle, Meta
from ...draw.text import text_width
from ...precision import EPS
from .classes import PonError

if TYPE_CHECKING:
    from ...draw.sheets import Table
    from ...spaces.site import Site
    from .budget import OntBudget
    from .osp import SitePon

__all__ = ["MARGIN_COLORS", "pon_tree", "loss_ladder", "assignment_table", "assignment_diagram"]

FONT_MM = 2.4
SMALL_MM = 2.0
GAP_MM = 4.0
BOX_W, BOX_H = 44.0, 9.0  # a part's box in the tree
COL_MM = 76.0  # from one tier of the tree to the next
ROW_MM = 12.0  # between leaves of the tree
_SPARE_FILL = "#e8e6e1"
_OLT_FILL = "#1d1d1b"
MARGIN_COLORS = (("3 dB or more", "#1baf7a"), ("0 to 3 dB", "#eda100"), ("under 0 dB", "#e34948"))
LIGHT = {"#1baf7a": "#dcf3ea", "#eda100": "#fcefd2", "#e34948": "#fadcdc"}
LAYERS = {
    "pon": Layer(6, label="PON"),
    "labels": Layer(7, label="Labels"),
    "legend": Layer(8, label="Legend"),
}


def _notice(year: str | None) -> str:
    from ...refsheets.layout import YEAR, notice

    return notice(year or YEAR)


def _margin_color(margin_db: float) -> str:
    if margin_db >= 3:
        return MARGIN_COLORS[0][1]
    return MARGIN_COLORS[1][1] if margin_db >= 0 else MARGIN_COLORS[2][1]


def _text(
    x: float,
    y: float,
    s: str,
    size: float = SMALL_MM,
    *,
    color: str = INK,
    anchor: str = "start",
    layer: str = "labels",
    **kw,
) -> Text:
    return Text(x, y, s, size, color=color, anchor=anchor, layer=layer, **kw)


def _ports(site: Site, pon: SitePon, port: str | None):
    from .osp import odns

    found = odns(site, pon)
    if port is not None:
        if port not in found:
            raise PonError(f"OLT port {port} lights no ODN; lit: {', '.join(found) or 'none'}.")
        found = {port: found[port]}
    return found


def pon_tree(
    site: Site,
    pon: SitePon,
    *,
    port: str | None = None,
    budgets: dict[str, OntBudget] | None = None,
    year: str | None = None,
    title: str = "",
) -> Drawing:
    """The logical tree of each lit OLT port (or only ``port``, as ``"OLT-1/2"``): the port, its
    splitter stages and its ONTs from left to right, each box with its place; each leg with the
    output it leaves, the cables it rides, its fiber length and its splices; each ONT colored by
    its downstream margin, with its worst loss and margin; and each splitter's unused outputs.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it (``network.pon.osp.SitePon``).
    port
        One OLT port to draw; all lit ports when None.
    budgets
        The ONTs' budgets, from ``osp.budgets(site, pon)`` when None.
    year
        The year of the notice; this release's when None.
    title
        The drawing's title; one naming the site when empty.

    Returns
    -------
    Drawing
        The tree, in mm on paper.

    Raises
    ------
    PonError
        A PON ``check`` finds a problem with, or a port that lights nothing.
    """
    from .classes import path_class
    from .osp import budgets as _budgets
    from .osp import runs

    trees = _ports(site, pon, port)
    b = budgets if budgets is not None else _budgets(site, pon)
    feeds = {r.name: r for r in runs(site, pon)}
    olts = {o.name: o for o in pon.olts}
    d = Drawing(
        units="mm",
        font=FONT_MM,
        stroke=0.3,
        layers=dict(LAYERS),
        title=title or f"{site.name}: PON tree",
    )
    y0 = 0.0
    onts_drawn = 0
    for root, odn in trees.items():
        g = odn.graph
        kids: dict[str, list[str]] = {}
        for e in g.edges:
            kids.setdefault(str(e.u), []).append(str(e.v))
        edge = {(str(e.u), str(e.v)): e.attrs for e in g.edges}
        for k in kids:
            kids[k].sort(key=lambda c: int(edge[k, c].get("port") or 0))
        olt = olts[root.rpartition("/")[0]]
        cls = path_class(olt.pon_class)
        leaves = [n for n in g.nodes if g.nodes[n]["role"] == "ont"]
        worst = max(
            (b[str(n)] for n in leaves if str(n) in b), key=lambda x: x.max_loss_db, default=None
        )
        head = f"{root} · {cls.system.name} {cls.name} · {len(leaves)} ONT"
        head += "" if len(leaves) == 1 else "s"
        if worst is not None:
            head += (
                f" · worst {worst.max_loss_db:.1f} dB of {cls.range_db[1]:g} dB, "
                f"margin {worst.downstream.sensitivity_margin_db:.1f} dB"
            )
        d.add(_text(0.0, y0, head, FONT_MM, valign="top"))
        top = y0 + FONT_MM * 2.6
        t = _Tree(d, g, kids, edge, feeds, b, olt.name, top)
        _place(t, root, 0)
        onts_drawn += len(leaves)
        y0 = top + t.rows * ROW_MM + GAP_MM * 2
    _tree_legend(d, y0, year)
    d.desc = (
        f"PON tree of {site.name}: {len(trees)} OLT port{'s' if len(trees) != 1 else ''}, "
        f"{onts_drawn} ONTs. Not to scale. {_notice(year)}"
    )
    return d.fit(GAP_MM)


@dataclass
class _Tree:
    """What laying out one port's tree needs."""

    d: Drawing
    g: Any
    kids: dict[str, list[str]]
    edge: dict[tuple[str, str], Any]
    feeds: dict[str, Any]
    b: dict[str, Any]
    olt: str
    top: float
    rows: int = 0  # leaf rows used


def _place(t: _Tree, n: str, tier: int) -> float:
    """Lay ``n`` out at ``tier`` and return its y; its children first."""
    x = tier * COL_MM
    children = t.kids.get(n, [])
    ys = [_place(t, c, tier + 1) for c in children]
    attrs = t.g.nodes[n]
    spare = 0
    if attrs["role"] == "splitter":
        spare = int(str(attrs.get("split", "1:1")).split(":")[1]) - len(children)
    if spare > 0:
        sy = t.top + t.rows * ROW_MM + BOX_H / 2
        t.rows += 1
        ys.append(sy)
    if not ys:
        ys = [t.top + t.rows * ROW_MM + BOX_H / 2]
        t.rows += 1
    y = (min(ys) + max(ys)) / 2
    for c, cy in zip(children, ys, strict=False):
        _leg(t.d, x + BOX_W, y, (tier + 1) * COL_MM, cy, t.edge[n, c], t.feeds.get(c))
    if spare > 0:
        sx = (tier + 1) * COL_MM
        t.d.add(
            Line(x + BOX_W, y, x + BOX_W + 6.0, y, stroke=MUTED, width=0.25, layer="pon"),
            Polyline(
                ((x + BOX_W + 6.0, y), (x + BOX_W + 6.0, ys[-1]), (sx, ys[-1])),
                stroke=MUTED,
                width=0.25,
                dash=True,
                layer="pon",
            ),
            Rect(
                sx,
                ys[-1] - BOX_H / 2,
                BOX_W,
                BOX_H,
                fill=_SPARE_FILL,
                stroke=MUTED,
                width=0.25,
                rx=0.8,
                layer="pon",
            ),
            _text(
                sx + 2.0,
                ys[-1],
                f"{spare} output{'s' if spare != 1 else ''} spare",
                color=MUTED,
            ),
        )
    _box(t.d, n, attrs, x, y, t.b, t.olt)
    return y


def _box(d: Drawing, n: str, attrs, x: float, y: float, b, olt: str) -> None:
    role = attrs["role"]
    top = y - BOX_H / 2
    site_name = attrs.get("site", "")
    kind = attrs.get("kind", "")
    meta = Meta.of(n, f"pon-{role}")
    if role == "olt":
        name = f"{olt} port {n.rpartition('/')[2]}"
        d.add(
            Rect(
                x,
                top,
                BOX_W,
                BOX_H,
                fill=_OLT_FILL,
                stroke=INK,
                width=0.3,
                rx=0.8,
                layer="pon",
                title=n,
                meta=meta,
            ),
            _text(x + 2.0, y - 1.5, name, FONT_MM, color="#ffffff"),
            _text(x + 2.0, y + 2.0, f"at {site_name}", color="#ffffff"),
        )
        return
    if role == "splitter":
        d.add(
            Rect(
                x,
                top,
                BOX_W,
                BOX_H,
                fill="#ffffff",
                stroke=INK,
                width=0.3,
                rx=0.8,
                layer="pon",
                title=n,
                meta=meta,
            ),
            Polygon(
                (
                    (x + BOX_W - 7.0, y - 2.4),
                    (x + BOX_W - 2.0, y - 3.6),
                    (x + BOX_W - 2.0, y + 3.6),
                    (x + BOX_W - 7.0, y + 2.4),
                ),
                fill="#6250d6",
                stroke=None,
                layer="pon",
            ),
            _text(x + 2.0, y - 1.5, f"{n} {attrs.get('split', '')}", FONT_MM),
            _text(x + 2.0, y + 2.0, f"{kind} at {site_name}"),
        )
        return
    ob = b.get(n)
    if ob is None:
        fill, stroke, line = _SPARE_FILL, MUTED, "no budget"
    else:
        m = ob.downstream.sensitivity_margin_db
        stroke = _margin_color(m)
        fill = LIGHT[stroke]
        line = f"{ob.max_loss_db:.1f} dB · margin {m:.1f} dB"
    d.add(
        Rect(
            x,
            top,
            BOX_W,
            BOX_H,
            fill=fill,
            stroke=stroke,
            width=0.4,
            rx=0.8,
            layer="pon",
            title=f"{n}: {line}",
            meta=meta,
        ),
        _text(x + 2.0, y - 1.5, f"{n} · {kind} at {site_name}", FONT_MM),
        _text(x + 2.0, y + 2.0, line),
    )


def _leg(d: Drawing, x0: float, y0: float, x1: float, y1: float, attrs, run) -> None:
    bend = x0 + 6.0
    d.add(
        Polyline(((x0, y0), (bend, y0), (bend, y1), (x1, y1)), stroke=INK, width=0.3, layer="pon")
    )
    port = attrs.get("port")
    if port:
        d.add(
            _text(bend + 1.2, y1 - 1.0, f"out {port}", SMALL_MM * 0.9, color=MUTED, valign="bottom")
        )
    if run is None:
        return
    cables = " + ".join(run.cables)
    right = x1 - 1.5
    d.add(
        _text(
            right,
            y1 - 1.0,
            f"{cables} · {run.length_m:.0f} m",
            SMALL_MM,
            anchor="end",
            valign="bottom",
        ),
        _text(
            right,
            y1 + 1.0,
            f"{run.splices} splice{'s' if run.splices != 1 else ''}",
            SMALL_MM * 0.9,
            anchor="end",
            valign="top",
            color=MUTED,
        ),
    )


def _tree_legend(d: Drawing, y: float, year: str | None) -> None:
    x = 0.0
    for label, color in (*MARGIN_COLORS, ("spare outputs", MUTED)):
        fill = LIGHT.get(color, _SPARE_FILL)
        d.add(
            Rect(x, y - 1.6, 6.0, 3.2, fill=fill, stroke=color, width=0.4, rx=0.5, layer="legend"),
            _text(x + 7.5, y, label, layer="legend"),
        )
        x += 12.0 + text_width(label, SMALL_MM)
    d.add(
        _text(
            0.0,
            y + SMALL_MM * 2.2,
            "ONTs are colored by their downstream margin above "
            "the receiver's sensitivity. Each leg: output · cables · fiber length (with the "
            "drop) · splices. Not to scale.",
            layer="legend",
            color=MUTED,
        ),
        _text(0.0, y + SMALL_MM * 4.2, _notice(year), SMALL_MM * 0.9, layer="legend", color=MUTED),
    )


_SYMBOL_W = {
    "attenuator": 10.0,
    "connector": 8.0,
    "splice": 8.0,
    "splitter": 12.0,
    "fiber": 16.0,
}
_LADDER_COLORS = {
    "attenuator": "#8a5a00",
    "connector": "#2f6db5",
    "splice": "#6b3f8f",
    "splitter": "#6250d6",
    "fiber": "#5f5e58",
}


def loss_ladder(
    site: Site,
    pon: SitePon,
    ont: str,
    *,
    direction: str = "downstream",
    year: str | None = None,
    title: str = "",
    **options: Any,
) -> Drawing:
    """One ONT's path from the OLT laid out straight: every connector, splice, fiber span and
    splitter on it, each with its loss; the places it passes under them; and the running loss
    stepping down from 0 dB to the total, against the class's attenuation window (its least and
    most loss), at the direction's wavelength.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.
    ont
        The ONT's name.
    direction
        ``"downstream"`` or ``"upstream"``.
    year
        The year of the notice; this release's when None.
    title
        The drawing's title; one naming the ONT when empty.
    **options
        ``osp.ladder``'s keywords (``margin_db`` …).

    Returns
    -------
    Drawing
        The ladder, in mm on paper.

    Raises
    ------
    PonError
        An ONT the PON doesn't light.
    """
    from .osp import budgets, ladder

    events = ladder(site, pon, ont, direction=direction, **options)
    keep = {
        k: options[k]
        for k in ("connectors_per_splitter", "end_connectors", "margin_db")
        if k in options
    }
    b = budgets(site, pon, **keep)[ont]
    link = b.link(direction)  # type: ignore[arg-type]
    low, high = b.pon_class.range_db
    total = events[-1].total_db
    d = Drawing(
        units="mm",
        font=FONT_MM,
        stroke=0.3,
        layers=dict(LAYERS),
        title=title or f"{site.name}: loss ladder of {ont}",
    )
    head = (
        f"{ont}: {direction} at {link.wavelength_nm} nm, {b.length_m:g} m from "
        f"{b.path[0]} · {b.pon_class.system.name} {b.pon_class.name}"
    )
    d.add(_text(0.0, 0.0, head, FONT_MM, valign="top"))
    line_y = 12.0
    xs = [0.0]
    for e in events:
        xs.append(xs[-1] + _SYMBOL_W[e.kind])
    left = 12.0  # room for the dB axis
    xs = [x + left for x in xs]
    end = (xs[-2] + xs[-1]) / 2  # the middle of the last part, the ONT's connector
    d.add(Line(xs[0], line_y, end, line_y, stroke=INK, width=0.4, layer="pon"))
    for e, x0, x1 in zip(events, xs, xs[1:], strict=False):
        cx = (x0 + x1) / 2
        _symbol(d, e, x0, x1, cx, line_y)
        d.add(
            _text(
                cx, line_y - 4.2, f"{e.loss_db:.2f}", SMALL_MM * 0.85, anchor="middle", color=MUTED
            )
        )
    # places under the line, one bracket per run of events at a place
    groups: list[tuple[str, float, float]] = []
    for e, x0, x1 in zip(events, xs, xs[1:], strict=False):
        name = e.place if e.kind != "fiber" or e.label.endswith("drop") else ""
        if not name:
            continue
        if groups and groups[-1][0] == name and abs(groups[-1][2] - x0) < EPS:
            groups[-1] = (name, groups[-1][1], x1)
        else:
            groups.append((name, x0, x1))
    for name, x0, x1 in groups:
        d.add(
            Polyline(
                (
                    (x0 + 0.6, line_y + 4.0),
                    (x0 + 0.6, line_y + 5.0),
                    (x1 - 0.6, line_y + 5.0),
                    (x1 - 0.6, line_y + 4.0),
                ),
                stroke=MUTED,
                width=0.2,
                layer="labels",
            ),
            _text((x0 + x1) / 2, line_y + 7.4, name, SMALL_MM, anchor="middle"),
        )
    # the running loss, 0 dB at the top
    top = line_y + 14.0
    scale = 2.2  # mm per dB
    span = max(high, total) + 1.0
    bottom = top + span * scale
    x_end = xs[-1] + 4.0

    def ydb(v: float) -> float:
        return top + v * scale

    d.add(
        Rect(
            xs[0],
            ydb(low),
            x_end - xs[0],
            (high - low) * scale,
            fill="#e6f4ec",
            stroke=None,
            layer="pon",
            title=f"class window {low:g}–{high:g} dB",
        )
    )
    for v in range(0, int(span) + 1, 5):
        d.add(
            Line(xs[0], ydb(v), x_end, ydb(v), stroke="#d8d6d0", width=0.15, layer="labels"),
            _text(xs[0] - 1.5, ydb(v), f"{v} dB", SMALL_MM * 0.85, anchor="end", color=MUTED),
        )
    for edge_db, what in ((low, "class minimum"), (high, "class maximum")):
        d.add(
            Line(
                xs[0],
                ydb(edge_db),
                x_end,
                ydb(edge_db),
                stroke="#1baf7a",
                width=0.3,
                dash=True,
                layer="pon",
            ),
            _text(x_end + 1.5, ydb(edge_db), f"{what} {edge_db:g} dB", SMALL_MM, color="#127a55"),
        )
    keep_db = high - link.design_margin_db
    if link.design_margin_db:
        what = f"less the {link.design_margin_db:g} dB margin to keep"
        d.add(Line(xs[0], ydb(keep_db), x_end, ydb(keep_db), stroke="#eda100", width=0.3,
                   dash=True, layer="pon", title=f"class maximum {what}"))  # fmt: skip
        if abs(keep_db - total) * scale > FONT_MM * 1.5:  # clear of the total's own label
            d.add(_text(x_end + 1.5, ydb(keep_db), what, SMALL_MM, color="#8a5d00"))
    pts = [(xs[0], ydb(0.0))]
    for e, x0, x1 in zip(events, xs, xs[1:], strict=False):
        before = e.total_db - e.loss_db
        pts += (
            [(x0, ydb(before)), (x1, ydb(e.total_db))]
            if e.kind == "fiber"
            else [
                (x0, ydb(before)),
                ((x0 + x1) / 2, ydb(before)),
                ((x0 + x1) / 2, ydb(e.total_db)),
                (x1, ydb(e.total_db)),
            ]
        )
    ok = low <= total <= high
    color = "#127a55" if ok else "#c0392b"
    d.add(
        Polyline(tuple(pts), stroke=color, width=0.6, layer="pon", title="running loss"),
        Circle(xs[-1], ydb(total), 0.9, fill=color, stroke=None, layer="pon"),
        _text(
            xs[-1] + 1.5, ydb(total) - 1.6, f"{total:.2f} dB", FONT_MM, color=color, valign="bottom"
        ),
    )
    verdict = f"{high - total:.1f} dB under the class maximum" if ok else "outside the class window"
    rx = link.sensitivity_margin_db
    kept = ""
    if ok and link.design_margin_db:
        does = "keeps" if link.keeps_margin else "doesn't keep"
        kept = f"; it {does} the {link.design_margin_db:g} dB margin for repairs and aging"
    notes = [
        f"Most loss {total:.2f} dB, {verdict}{kept}.",
        f"The ONT's receiver has {rx:.1f} dB above its sensitivity after the path penalty.",
        f"Least loss (G.671 minimum splitters, no fiber loss) {link.min_loss_db:.2f} dB "
        f"against the class minimum of {low:g} dB.",
        "Each step's loss in dB is written above it. Not to scale.",
        _notice(year),
    ]
    y = bottom + GAP_MM
    for k, n in enumerate(notes):
        d.add(
            _text(
                xs[0],
                y,
                n,
                SMALL_MM * (0.9 if k == len(notes) - 1 else 1.0),
                color=INK if k < 3 else MUTED,
                layer="legend",
            )
        )
        y += SMALL_MM * 2.0
    _ladder_key(d, x_end + 1.5, bottom + GAP_MM, any(e.kind == "attenuator" for e in events))
    d.desc = f"Loss ladder of {ont} on {site.name}. {head}. {_notice(year)}"
    return d.fit(GAP_MM)


def _symbol(d: Drawing, e, x0: float, x1: float, cx: float, y: float) -> None:
    c = _LADDER_COLORS[e.kind]
    t = f"{e.label}: {e.loss_db:.2f} dB, {e.total_db:.2f} dB in all"
    if e.kind == "connector":
        d.add(
            Rect(
                cx - 1.4,
                y - 1.4,
                2.8,
                2.8,
                fill="#ffffff",
                stroke=c,
                width=0.4,
                layer="pon",
                title=t,
            )
        )
    elif e.kind == "splice":
        d.add(Circle(cx, y, 1.2, fill=c, stroke=None, layer="pon", title=t))
    elif e.kind == "splitter":
        d.add(
            Polygon(
                (
                    (cx - 3.0, y - 1.5),
                    (cx + 3.0, y - 3.0),
                    (cx + 3.0, y + 3.0),
                    (cx - 3.0, y + 1.5),
                ),
                fill=c,
                stroke=None,
                layer="pon",
                title=t,
            )
        )
    elif e.kind == "attenuator":
        d.add(
            Rect(
                cx - 3.0,
                y - 1.5,
                6.0,
                3.0,
                fill="#fff4e0",
                stroke=c,
                width=0.4,
                layer="pon",
                title=t,
            ),
            Line(cx - 2.0, y + 1.0, cx + 2.0, y - 1.0, stroke=c, width=0.3, layer="pon"),
        )
    elif e.kind == "fiber":
        d.add(
            Line(x0 + 0.8, y, x1 - 0.8, y, stroke=c, width=1.2, layer="pon", title=t),
            _text(
                cx,
                y + 2.4,
                f"{e.length_m:g} m",
                SMALL_MM * 0.85,
                anchor="middle",
                valign="top",
                color=MUTED,
            ),
        )
    else:
        d.add(
            Rect(
                x0 + 1.0,
                y - 1.6,
                x1 - x0 - 2.0,
                3.2,
                fill="#fbeee3",
                stroke=c,
                width=0.3,
                dash=True,
                layer="pon",
                title=t,
            )
        )


def _ladder_key(d: Drawing, x: float, y: float, attenuator: bool = False) -> None:
    from dataclasses import replace

    from .osp import Event

    rows = [
        ("connector", "mated connector"),
        ("splice", "fusion splice"),
        ("fiber", "fiber span"),
        ("splitter", "splitter"),
    ]
    if attenuator:
        rows.insert(0, ("attenuator", "fixed attenuator"))
    for k, (kind, label) in enumerate(rows):
        cy = y + k * SMALL_MM * 2.2
        key = Drawing()
        _symbol(key, Event(kind, "", 0.0, 0.0, 0.0, label, 1.0), x, x + 7.0, x + 3.5, cy)
        d.add(*(replace(it, layer="legend") for it in key.items if not isinstance(it, Text)))
        d.add(_text(x + 9.0, cy, label, layer="legend"))


def assignment_table(site: Site, pon: SitePon, *, size_mm: float = 2.0) -> Table:
    """The fiber each run of the PON takes, cable by cable, as a sheet table: cable, fiber,
    tube, its colors, the part it feeds, its feed and the places it runs between.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.
    size_mm
        The text height.

    Returns
    -------
    Table
        The table, ready for a sheet.
    """
    from ...draw.sheets import Column, Table
    from .osp import assignments

    rows = []
    for a in sorted(assignments(site, pon), key=lambda a: (a.cable, a.fiber)):
        color = f"{a.color}/{a.stripe}" if a.stripe else a.color
        rows.append(
            (
                a.cable,
                str(a.fiber),
                a.tube_color,
                str(a.tube),
                color,
                a.part,
                a.feed,
                f"{a.a} – {a.b}",
            )
        )
    cols = [
        Column("Cable", 16.0),
        Column("Fiber", 12.0),
        Column("Tube color", 20.0),
        Column("Tube", 11.0),
        Column("Fiber color", 22.0),
        Column("Feeds", 18.0),
        Column("From", 18.0),
        Column("Runs", 30.0),
    ]
    return Table(
        "PON fiber assignments",
        cols,
        rows,
        size_mm,
        ["Colors to TIA-598; 12 fibers to a tube. A fiber carries one run end to end."],
    )


def assignment_diagram(
    site: Site, pon: SitePon, *, year: str | None = None, title: str = ""
) -> Drawing:
    """The fibers the PON takes, cable by cable: each fiber's number, its buffer tube and its
    own color as TIA-598 swatches (a stripe drawn across), and the run it carries, from the
    feed to the part it serves.

    Parameters
    ----------
    site
        A ``spaces.site.Site``.
    pon
        The PON on it.
    year
        The year of the notice; this release's when None.
    title
        The drawing's title; one naming the site when empty.

    Returns
    -------
    Drawing
        The diagram, in mm on paper.
    """
    from ...cabling.splices import hex_of
    from .osp import _placement, assignments

    found = assignments(site, pon)
    d = Drawing(
        units="mm",
        font=FONT_MM,
        stroke=0.3,
        layers=dict(LAYERS),
        title=title or f"{site.name}: PON fiber assignments",
    )
    d.add(
        _text(
            0.0,
            0.0,
            f"PON fiber assignments: {len(found)} fibers in {len({a.cable for a in found})} cables",
            FONT_MM,
            valign="top",
        )
    )
    y = FONT_MM * 3.0
    row = SMALL_MM * 2.4
    for cable in dict.fromkeys(a.cable for a in found):
        p = _placement(site, cable)
        mine = sorted((a for a in found if a.cable == cable), key=lambda a: a.fiber)
        d.add(
            _text(
                0.0,
                y,
                f"{cable} · {p.cable} · {p.type.fibers} fibers · {len(mine)} used, "
                f"{p.type.fibers - len(mine)} spare",
                FONT_MM,
            )
        )
        y += row
        for a in mine:
            d.add(_text(4.0, y, f"{a.fiber}", SMALL_MM, anchor="end"))
            _swatch(d, 6.0, y, hex_of(a.tube_color), "", f"tube {a.tube} {a.tube_color}")
            _swatch(
                d,
                14.0,
                y,
                hex_of(a.color),
                hex_of(a.stripe) if a.stripe else "",
                f"fiber {a.fiber} {a.color}",
            )
            color = f"{a.color}/{a.stripe}" if a.stripe else a.color
            d.add(
                _text(23.0, y, f"tube {a.tube} {a.tube_color}, {color}", SMALL_MM),
                _text(70.0, y, f"{a.feed} → {a.part}", SMALL_MM),
                _text(100.0, y, f"{a.a} – {a.b}", SMALL_MM, color=MUTED),
            )
            y += row
        y += row * 0.6
    d.add(
        _text(
            0.0,
            y,
            "Swatches: buffer tube, then fiber, in TIA-598 colors (a stripe drawn "
            "across). A fiber carries one run end to end.",
            layer="legend",
            color=MUTED,
        ),
        _text(0.0, y + SMALL_MM * 2.0, _notice(year), SMALL_MM * 0.9, layer="legend", color=MUTED),
    )
    d.desc = f"PON fiber assignments of {site.name}. {_notice(year)}"
    return d.fit(GAP_MM)


def _swatch(d: Drawing, x: float, y: float, fill: str, stripe: str, title: str) -> None:
    d.add(Rect(x, y - 1.4, 6.0, 2.8, fill=fill, stroke=INK, width=0.2, layer="pon", title=title))
    if stripe:
        d.add(Line(x + 0.4, y, x + 5.6, y, stroke=stripe, width=0.8, layer="pon"))
