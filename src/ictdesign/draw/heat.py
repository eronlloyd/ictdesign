"""Heat grids: a value sampled over a floor in square cells, drawn in the steps of a stepped
color scale and clipped to any polygon, with the legend that names each step.

One grid serves every discipline: sound pressure level over an A/V room clipped to its outline,
camera pixel density over a floor clipped to what the cameras can see, signal over a floor. A
``StepScale`` holds the step edges, a color for each step and the unit; ``heat_grid`` samples a
function at each cell's center, draws the cells of one step next to one another along a row as
one strip, and clips each strip to the polygon, so a cell the outline cuts is drawn as its part
inside:

>>> room = ((0, 0), (6000, 0), (6000, 4000), (3000, 4000), (0, 2000))
>>> scale = StepScale((70, 80), ("#fdd49e", "#fc8d59", "#b30000"), "dB")
>>> scale.names()
['Under 70 dB', '70 to 80 dB', '80 dB or more']
>>> shapes, styles = heat_grid(room, 1000, lambda x, y: 90 - x / 200, scale)
>>> sorted({s.title for s in shapes})
['70 to 80 dB', '80 dB or more', 'Under 70 dB']
>>> styles["heat-1"].fill
'#fc8d59'

``legend_entries`` gives the scale's steps as entries for ``draw.sheets.Legend``, and
``legend`` draws the scale beside a plan in the plan's own units.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from ..errors import ICTDesignError
from ..geometry.plan import Point, area_and_centroid, bounding_box, clip_to_box
from .drawing import INK
from .shapes import Polygon, Rect, Style, Text

__all__ = ["HeatError", "StepScale", "heat_grid", "legend", "legend_entries"]


class HeatError(ICTDesignError, ValueError):
    """A heat grid or scale the library cannot draw."""


def _num(x: float) -> str:
    return f"{x:g}".replace("-", "−")


@dataclass(frozen=True, slots=True)
class StepScale:
    """A stepped color scale: ``edges`` rising, and one more color than edges, the first for
    values under the first edge. ``unit`` names the values in the legend; ``labels``, when
    given, names each step instead (``"Identify"``)."""

    edges: tuple[float, ...]
    colors: tuple[str, ...]
    unit: str = ""
    labels: tuple[str, ...] = ()

    def __post_init__(self):
        if len(self.colors) != len(self.edges) + 1:
            raise HeatError(f"{len(self.edges)} edges need {len(self.edges) + 1} colors, not "
                            f"{len(self.colors)}.")  # fmt: skip
        if list(self.edges) != sorted(set(self.edges)):
            raise HeatError("The edges must rise, each once.")
        if self.labels and len(self.labels) != len(self.colors):
            raise HeatError(f"{len(self.colors)} steps need {len(self.colors)} labels.")

    def step(self, value: float) -> int:
        """The step ``value`` falls in: 0 under the first edge, and so on up; a value on an
        edge is in the step above it."""
        return sum(1 for e in self.edges if value >= e)

    def names(self) -> list[str]:
        """Each step in words, lowest first."""
        if self.labels:
            return list(self.labels)
        u = f" {self.unit}" if self.unit else ""
        if not self.edges:
            return [f"Any{u}"]
        out = [f"Under {_num(self.edges[0])}{u}"]
        out += [f"{_num(a)} to {_num(b)}{u}" for a, b in zip(self.edges, self.edges[1:],
                                                               strict=False)]  # fmt: skip
        return out + [f"{_num(self.edges[-1])}{u} or more"]


Value = Callable[[float, float], float | None]


def heat_grid(clip: Sequence[Point], cell_mm: float, value: Value, scale: StepScale, *,
              origin: Point | None = None, opacity: float | None = None, layer: str = "coverage",
              prefix: str = "heat") -> tuple[list, dict[str, Style]]:  # fmt: skip
    """``value`` sampled at the center of each ``cell_mm`` square over ``clip``'s bounding box,
    drawn in ``scale``'s steps and clipped to ``clip``.

    Parameters
    ----------
    clip
        The polygon the grid is drawn inside: a room's outline, a camera's visible region.
    cell_mm
        The side of a cell.
    value
        The value at a point; None leaves the cell out (outside every camera's view).
    scale
        The steps and their colors.
    origin
        The corner the cells line up on; the bounding box's top-left when None.
    opacity
        The fill opacity of every cell (None for opaque).
    layer
        The layer.
    prefix
        The start of each step's style name (``heat-0``, ``heat-1``, …).

    Returns
    -------
    tuple[list, dict[str, Style]]
        A polygon for each run of cells of one step along a row, titled with the step's name,
        and a style for each step.
    """
    if cell_mm <= 0:
        raise HeatError("A cell needs a positive size.")
    if len(clip) < 3:
        raise HeatError("A heat grid is clipped to a polygon of three points or more.")
    x0, y0, x1, y1 = bounding_box(clip)
    ox, oy = origin if origin is not None else (x0, y0)
    names = scale.names()
    # each strip is outlined thinly in its own color, so neighbors meet with no hairline seam
    styles = {f"{prefix}-{i}": Style(fill=c, stroke=c, width=cell_mm / 50, opacity=opacity,
                                     layer=layer) for i, c in enumerate(scale.colors)}  # fmt: skip
    shapes: list = []
    i0, j0 = int((x0 - ox) // cell_mm), int((y0 - oy) // cell_mm)
    i1, j1 = int(-(-(x1 - ox) // cell_mm)), int(-(-(y1 - oy) // cell_mm))
    for j in range(j0, j1):
        top = oy + j * cell_mm
        run: tuple[int, float] | None = None  # (step, left edge)

        def flush(right: float, run=None, top=top):
            if run is None:
                return
            step, left = run
            piece = clip_to_box(clip, (left, top, right, top + cell_mm))
            if len(piece) >= 3 and area_and_centroid(piece)[0] > 0:
                pts = tuple((round(x, 3) + 0.0, round(y, 3) + 0.0) for x, y in piece)
                shapes.append(Polygon(pts, layer=layer, style=f"{prefix}-{step}",
                                      title=names[step]))  # fmt: skip

        for i in range(i0, i1):
            left = ox + i * cell_mm
            v = value(left + cell_mm / 2, top + cell_mm / 2)
            step = None if v is None else scale.step(v)
            if run is not None and run[0] != step:
                flush(left, run)
                run = None
            if step is not None and run is None:
                run = (step, left)
        flush(ox + i1 * cell_mm, run)
    return shapes, styles


def legend_entries(scale: StepScale) -> list[tuple[list, str]]:
    """The scale's steps, highest first, as entries for ``draw.sheets.Legend``.

    Parameters
    ----------
    scale
        The scale.

    Returns
    -------
    list[tuple[list, str]]
        A swatch in a 12 × 5 mm box and the step's name, for each step.
    """
    return [([Rect(0, 0, 12, 5, fill=c, stroke=INK, width=0.18)], n)
            for c, n in reversed(list(zip(scale.colors, scale.names(), strict=True)))]  # fmt: skip


def legend(scale: StepScale, x: float, y: float, size: float, *, title: str = "",
           layer: str = "labels") -> list:  # fmt: skip
    """The scale drawn at (``x``, ``y``), its top-left, in a drawing's own units: a swatch
    ``size`` high and twice as wide for each step, highest first, with its name.

    Parameters
    ----------
    scale
        The scale.
    x, y
        The top-left corner.
    size
        The height of a swatch; the text is three quarters of it.
    title
        A title over the swatches.
    layer
        The layer.

    Returns
    -------
    list
        The shapes.
    """
    out: list = []
    if title:
        out.append(Text(x, y, title, size * 0.8, color=INK, anchor="start", valign="top",
                        layer=layer))  # fmt: skip
        y += size * 1.4
    for c, n in reversed(list(zip(scale.colors, scale.names(), strict=True))):
        out.append(Rect(x, y, size * 2, size, fill=c, stroke=INK, width=size * 0.04, layer=layer))
        out.append(Text(x + size * 2.5, y + size / 2, n, size * 0.75, color=INK, anchor="start",
                        layer=layer))  # fmt: skip
        y += size * 1.3
    return out
