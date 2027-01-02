"""Drawings described once and written out as SVG, PDF or DXF.

A ``Drawing`` holds shapes (``Rect``, ``Circle``, ``Ring``, ``Polygon``, ``Polyline``,
``Curve``, ``Arc``, ``Line``, ``Text``, ``Dim``, ``Earth``) in real units, millimeters by
default, with y down as in SVG. ``Group`` moves, turns or scales shapes together; a
``Component`` is a part drawn once and placed many times with ``Use``. Shapes take their
look from named ``Style``\\s, so color and line weight live in one place and a ``theme`` can
restyle a drawing for a dark page or for print. ``Meta`` marks what a part is (an id, a kind
and data) so a page can make it interactive, and its ``href`` links it to a web page or another
page of the document (``draw.links``): ``<a>`` in SVG, a link annotation in PDF.

Outputs:

* ``to_svg`` / ``svg_file`` / ``svg_frames``: the standard library only.
* ``draw.pdf.to_reportlab`` / ``pdf_file`` / ``pdf_pages``: needs ``ictdesign[pdf]``.
* ``draw.dxf.to_dxf``: needs ``ictdesign[dxf]``; components become blocks.
* ``draw.png.png_file`` / ``png_files`` / ``to_image``: needs ``ictdesign[png]`` (Pillow).
* ``draw.animate`` and ``draw.movie``: a drawing that moves, as one SVG file, a GIF or a video.

``to_svg(classes=True)`` names each styled shape's class after its style, so a page's CSS can
theme it (dark mode); ``to_svg(interactive=True)`` with ``interactive_script()`` served on the
page makes parts with a ``Meta`` id hoverable, focusable and selectable.

``draw.graph`` draws network topologies (a networkx graph, node-link JSON or its own
``Graph``) in layered or tree layouts with attribute styles and highlighted routes.

Shapes go on layers, by their own ``layer``, their style's or their group's, and one ``Layer``
model serves every output: optional content groups a PDF viewer can switch, Inkscape layers in
SVG and layers in DXF. ``standard_layers()`` gives the names and order, bottom to top, that the
generated drawings share: frame, spaces, grid, underfloor, equipment, pathways, power, cabling,
labels, dimensions, checks and notes; ``discipline_layers()`` adds the A/V and security
overlays (``av/displays``, ``security/video``) above cabling. Annotations go on a sublayer of
what they annotate (``annotation("cabling")`` is ``"cabling/labels"``), so they show and hide
with it.

``draw.equations`` sets equations from the drawing's own text and lines, in a math font: fractions,
subscripts, powers, roots and units, worked calculations lined up on their equals signs, and
SymPy expressions, each measured and read aloud for alt text.

``draw.chart`` draws bar charts (grouped, stacked or across the page) and line charts, with
axes, ticks, a legend and notes, each series on its own layer.

``draw.sankey`` draws amounts that flow from step to step as bands as wide as they are: a Sankey
diagram on its own, or the same flows laid along their routes on a plan or an elevation.

``draw.diff`` compares two versions of a drawing shape by shape and draws the comparison: the
unchanged in gray, the old in blue, the new in red, each change clouded, numbered and on a
layer of its own to switch on and off. ``draw.store`` saves a drawing's model as canonical JSON
(or inside its SVG) with a revision and a content hash, and loads it back to compare later.

``draw.sheets`` puts drawings on sheets as a construction set: ISO, ANSI and ARCH paper,
standard scales, views at scale, a title block with revisions, UDS sheet numbers, a cover sheet
and sheet index, and checks for what would print wrong. ``draw.revise`` issues a set again, with
what changed in revision clouds. ``draw.title_block`` lays out a firm's own title block from a file.
``draw.split`` splits a plan too large for one sheet over several, with match lines and a key plan.

``draw.layers`` puts drawings and sheet sets on layers of your own, from code or a file: their
names, what goes on each, their order, and which start hidden.

``draw.states`` gives parts states (a link light up, a transceiver seated or empty): a look
for each in every output, ``data-state`` in SVG, and a stylesheet for a page to show another
state without a redraw.

``Anchor`` marks where a plug or cord connects to a part and ``Slot`` where a part goes;
both draw nothing and SVG writes them as data. ``draw.anchors`` finds them in drawing
coordinates and checks a proposed connection.

``draw.cords`` routes a cord as a ``Curve`` for a front-of-rack view: out of each port, through
a cable manager, with its slack hung to the cord's length and its bend radius checked.

``draw.screens`` shows a drawing of its own in a clipped box on a part, a device's display,
and ``to_svg_fragment`` writes one part as it is in the whole drawing, for a page to swap.

``draw.section`` draws section views: a vertical cut with stretched heights, lines of sight
stopped at the first obstruction in their way, and heights dimensioned by their real value.

``draw.symbols`` draws a shape as a stack of layers, as QGIS symbols do: a tray as a casing
under a band under a dash-dot centerline, a room as a fill, an inner stroke and an outline.

``draw.styles`` reads and writes style files (TOML) and applies them to any drawing: named
styles, and renderers that choose each part's style from its data (categorized, graduated,
rule-based), with a legend drawn from the same rules.

``draw.expressions`` evaluates the conditions and computed values of styles over a part's
data (``fill_pct > 40 and kind = 'tray'``), parsed by a small, safe language of its own.

``draw.text`` estimates text widths to fit labels, and ``draw.layout`` places things in
grids, stacks and rack units, wraps outlines around circles, and finds an open corner for a
legend (``open_corner``), clear of everything else on the page.

>>> from ictdesign.draw import Drawing, Rect, Text, to_svg
>>> d = Drawing(title="Panel").add(Rect(0, 0, 482.6, 44.45, stroke="#000"),
...                                Text(241.3, 22.2, "24-port patch panel", 8))
>>> to_svg(d.fit(5)).startswith("<svg")
True
"""

from .assets import interactive_css, interactive_script
from .drawing import (
    ANNOTATIONS,
    DISCIPLINE_LAYERS,
    INK,
    MUTED,
    PAPER,
    SOIL,
    STANDARD_LAYERS,
    Drawing,
    Layer,
    LayerError,
    LayerNode,
    annotation,
    discipline_layers,
    hatches,
    linetype_pattern,
    linetype_text,
    linetypes,
    standard_layers,
)
from .layout import (
    RACK_UNIT_MM,
    RACK_WIDTH_MM,
    circle_hull,
    convex_hull,
    grid,
    open_corner,
    rack_y,
    stack,
)
from .shapes import (
    Anchor,
    Arc,
    Circle,
    Component,
    Curve,
    Dim,
    Earth,
    Group,
    Hatch,
    Line,
    Material,
    Meta,
    Picture,
    Polygon,
    Polyline,
    Rect,
    Ring,
    Slot,
    Style,
    Text,
    TextBackground,
    TextShadow,
    Use,
)
from .svg import svg_file, svg_frames, to_svg, to_svg_fragment
from .text import fit_size, text_width, truncate, wrap
from .transform import IDENTITY, Transform, rotate, scale, translate

__all__ = [
    "INK", "MUTED", "PAPER", "SOIL", "Drawing",
    "ANNOTATIONS", "STANDARD_LAYERS", "Layer", "LayerError", "LayerNode", "annotation",
    "standard_layers", "DISCIPLINE_LAYERS", "discipline_layers", "hatches", "linetypes",
    "linetype_pattern", "linetype_text",
    "RACK_UNIT_MM", "RACK_WIDTH_MM", "circle_hull", "convex_hull", "grid", "open_corner",
    "rack_y", "stack",
    "Arc", "Circle", "Component", "Dim", "Earth", "Group", "Hatch", "Line", "Material", "Meta",
    "Picture", "Polygon", "Polyline", "Rect", "Ring", "Style", "Text", "TextBackground",
    "TextShadow", "Use", "Anchor", "Slot", "Curve",
    "svg_file", "svg_frames", "to_svg", "to_svg_fragment",
    "fit_size", "text_width", "truncate", "wrap",
    "IDENTITY", "Transform", "rotate", "scale", "translate",
    "interactive_css", "interactive_script",
]  # fmt: skip
