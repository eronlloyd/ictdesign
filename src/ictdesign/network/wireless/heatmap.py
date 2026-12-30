"""Coverage heat maps: a ``coverage.Coverage`` grid drawn on its floor, in bands of signal.

``heat_layer`` gives the shapes to lay over a floor plan (``spaces.floor.floor_plan`` takes
them as ``coverage``); ``heat_map`` draws them on their own, with the floor's outline, walls,
antennas, critical areas, a north arrow, a scale bar and the legend.

The bands start at the design threshold: cells under it are drawn in the status color for a
serious problem, and those over it in steps of one blue ramp, darker for stronger, so the map
reads in grayscale and to color-blind readers too, and the legend names every band in words.
Cells of one band next to one another along a row are merged into one strip, so a floor
of thousands of cells draws as a few hundred shapes; cells the floor's outline clips are
drawn as their part on the floor. The legend goes in a corner of the plan that the floor
leaves open, or beside the plan when none is.

>>> from ictdesign.network.wireless.das import parse
>>> from ictdesign.network.wireless.placement import PlacedAntenna, Placement
>>> from ictdesign.network.wireless.coverage import coverage
>>> from ictdesign.network.wireless.heatmap import band_edges, heat_map
>>> tree = parse("BDA 30dBm/4 > coax:1/2:20 > ant:ceiling-omni:A1")
>>> floor = ((0, 0), (20_000, 0), (20_000, 12_000), (0, 12_000))
>>> cov = coverage(tree, Placement((PlacedAntenna("A1", 10_000, 6_000),)), mhz=860,
...                outline=floor, cell_mm=2000)
>>> band_edges(-95)
(-95.0, -85.0, -75.0, -65.0)
>>> d = heat_map(cov, floor, threshold_dbm=-95)
>>> d.title
'Coverage at 860 MHz'
"""

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from ...draw.drawing import PAPER, Drawing, standard_layers
from ...draw.shapes import Circle, Group, Line, Polygon, Rect, Text
from ...errors import ICTDesignError
from ...geometry.plan import area_and_centroid, clip_to_box
from .coverage import Coverage, _grid
from .materials import Wall
from .placement import Placement, inside

__all__ = ["HeatMapError", "Band", "BAND_COLORS", "UNDER_COLOR", "band_edges", "bands",
           "heat_layer", "heat_map"]  # fmt: skip

#: The fill for cells under the threshold: the status color for a serious problem.
UNDER_COLOR = "#f18a59"
#: The fills for the bands over the threshold, weakest first: steps of one blue ramp, the
#: lightest still 2:1 against white, so each band reads on paper as on screen.
BAND_COLORS = ("#84b9f3", "#338ced", "#1b64be", "#0e3d7e")

INK = "#0b0b0b"
CRITICAL = "#dc3c3d"  # the status color for a critical problem


class HeatMapError(ICTDesignError):
    """A heat map that cannot be drawn as asked."""


@dataclass(frozen=True, slots=True)
class Band:
    """One band of the map: its fill, the signal it starts at (None for the band under the
    threshold) and where it ends (None for the strongest), and its name in the legend."""

    color: str
    low_dbm: float | None
    high_dbm: float | None

    @property
    def name(self) -> str:
        def num(x: float) -> str:
            return f"{x:g}".replace("-", "−")

        if self.low_dbm is None:
            return f"Under {num(self.high_dbm or 0)} dBm"
        if self.high_dbm is None:
            return f"{num(self.low_dbm)} dBm or more"
        return f"{num(self.low_dbm)} to {num(self.high_dbm)} dBm"


def band_edges(threshold_dbm: float, *, step_db: float = 10.0,
               count: int = len(BAND_COLORS)) -> tuple[float, ...]:  # fmt: skip
    """The signal each band over the threshold starts at: the threshold, then every
    ``step_db`` above it, ``count`` in all.

    Parameters
    ----------
    threshold_dbm
        The threshold.
    step_db
        The step between edges.
    count
        How many edges.

    Returns
    -------
    tuple[float, ...]
        The edges, in dBm, ascending.
    """
    if step_db <= 0 or not 1 <= count <= len(BAND_COLORS):
        raise HeatMapError(f"A step is positive and there are 1 to {len(BAND_COLORS)} bands.")
    return tuple(float(threshold_dbm + k * step_db) for k in range(count))


def bands(edges_dbm: Sequence[float]) -> tuple[Band, ...]:
    """The bands for ``edges_dbm`` (ascending; the first is the threshold): one under the
    threshold, then one from each edge to the next.

    Parameters
    ----------
    edges_dbm
        The edges, ascending, the threshold first.

    Returns
    -------
    tuple[Band, ...]
        The bands, the one under the threshold first.
    """
    edges = [float(e) for e in edges_dbm]
    if not 1 <= len(edges) <= len(BAND_COLORS) or edges != sorted(set(edges)):
        raise HeatMapError(f"Band edges are 1 to {len(BAND_COLORS)} ascending levels.")
    step = (len(BAND_COLORS) - 1) / max(len(edges) - 1, 1)
    colors = [BAND_COLORS[round(k * step)] for k in range(len(edges))]
    out = [Band(UNDER_COLOR, None, edges[0])]
    for k, e in enumerate(edges):
        out.append(Band(colors[k], e, edges[k + 1] if k + 1 < len(edges) else None))
    return tuple(out)


def _band_of(dbm: float, edges: list[float]) -> int:
    return sum(1 for e in edges if dbm >= e)


def _scale(outline) -> float:
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    return max(max(xs) - min(xs), max(ys) - min(ys)) / 60


def heat_layer(
    cov: Coverage,
    outline: Sequence[tuple[float, float]],
    *,
    threshold_dbm: float,
    edges_dbm: Sequence[float] | None = None,
    walls: Sequence[Wall] = (),
    placement: Placement | None = None,
    critical: Iterable[Sequence[tuple[float, float]]] = (),
    legend: bool = True,
    font: float | None = None,
) -> Group:
    """The coverage ``cov``, worked out on ``outline``, as shapes to draw over a plan of the
    same floor (plan mm, y to the south): the cells in bands from ``threshold_dbm`` (or
    ``edges_dbm``; see ``band_edges``), the ``walls``, the antennas of ``placement`` by name,
    the ``critical`` areas outlined in red, and, with ``legend``, the legend in an open corner.
    ``font`` is the text height in plan mm (by default, a sixtieth of the floor's size).

    Parameters
    ----------
    cov
        The coverage.
    outline
        The floor's polygon, in plan mm.
    threshold_dbm
        The threshold.
    edges_dbm
        The band edges; from ``band_edges`` by default.
    walls
        The ``Wall`` objects to draw.
    placement
        The antennas to draw.
    critical
        The critical areas, as polygons in plan mm.
    legend
        Whether to add the legend.
    font
        The text height, in plan mm.

    Returns
    -------
    Group
        The shapes.
    """
    grid = _grid(outline, cov.cell_mm)
    if len(grid) != len(cov.cells):
        raise HeatMapError("The coverage was not worked out on this outline at its cell size.")
    edges = list(edges_dbm) if edges_dbm is not None else list(band_edges(threshold_dbm))
    table = bands(edges)
    font = font or _scale(outline)
    items: list = []
    rects: list[list] = []  # band, x0, x1, y0, y1: strips of a row, grown down the rows
    last: dict[tuple[int, float, float], int] = {}  # a strip's latest rect, by band and span
    run: list | None = None  # band, x0, y0, x1, y1 of the strip along this row

    def close(run) -> None:
        if run is None:
            return
        k, x0, y0, x1, y1 = run
        i = last.get((k, x0, x1))
        if i is not None and abs(rects[i][4] - y0) < 1e-6:  # the same strip in the row above
            rects[i][4] = y1
            return
        last[(k, x0, x1)] = len(rects)
        rects.append([k, x0, x1, y0, y1])

    full = cov.cell_mm * cov.cell_mm
    for (_, area, box), cell in zip(grid, cov.cells, strict=True):
        k = _band_of(cell.dbm, edges)
        if area < full * (1 - 1e-9):
            close(run)
            run = None
            pts = tuple(clip_to_box(outline, box))
            if area_and_centroid(pts)[0] > 0:
                items.append(Polygon(pts, fill=table[k].color, stroke=table[k].color,
                                     width=cov.cell_mm * 0.04, layer="spaces/coverage",
                                     title=table[k].name))  # fmt: skip
            continue
        if run is not None and run[0] == k and abs(run[3] - box[0]) < 1e-6 and \
                abs(run[2] - box[1]) < 1e-6:  # fmt: skip
            run[3] = box[2]
            continue
        close(run)
        run = [k, *box]
    close(run)
    seam = cov.cell_mm * 0.04  # an edge in the fill's color, so no hairline shows between strips
    fills = [Rect(x0, y0, x1 - x0, y1 - y0, fill=table[k].color, stroke=table[k].color,
                  width=seam, layer="spaces/coverage", title=table[k].name)
             for k, x0, x1, y0, y1 in rects]  # fmt: skip
    items = fills + items
    items.append(Polygon(tuple(outline), stroke=INK, width=font / 8, layer="spaces"))
    for zone in critical:
        items.append(
            Polygon(
                tuple(zone),
                stroke=CRITICAL,
                width=font / 10,
                dash=True,
                layer="spaces/coverage",
                title="Critical area",
            )
        )
    for w in walls:
        if not isinstance(w, Wall):
            raise HeatMapError("Walls are Wall objects.")
        name = w.name or (w.material or "wall")
        items.append(
            Line(*w.start, *w.end, stroke="#ffffff", width=font / 2.5, layer="spaces/walls")
        )  # a white casing, to read on any band
        items.append(Line(*w.start, *w.end, stroke=INK, width=font / 6, layer="spaces/walls",
                          title=name))  # fmt: skip
    if placement is not None:
        for a in placement.antennas:
            items.append(Circle(a.x_mm, a.y_mm, font * 0.45, fill="#ffffff", stroke=INK,
                                width=font / 12, layer="equipment", title=a.name))  # fmt: skip
            items.append(Text(a.x_mm + font * 0.7, a.y_mm - font * 0.7, a.name, font, halo=PAPER,
                              anchor="start", color=INK, layer="equipment/labels"))  # fmt: skip
    if legend:
        items += _legend(cov, outline, table, font)
    return Group(tuple(items), title=f"Coverage at {cov.mhz:g} MHz")


def _legend(cov: Coverage, outline, table, font: float) -> list:
    rows = [b.name for b in reversed(table)]
    head = f"Downlink at {cov.mhz:g} MHz"
    w = font * (2.2 + 0.62 * max(len(r) for r in [*rows, head]))
    h = font * (1.6 * (len(rows) + 1) + 0.8)
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)
    corners = [(x1 - w, y0), (x0, y0), (x1 - w, y1 - h), (x0, y1 - h)]
    spot = None
    for cx, cy in corners:
        n = 6
        pts = [(cx + w * i / n, cy + h * j / n) for i in range(n + 1) for j in range(n + 1)]
        if not any(inside(p, outline) for p in pts):
            spot = (cx, cy)
            break
    if spot is None:  # beside the plan, to the east, clear of a plan's dimension and north arrow
        spot = (x1 + max(font * 5, 2400.0), y0)  # the plan's arrow is 1.6 m out
    lx, ly = spot
    out: list = [Rect(lx, ly, w, h, fill="#ffffff", stroke=INK, width=font / 12, layer="notes")]
    out.append(Text(lx + font * 0.6, ly + font * 1.2, head, font, anchor="start",
                    color=INK, layer="notes"))  # fmt: skip
    for k, band in enumerate(reversed(table)):
        y = ly + font * (1.2 + 1.6 * (k + 1))
        out.append(Rect(lx + font * 0.6, y - font * 0.5, font, font, fill=band.color,
                        stroke=INK, width=font / 20, layer="notes"))  # fmt: skip
        out.append(
            Text(lx + font * 2, y, band.name, font, anchor="start", color=INK, layer="notes")
        )
    return out


def heat_map(
    cov: Coverage,
    outline: Sequence[tuple[float, float]],
    *,
    threshold_dbm: float,
    edges_dbm: Sequence[float] | None = None,
    walls: Sequence[Wall] = (),
    placement: Placement | None = None,
    critical: Iterable[Sequence[tuple[float, float]]] = (),
    title: str | None = None,
) -> Drawing:
    """The coverage ``cov`` on its own drawing: ``heat_layer``'s bands, walls, antennas,
    critical areas and legend, with a north arrow, a 5 m scale bar and a note of the model,
    the share of the floor over the threshold and the cells outside the model's range.

    Parameters
    ----------
    cov
        The coverage.
    outline
        The floor's polygon, in plan mm.
    threshold_dbm
        The threshold.
    edges_dbm
        The band edges; from ``band_edges`` by default.
    walls
        The ``Wall`` objects to draw.
    placement
        The antennas to draw.
    critical
        The critical areas, as polygons in plan mm.
    title
        The title.

    Returns
    -------
    Drawing
        The heat map.
    """
    font = _scale(outline)
    d = Drawing(units="mm", font=font, stroke=font / 12,
                layers=standard_layers(), title=title or f"Coverage at {cov.mhz:g} MHz",
                desc=f"Coverage heat map at {cov.mhz:g} MHz, {len(cov.cells)} cells.")  # fmt: skip
    d.add(heat_layer(cov, outline, threshold_dbm=threshold_dbm, edges_dbm=edges_dbm,
                     walls=walls, placement=placement, critical=critical, font=font))  # fmt: skip
    xs, ys = [p[0] for p in outline], [p[1] for p in outline]
    x0, y1 = min(xs), max(ys)
    nx, ny = x0 - font * 3, min(ys) + font * 1.5
    d.add_page_part("north-arrow",
                    Polygon(((nx, ny - font * 1.4), (nx + font * 0.7, ny + font * 0.8),
                             (nx, ny + font * 0.4), (nx - font * 0.7, ny + font * 0.8)),
                            fill=INK, layer="notes"),
                    Text(nx, ny + font * 1.8, "N", font * 1.2, color=INK,
                         layer="notes"))  # fmt: skip
    sy = y1 + font * 2
    for k in range(5):
        d.add_page_part("scale-bar",
                        Rect(x0 + k * 1000, sy, 1000, font * 0.4,
                             fill=INK if k % 2 == 0 else "#ffffff", stroke=INK, width=font / 20,
                             layer="notes"))  # fmt: skip
    d.add_page_part("scale-bar", Text(x0 + 5000 + font * 0.5, sy + font * 0.2, "5 m", font,
                                      anchor="start", color=INK, layer="notes"))  # fmt: skip
    share = cov.share(threshold_dbm)
    invalid = sum(1 for c in cov.cells if not c.valid)
    level = f"{threshold_dbm:g}".replace("-", "\u2212")
    note = f"{cov.model}; {math.floor(share * 1000) / 10:g}% of the floor at {level} dBm or more"
    if invalid:
        note += f"; {invalid} cells outside the model's range"
    d.add(Text(x0, sy + font * 2, note, font, anchor="start",
               color=INK, layer="notes"))  # fmt: skip
    return d.fit(font * 2)
