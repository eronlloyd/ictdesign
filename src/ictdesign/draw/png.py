"""PNG output through Pillow, an optional dependency: ``pip install ictdesign[png]``.

``to_image`` gives a Pillow ``Image`` of a drawing at a resolution in dots per inch,
``png_file`` the bytes of a PNG file, and ``png_files`` those of many drawings (a sheet
set's pages), drawn side by side in worker processes. Shapes are drawn at ``supersample``
times the size and scaled down, so lines and text come out smooth. Text is set in the bundled
the bundled fonts (``draw.text``), as in the SVG and PDF, unless ``font`` names another file.

>>> from ictdesign.draw import Drawing, Rect, Text
>>> from ictdesign.draw.png import png_file
>>> d = Drawing(title="Panel").add(Rect(0, 0, 48, 10, stroke="#000"), Text(24, 5, "Panel", 4))
>>> png_file(d.fit(2), dpi=96)[:8]
b'\\x89PNG\\r\\n\\x1a\\n'
"""

import functools
import io
import itertools
import math
from typing import TYPE_CHECKING, Any

from ..errors import ICTDesignError
from .drawing import SEP, Drawing, hex6
from .lower import ClipOp, GroupOp, ImageOp, PathOp, TextOp, flatten, lower
from .shapes import Style
from .text import FONT_FILE, runs, text_width
from .transform import Transform

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from PIL.Image import Image


class PngError(ICTDesignError):
    """A PNG the library can't render as asked."""


MAX_PIXELS = 40_000_000  # of the supersampled canvas, about 160 MB as RGBA
_ARC_TOLERANCE = 0.1  # pixels an arc's flattened segments may stray from the curve


_DPI = 200.0  # pixels an inch, unless a caller says otherwise
LONGEST_PX = 4000  # the longer side of a picture of a drawing too large for its own scale


def _pillow():
    try:
        import PIL  # noqa: F401
    except ImportError as e:  # pragma: no cover - depends on the environment
        raise ImportError("PNG output needs Pillow: pip install ictdesign[png]") from e


def to_image(
    drawing: Drawing,
    dpi: float = _DPI,
    *,
    theme: dict[str, Style] | None = None,
    background: str | None = "#ffffff",
    supersample: int = 2,
    font: str | None = None,
    width_px: int | None = None,
) -> "Image":
    """The drawing as a Pillow ``Image`` (RGBA), at its real size and ``dpi``, or scaled to
    ``width_px`` pixels across (for a floor plan drawn at full size).

    Parameters
    ----------
    drawing
        The drawing; its ``view`` is the area drawn.
    dpi
        Pixels per inch of the drawing's units at full size.
    theme
        Named styles that override the drawing's, as for ``to_svg``.
    background
        The page color, or None for a transparent page.
    supersample
        How many times larger to draw before scaling down; 1 draws directly, 2 or 3 smooths.
    width_px
        The image's width in pixels, its height in proportion; ``dpi`` is then only recorded
        in the file.
    font
        A TrueType or OpenType font file for text, by default the bundled fonts of
        ``draw.text``, whose widths labels are fitted to.

    Raises
    ------
    ValueError
        ``dpi`` or ``supersample`` is not positive, or the image would be over 40 million
        pixels (lower ``dpi`` or give ``width_px``).

    Notes
    -----
    A drawing whose supersampled canvas would pass that limit, such as a tall floor plan, is
    drawn in horizontal bands, each with a margin so the downsampling leaves no seams: the
    image is the same, and memory stays near the limit, about 160 MB.
    """
    _pillow()
    from PIL import Image, ImageDraw, ImageFont

    if not dpi > 0 or supersample < 1 or (width_px is not None and width_px < 1):
        raise PngError("dpi must be more than 0, supersample 1 or more, and width_px 1 or more.")
    vx, vy, vw, vh = drawing.view
    per_inch = 25.4 if drawing.units == "mm" else 1.0
    k = (width_px / vw if width_px else dpi / per_inch) * supersample  # pixels per unit
    w, h = max(1, round(vw * k)), max(1, round(vh * k))
    out_w, out_h = max(1, round(w / supersample)), max(1, round(h / supersample))
    w, h = out_w * supersample, out_h * supersample  # a whole number of pixels to each one
    if out_w * out_h > MAX_PIXELS:
        raise PngError(f"The image would be {out_w} × {out_h} pixels; lower dpi ({dpi:g}) "
                         "or give width_px.")  # fmt: skip
    paper = _rgba(background) if background else (0, 0, 0, 0)
    fonts: dict[tuple[str, float], object] = {}
    turned: dict[tuple, tuple] = {}  # rotated labels, drawn once each

    def get_font(face: str, px: float):
        size = max(1.0, round(px * 4) / 4)  # to a quarter pixel, so widths stay true
        if (face, size) not in fonts:
            # Basic layout, which doesn't kern, sets text to the widths draw.text gives.
            basic = ImageFont.Layout.BASIC
            fonts[face, size] = ImageFont.truetype(face, size, layout_engine=basic)
        return fonts[face, size]

    def pieces(op: TextOp):
        """Each piece of a label that one font draws: the font file, the text, how far across
        and below the label's point it goes, and its anchor there."""
        for row, below in op.rows:
            parts = [(font, row)] if font else runs(row, op.face)
            if len(parts) < 2:
                yield (parts[0][0] if parts else FONT_FILE), row, 0.0, below, op.anchor
                continue
            width = text_width(row, op.size, face=op.face)
            x = {"start": 0.0, "middle": -width / 2, "end": -width}[op.anchor]
            for file, piece in parts:
                yield file, piece, x, below, "start"
                x += text_width(piece, op.size, face=op.face)

    hidden: dict[str, bool] = {}

    def shown(layer: str) -> bool:
        """Whether a layer and every layer above it is visible, as SVG and PDF show them."""
        if layer not in hidden:
            parts = layer.split(SEP)
            hidden[layer] = any(not drawing.layer(SEP.join(parts[:i])).visible
                                for i in range(1, len(parts) + 1))  # fmt: skip
        return not hidden[layer]

    # The primitives drawn, as a tree of leaves (a path flattened to points, or text) and clips.
    # Each path is flattened once for the scale it is drawn at, so a component placed many times
    # at one scale is flattened once; an arc takes as many steps as its size in pixels needs.
    flat: dict[tuple, list] = {}

    def collect(ops, t: Transform) -> list:
        out: list = []
        for op in ops:
            if isinstance(op, GroupOp):
                inner = t if op.transform.is_identity else t @ op.transform
                kids = collect(op.items, inner)
                if op.opacity is None or not kids:
                    out += kids
                elif op.opacity > 0:
                    out.append((op, t, kids))
            elif isinstance(op, ClipOp):
                pts = [p for sub, _ in flatten(op.segments) for p in sub]
                kids = collect(op.items, t)
                if kids:
                    out.append((None, t, (pts, kids)))
            elif shown(op.layer):
                if isinstance(op, PathOp):
                    px_per_unit = k * t.scale_factor
                    key = (id(op), round(px_per_unit, 3))
                    if key not in flat:
                        flat[key] = flatten(op.segments, tolerance=_ARC_TOLERANCE / px_per_unit)
                    out.append((op, t, flat[key]))
                else:
                    out.append((op, t, ()))
        return out

    prims = collect(lower(drawing, theme, layers=False), Transform())

    def render(entries, img, canvas, page: Transform):
        """``entries`` drawn on ``img`` (with its ``canvas``), ``page`` taking drawing units
        to its pixels."""
        iw, ih = img.size

        def px(t: Transform, pts) -> list[tuple[float, float]]:
            return [t.apply(x, y) for x, y in pts]

        def line_px(t: Transform, width: float) -> int:
            return max(1, round(width * t.scale_factor))

        def stroke_path(pts, color, width_px: int, pattern: tuple, closed: bool, unit: float):
            """``pattern``: dash and gap lengths in drawing units, ``unit`` pixels each."""
            if not color or len(pts) < 2:
                return
            if closed:  # solid: round past the start again, so its corner is joined too
                pts = [*pts, pts[0]] + ([] if pattern or len(pts) < 3 else [pts[1]])
            rgba = _rgba(color)
            runs = _pattern(pts, [v * unit for v in pattern]) if pattern else [pts]
            for run in runs:
                if len(run) > 1:
                    canvas.line(run, fill=rgba, width=width_px, joint="curve")

        def fill_poly(pts, fill: str, opacity: float | None):
            if len(pts) < 3:
                return
            rgba = _rgba(fill, opacity)
            if rgba[3] == 255:
                canvas.polygon(pts, fill=rgba)
                return
            # Pillow replaces an RGBA image's pixels rather than blending, so a see-through fill is
            # drawn on a layer the size of its bounds and composited.
            x0, y0 = (
                max(0, math.floor(min(p[0] for p in pts))),
                max(0, math.floor(min(p[1] for p in pts))),
            )
            x1 = min(iw, math.ceil(max(p[0] for p in pts)) + 1)
            y1 = min(ih, math.ceil(max(p[1] for p in pts)) + 1)
            if x1 <= x0 or y1 <= y0:
                return
            layer = Image.new("RGBA", (x1 - x0, y1 - y0), (0, 0, 0, 0))
            ImageDraw.Draw(layer).polygon([(x - x0, y - y0) for x, y in pts], fill=rgba)
            img.alpha_composite(layer, (x0, y0))

        def text(t: Transform, op: TextOp):
            if not op.text.strip():
                return
            turn = Transform.rotate(op.rotate)
            dx, dy = t.vector(*turn.vector(1.0, 0.0))
            angle = math.degrees(math.atan2(-dy, dx))
            fill = _rgba(op.color)
            halo = max(1, round(op.halo_width * t.scale_factor)) if op.halo else 0
            for file, row, across, below, anchor in pieces(op):
                f = get_font(file, op.size * t.scale_factor)
                a = {"start": "ls", "middle": "ms", "end": "rs"}[anchor]
                bx, by = turn.vector(across, below)
                ox, oy = t.apply(op.x + bx, op.y + by)
                if abs(angle) < 0.01:
                    canvas.text(
                        (ox, oy),
                        row,
                        font=f,
                        fill=fill,
                        anchor=a,
                        stroke_width=halo,
                        stroke_fill=_rgba(op.halo) if halo else None,
                    )
                    continue
                key = (id(f), row, a, round(angle, 2))
                if key not in turned:
                    turned[key] = _turned(f, row, a, angle)
                mask, (px_, py_) = turned[key]
                if halo:  # the turned letters in the halo color, ringed round under them
                    ring = Image.new("RGBA", mask.size, _rgba(op.halo)[:3] + (0,))
                    ring.putalpha(mask)
                    for i in range(16):
                        hx = round(ox - px_ + halo * math.cos(i * math.pi / 8))
                        hy = round(oy - py_ + halo * math.sin(i * math.pi / 8))
                        img.alpha_composite(ring, (hx, hy))
                solid = Image.new("RGBA", mask.size, fill[:3] + (0,))
                solid.putalpha(mask if fill[3] == 255 else mask.point(lambda v: v * fill[3] // 255))
                img.alpha_composite(solid, (round(ox - px_), round(oy - py_)))

        def reach(entries) -> list[tuple[float, float]]:
            """Points round all that ``entries`` draw, in pixels."""
            out: list[tuple[float, float]] = []
            for op, t0, inside in entries:
                t = page @ t0
                if isinstance(op, GroupOp):
                    out += reach(inside)
                    continue
                if op is None:
                    pts, pad = inside[0], 0.0
                elif isinstance(op, ImageOp):
                    pts, pad = op.corners(), 0.0
                elif isinstance(op, TextOp):
                    pts, pad = op.corners(), max(op.halo_width, op.size / 4)
                else:
                    pts, pad = [p for run, _ in inside for p in run], op.width
                pad = pad * t.scale_factor + 1
                out += [(x + i * pad, y + j * pad)
                        for x, y in px(t, pts) for i, j in ((-1, -1), (1, 1))]  # fmt: skip
            return out

        def box_of(pts) -> tuple[int, int, int, int] | None:
            """The pixels that hold ``pts``, or None when they are off the image."""
            x0 = max(0, math.floor(min(p[0] for p in pts)))
            y0 = max(0, math.floor(min(p[1] for p in pts)))
            x1 = min(iw, math.ceil(max(p[0] for p in pts)) + 1)
            y1 = min(ih, math.ceil(max(p[1] for p in pts)) + 1)
            return None if x1 <= x0 or y1 <= y0 else (x0, y0, x1, y1)

        for op, t0, subpaths in entries:
            t = page @ t0
            if isinstance(op, GroupOp):  # see-through: drawn on a copy of the area, then mixed in
                pts = reach(subpaths)
                box = box_of(pts) if pts else None
                if box is None:
                    continue
                under = img.crop(box)
                area = under.copy()
                render(subpaths, area, ImageDraw.Draw(area, "RGBA"),
                       Transform.translate(-box[0], -box[1]) @ page)  # fmt: skip
                img.paste(Image.blend(under, area, op.opacity or 0.0), box[:2])
            elif op is None:  # a clip: draw its content on a copy of the area, paste back inside
                clip_pts, kids = subpaths
                edge = px(t, clip_pts)
                box = box_of(edge)
                if box is None:
                    continue
                x0, y0 = box[:2]
                area = img.crop(box)
                render(kids, area, ImageDraw.Draw(area, "RGBA"),
                       Transform.translate(-x0, -y0) @ page)  # fmt: skip
                mask = Image.new("L", area.size, 0)
                ImageDraw.Draw(mask).polygon([(x - x0, y - y0) for x, y in edge], fill=255)
                img.paste(area, (x0, y0), mask)
            elif isinstance(op, ImageOp):
                box = box_of(px(t, op.corners()))
                if box is not None:
                    _paste(img, op, t, box)
            elif isinstance(op, TextOp):
                text(t, op)
            else:
                for pts, closed in subpaths:
                    pts = px(t, pts)
                    if closed and op.fill and op.fill != "none":  # "none", as in SVG
                        fill_poly(pts, op.fill, op.opacity)
                    if op.stroke and op.stroke != "none":
                        stroke_path(pts, op.stroke, line_px(t, op.width), op.dash, closed,
                                    t.scale_factor)  # fmt: skip

    def paint(top: int, rows: int):
        """Rows ``top`` to ``top + rows`` of the supersampled image, drawn."""
        img = Image.new("RGBA", (w, rows), paper)
        render(prims, img, ImageDraw.Draw(img, "RGBA"),
               Transform(k, 0, 0, k, -vx * k, -vy * k - top))  # fmt: skip
        return img

    if w * h <= MAX_PIXELS:  # at once
        img = _shrink(paint(0, h), supersample, paper[3] == 255)
    else:  # in bands, each drawn with a margin so the downsampling has no seams at their edges
        margin = 1  # a row of the image either side, so strokes cut at a band's edge are whole
        rows = MAX_PIXELS // (w * supersample) - 2 * margin
        if rows < 1:
            raise PngError(f"The image is too wide to draw at {supersample} times its size; "
                             "lower supersample.")  # fmt: skip
        img = Image.new("RGBA", (out_w, out_h), paper)
        for top in range(0, out_h, rows):
            band = paint((top - margin) * supersample, (rows + 2 * margin) * supersample)
            band = _shrink(band, supersample, paper[3] == 255)
            img.paste(band.crop((0, margin, out_w, margin + min(rows, out_h - top))), (0, top))
    img.info["dpi"] = (dpi, dpi)
    return img


def page_png(drawing: Drawing) -> bytes:
    """The drawing as a PNG file at ``png_file``'s own scale, or ``LONGEST_PX`` along its longer
    side when that would be over the limit, as a floor plan at real size is.

    Parameters
    ----------
    drawing
        The drawing; its ``view`` is the area drawn.

    Returns
    -------
    bytes
        The file.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Rect
    >>> room = Drawing()  # 9 by 6 m, in mm
    >>> data = page_png(room.add(Rect(0, 0, 9000, 6000)).fit(0))
    >>> int.from_bytes(data[16:20], "big"), int.from_bytes(data[20:24], "big")
    (4000, 2667)
    """
    _, _, w, h = drawing.view
    per_inch = 25.4 if drawing.units == "mm" else 1.0
    if w * h * (_DPI / per_inch) ** 2 <= MAX_PIXELS:
        return png_file(drawing)
    return png_file(drawing, width_px=max(1, round(LONGEST_PX * w / max(w, h))))


def png_file(drawing: Drawing, dpi: float = _DPI, theme: dict[str, Style] | None = None,
             background: str | None = "#ffffff", supersample: int = 2, font: str | None = None,
             width_px: int | None = None, *, compress_level: int = 6, optimize: bool = False,
             palette: bool = False, text: dict[str, str] | None = None,
             design: Any = None) -> bytes:  # fmt: skip
    """The drawing as the bytes of a PNG file. The first parameters are those of
    ``to_image``; the rest say how the file is compressed.

    Parameters
    ----------
    compress_level
        zlib's level, 0 (none, fastest) to 9 (smallest, slowest). The default, 6, writes a
        23-sheet set about 2.5 times faster than ``optimize`` for files 1% larger.
    optimize
        Search harder for the smallest file: about as small as level 9, and slow.
    palette
        Reduce the image to 256 colors first. A line drawing on an opaque page looks the same
        in about a third of the bytes (its page color is kept exactly); translucent fills and
        gradients may band, and a transparent page (``background=None``) is approximated more
        coarsely, so look before using it for those.
    text
        Text fields to write in the file, by keyword: ``Title``, ``Author``, ``Copyright``,
        ``Description``, ``Software`` and the rest of the PNG standard's (as ``iTXt``, so any
        character is kept).
    design
        The design the drawing was made from, to embed in the file: a model
        ``ictdesign.serialize`` writes, or a list of them. ``draw.embed.read_design`` opens the
        PNG as a design again. It says more than the picture shows, so nothing is embedded
        unless given; ``draw.embed.strip_design`` takes it out of a copy to share.

    Raises
    ------
    ValueError
        ``compress_level`` is not 0 to 9, or as ``to_image``.
    """
    import io

    if not 0 <= compress_level <= 9:
        raise PngError(f"compress_level must be 0 to 9, not {compress_level}.")
    img = to_image(
        drawing,
        dpi,
        theme=theme,
        background=background,
        supersample=supersample,
        font=font,
        width_px=width_px,
    )
    if palette:
        from PIL import Image

        alpha_min, _ = img.getchannel("A").getextrema()
        if alpha_min == 255:  # an opaque page: median cut keeps it exact
            img = img.convert("RGB").quantize(256, method=Image.Quantize.MEDIANCUT,
                                              dither=Image.Dither.NONE)  # fmt: skip
        else:  # the only method Pillow has for transparency
            img = img.quantize(256, method=Image.Quantize.FASTOCTREE)
    info = None
    if text:
        from PIL.PngImagePlugin import PngInfo

        info = PngInfo()
        for key, value in text.items():
            info.add_itxt(key, value)
    buffer = io.BytesIO()
    img.save(buffer, "PNG", dpi=(dpi, dpi), compress_level=compress_level, optimize=optimize,
             pnginfo=info)  # fmt: skip
    if design is not None:
        from .embed import into_png

        return into_png(buffer.getvalue(), design)
    return buffer.getvalue()


def png_files(drawings: list[Drawing], workers: int | None = None, **options: Any) -> list[bytes]:
    """PNG files of many drawings, such as a sheet set's pages, in their order.

    Drawing a page is independent of the others and takes the processor, so they are drawn
    in ``workers`` processes at once (the number of processors by default); ``workers=1``
    draws them one after another in this process. ``options`` are ``png_file``'s.

    Run from a script, the calling code must sit under ``if __name__ == "__main__":``, as for
    any use of worker processes, so the workers can import the script without running it.

    Parameters
    ----------
    drawings
        The drawings, in order.
    workers
        How many processes to draw in; the number of processors by default.
    **options
        Options for ``png_file``.

    Returns
    -------
    list[bytes]
        Each PNG file's bytes, in order.

    Examples
    --------
    >>> from ictdesign.draw import Drawing, Rect
    >>> pages = [Drawing().add(Rect(0, 0, 10, 10, fill="#000")).fit(1) for _ in range(2)]
    >>> [f[:4] for f in png_files(pages, workers=1, dpi=72)]
    [b'\\x89PNG', b'\\x89PNG']
    """
    _pillow()
    import os

    drawings = list(drawings)
    # process_cpu_count (Python 3.13) counts only the CPUs this process may use.
    cpu_count = getattr(os, "process_cpu_count", os.cpu_count)
    count = min(len(drawings), workers or cpu_count() or 1)
    if count <= 1:
        return [png_file(d, **options) for d in drawings]
    from concurrent.futures import ProcessPoolExecutor
    from functools import partial

    with ProcessPoolExecutor(count) as pool:
        return list(pool.map(partial(_png_file, options), drawings))


def _png_file(options: dict, drawing: Drawing) -> bytes:
    """``png_file`` with its options first, for a worker process."""
    return png_file(drawing, **options)


@functools.lru_cache(maxsize=4)
def _decoded(data: bytes):
    from PIL import Image

    try:
        with Image.open(io.BytesIO(data)) as img:
            return img.convert("RGBA")
    except OSError as e:
        raise PngError(f"A picture in the drawing is damaged: {e}") from e


def _paste(img, op: ImageOp, t: Transform, box: tuple[int, int, int, int]) -> None:
    """A picture drawn on ``img`` within ``box``, which holds it; ``t`` takes its coordinates to
    the image's pixels."""
    from PIL import Image

    src = _decoded(op.data)
    across = math.hypot(*t.vector(op.w / src.width, 0))  # how large one of its pixels is here
    down = math.hypot(*t.vector(0, op.h / src.height))
    if across <= 0 or down <= 0:
        return
    by = max(1, int(1 / across)), max(1, int(1 / down))
    if max(by) > 1:  # many of its pixels to one here: their average, not one of them
        src = src.reduce(by)
    sx, sy = src.width / op.w, src.height / op.h
    back = (Transform(sx, 0, 0, sy, -op.x * sx, -op.y * sy) @ t.inverse()
            @ Transform.translate(*box[:2]))  # fmt: skip
    size = box[2] - box[0], box[3] - box[1]
    drawn = src.transform(size, Image.Transform.AFFINE,
                          (back.a, back.c, back.e, back.b, back.d, back.f),
                          resample=Image.Resampling.BICUBIC)  # fmt: skip
    img.alpha_composite(drawn, box[:2])


def _turned(font, row: str, anchor: str, angle: float):
    """A label's coverage turned ``angle`` degrees counter-clockwise (an ``L`` image), and
    where its anchor point is in it. Only the label's own box is drawn and turned; a quarter
    turn is exact."""
    from PIL import Image, ImageDraw

    x0, y0, x1, y1 = font.getbbox(row, anchor=anchor)
    label = Image.new("L", (max(1, x1 - x0), max(1, y1 - y0)), 0)
    ImageDraw.Draw(label).text((-x0, -y0), row, font=font, fill=255, anchor=anchor)
    ax, ay = -x0, -y0  # the anchor point, in the label's own pixels
    quarter = round(angle / 90)
    if abs(angle - 90 * quarter) < 0.01:
        w, h = label.size
        for _ in range(quarter % 4):  # each a quarter turn counter-clockwise
            label = label.transpose(Image.Transpose.ROTATE_90)
            ax, ay, w, h = ay, w - ax, h, w
        return label, (ax, ay)
    w, h = label.size
    turned = label.rotate(angle, resample=Image.Resampling.BICUBIC, expand=True)
    c, s = math.cos(math.radians(angle)), math.sin(math.radians(angle))
    dx, dy = ax - w / 2, ay - h / 2  # y down: counter-clockwise on the page
    return turned, (turned.width / 2 + c * dx + s * dy, turned.height / 2 - s * dx + c * dy)


def _shrink(img, factor: int, opaque: bool):
    """``img`` made ``factor`` times smaller, each pixel the average of the ``factor`` ×
    ``factor`` it covers: as smooth as a Lanczos filter for a drawing at 2 or 3 times, and
    several times faster. On a see-through page they are weighted by their alpha, so the edges
    of what is drawn keep their color."""
    if factor == 1:
        return img
    if opaque:
        return img.convert("RGB").reduce(factor).convert("RGBA")
    return img.convert("RGBa").reduce(factor).convert("RGBA")


def _rgba(color: str, opacity: float | None = None) -> tuple[int, int, int, int]:
    c = hex6(color)[1:]
    alpha = 255 if opacity is None else round(255 * max(0.0, min(1.0, opacity)))
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16), alpha


def _dashes(pts, on: float, off: float) -> list[list[tuple[float, float]]]:
    """A polyline cut into dashes ``on`` long with gaps ``off`` long, in pixels."""
    return _pattern(pts, [on, off])


def _pattern(pts, lengths) -> list[list[tuple[float, float]]]:
    """A polyline cut into runs by ``lengths`` in pixels, repeated: a dash, a gap, a dash, ….
    A repeat under half a pixel can't be drawn, and the line is drawn whole."""
    if len(lengths) % 2:
        lengths = [*lengths, *lengths]  # an odd count alternates on the repeat, as in SVG
    if sum(lengths) < 0.5:
        return [list(pts)]
    steps = itertools.cycle(lengths)
    runs: list[list[tuple[float, float]]] = []
    drawing, left = True, next(steps)
    current = [pts[0]]
    for (x0, y0), (x1, y1) in itertools.pairwise(pts):
        seg = math.hypot(x1 - x0, y1 - y0)
        pos = 0.0
        while seg - pos > left:
            pos += left
            p = (x0 + (x1 - x0) * pos / seg, y0 + (y1 - y0) * pos / seg)
            if drawing:
                current.append(p)
                runs.append(current)
            else:
                current = [p]
            drawing = not drawing
            left = next(steps)
        left -= seg - pos
        if drawing:
            current.append((x1, y1))
    if drawing and len(current) > 1:
        runs.append(current)
    return runs
