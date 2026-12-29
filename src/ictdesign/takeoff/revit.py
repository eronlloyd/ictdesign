"""Synthetic sheets that look like a vector PDF exported from Revit, with a known answer, for
testing the takeoff (#717).

``revit_sheet(seed)`` designs a made-up telecom room as a native ``spaces.floor.Layout`` and
plots it the way a Revit sheet arrives from another firm: every line its own stroke, in no
useful order, with nothing that says what it belongs to. What is imitated:

* **no structure**: no layers, no object ids, no part map, no marked content;
* **line weights by pen and view scale** (``data/takeoff.toml``), with gray for halftone;
* **hidden lines removed**: the floor pattern stops at the equipment that covers it;
* **broken and doubled lines**: a line may come in pieces, dashes are strokes of their own,
  and the shared side of two racks is drawn twice;
* **curves as short straight pieces**, and coordinates rounded to the plotter's grid;
* **a sheet of several views**: the plan, a rack elevation at another scale and a legend not
  to scale, each with its view title, beside a title block that says ``As indicated``;
* **annotation**: rack tags, a room tag, dimension strings with tick marks and a graphic scale;
* **look-alikes**: a UPS with exactly a rack's footprint, a column, a cooling unit and an
  overhead tray crossing the racks.

``rotate`` turns the page with the PDF's own ``/Rotate``, ``text="outlines"`` writes the
lettering as filled shapes (as some PDF printers do, so no word can be read) and
``print_scale=0.5`` plots a half-size set, whose scale text is then wrong. How this differs
from a real export is in the guide *Recreate a drawing from a PDF*: no real Revit file was
measured to make it.

The same seed gives the same bytes; ``VERSION`` changes whenever it would not. Everything on
the sheet is made up, and the sheet says so. It credits ictdesign.dev and carries the notice
"© <year> ictdesign.dev · CC BY 4.0". Needs ``ictdesign[pdf,markups]``.

>>> s = revit_sheet(3)
>>> len(s.layout.racks), s.scale, s.planted
(6, '3/8" = 1\\'-0"', ('front',))
>>> s.pdf[:5]
b'%PDF-'
"""

import io
import math
import random
from dataclasses import dataclass
from itertools import pairwise

from ..data import rows
from ..draw.partmap import Page, Part, PartMap, View
from ..draw.sheets import Scale, paper, scale, scale_bar
from ..draw.text import FONT_FILE, text_width
from ..errors import ICTDesignError
from ..spaces.floor import Floor, Keepout, Layout, Pathway, PlacedRack, rect
from ..spaces.racks import Rack, rack_type
from ..spaces.walls import WallOpening

__all__ = ["PROBLEMS", "VERSION", "RevitSheet", "RevitSheetError", "revit_sheet"]

VERSION = 2  # bump whenever the same seed would give a different sheet or answer
ELEVATION_MM = 2000  # the height of the racks in the elevation, the rack type's own

Point = tuple[float, float]
Box = tuple[float, float, float, float]

# What the seed may plant: racks too close to the wall in front of them, a workbench in front
# of two racks, or too little room behind the row.
PROBLEMS = ("front", "blocked", "rear")

PT = 72 / 25.4  # points in a mm
RACK_W_MM, RACK_D_MM = 600.0, 1070.0
WALL_MM = 150.0
_BLACK, GRAY = 0.0, 0.5
_PLOT_DPI = 600  # the grid coordinates are rounded to
_TURN = {"south": "west", "west": "north", "north": "east", "east": "south"}  # 90° clockwise


class RevitSheetError(ICTDesignError):
    """A sheet the generator can't make."""


@dataclass(frozen=True, slots=True)
class RevitSheet:
    """A synthetic Revit-style sheet: the ``seed`` and ``version`` it came from, the ``pdf``,
    the plan's ``scale`` as the sheet states it and its true ``ratio`` on this print, the
    answer as a native ``layout`` (mm, the room's northwest corner at 0, 0) with the overhead
    tray (its height is not on the sheet) and the door (``openings``), the ``example`` (the box
    of the legend's rack symbol on the upright sheet, mm from its top left, y down; its front
    faces south) and a ``part_map`` of every object's box, which the PDF itself does not
    carry."""

    seed: int
    version: int
    pdf: bytes
    sheet: str
    scale: str
    ratio: float
    layout: Layout
    openings: tuple[WallOpening, ...]
    example: Box
    part_map: PartMap
    planted: tuple[str, ...]
    notice: str


@dataclass(frozen=True, slots=True)
class _Stroke:
    a: Point
    b: Point
    width: float
    gray: float


def _box(x: float, y: float, w: float, h: float) -> list[tuple[Point, Point]]:
    a, b, c, d = (x, y), (x + w, y), (x + w, y + h), (x, y + h)
    return [(a, b), (b, c), (c, d), (d, a)]


# Each symbol in its own frame: mm, front to the south, its corner at 0, 0.


def _rack_symbol() -> list[tuple[Point, Point]]:
    w, d = RACK_W_MM, RACK_D_MM
    return [*_box(0, 0, w, d), ((0, d - 60), (w, d - 60)), ((0, 40), (w, 40)),
            ((w - 120, d - 60), (w - 120, d)), ((w - 60, d - 60), (w - 60, d))]  # fmt: skip


def _ups_symbol() -> list[tuple[Point, Point]]:
    w, d = RACK_W_MM, RACK_D_MM
    return [*_box(0, 0, w, d), ((0, 0), (w, d)), ((w, 0), (0, d))]


def _cooler_symbol() -> list[tuple[Point, Point]]:
    return [*_box(0, 0, 900, 800), *_box(80, 80, 740, 640), ((80, 400), (820, 400))]


def _bench_symbol() -> list[tuple[Point, Point]]:
    return [*_box(0, 0, 1200, 750), ((0, 60), (1200, 60))]


_SYMBOLS = {"rack": _rack_symbol, "ups": _ups_symbol, "cooler": _cooler_symbol,
            "workbench": _bench_symbol}  # fmt: skip
_SIZES = {"rack": (RACK_W_MM, RACK_D_MM), "ups": (RACK_W_MM, RACK_D_MM), "cooler": (900.0, 800.0),
          "workbench": (1200.0, 750.0), "column": (300.0, 300.0)}  # fmt: skip


@dataclass(frozen=True, slots=True)
class _Item:
    """An object of the design: its id, kind and symbol frame (the corner it is placed at)."""

    id: str
    kind: str
    x: float
    y: float

    @property
    def size(self) -> Point:
        return _SIZES[self.kind]


def _design(rng: random.Random, planted: set[str]):
    """The room before it is turned: width, depth, the objects and the door's near jamb."""
    n = rng.randint(3, 6)
    rear = 450.0 if "rear" in planted else float(rng.choice((750, 900)))
    if "front" in planted:
        front = 700.0
    else:
        front = 1350.0 if "blocked" in planted else float(rng.choice((1200, 1500, 1800)))
    width = 4300.0 + n * RACK_W_MM
    depth = rear + RACK_D_MM + front
    row_x = 900.0
    row_end = row_x + n * RACK_W_MM
    items = [_Item(f"A{i + 1:02d}", "rack", row_x + i * RACK_W_MM, rear) for i in range(n)]
    items += [
        _Item("UPS-1", "ups", row_end + 900, rear),
        _Item("COL-1", "column", width - 700, 300),
        _Item("CRAC-1", "cooler", width - 900, depth - 800),
    ]
    if "blocked" in planted:
        items.append(_Item("BENCH-1", "workbench", row_x, depth - 750))
    return width, depth, items, row_end + 1000.0


def _turned(p: Point, turns: int, width: float, depth: float) -> Point:
    """A point of the room turned clockwise by quarter turns, the room's corner kept at 0, 0."""
    x, y = p
    w, d = width, depth
    for _ in range(turns):
        x, y = d - y, x
        w, d = d, w
    return x, y


def _length_text(mm: float, imperial: bool) -> str:
    """A dimension as Revit writes it by default: feet and fractional inches, or whole mm."""
    if not imperial:
        return f"{mm:.0f}"
    eighths = round(mm / 25.4 * 8)
    feet, rest = divmod(eighths, 96)
    inches, part = divmod(rest, 8)
    if part:
        k = math.gcd(part, 8)
        return f"{feet}' - {inches} {part // k}/{8 // k}\""
    return f"{feet}' - {inches}\""


class _Plot:
    """The strokes, fills and lettering of a sheet: mm on the upright sheet, y down."""

    def __init__(self, rng: random.Random):
        self.rng = rng
        self.strokes: list[_Stroke] = []
        self.fills: list[tuple[tuple[Point, ...], float]] = []
        self.words: list[tuple[str, float, float, float, float]] = []

    def line(self, a: Point, b: Point, width: float, gray: float = _BLACK, *,
             rough: bool = True) -> None:  # fmt: skip
        """A line, sometimes in two or three pieces and sometimes drawn twice."""
        cuts = [0.0, 1.0]
        if rough and math.dist(a, b) > 4 and self.rng.random() < 0.3:
            cuts += [self.rng.uniform(0.15, 0.85) for _ in range(self.rng.randint(1, 2))]
            cuts.sort()
        at = [(a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t) for t in cuts]
        for p, q in pairwise(at):
            self.strokes.append(_Stroke(p, q, width, gray))
        if rough and self.rng.random() < 0.05:
            self.strokes.append(_Stroke(a, b, width, gray))

    def dashed(self, a: Point, b: Point, width: float, gray: float = _BLACK, *,
               dash: float = 2.0, gap: float = 1.0) -> None:  # fmt: skip
        """A dashed line, each dash a stroke of its own."""
        length = math.dist(a, b)
        ux, uy = (b[0] - a[0]) / length, (b[1] - a[1]) / length
        t = 0.0
        while t < length:
            e = min(t + dash, length)
            self.strokes.append(_Stroke((a[0] + ux * t, a[1] + uy * t),
                                        (a[0] + ux * e, a[1] + uy * e), width, gray))  # fmt: skip
            t = e + gap

    def text(self, x: float, y: float, s: str, size: float, *, up: bool = False,
             anchor: str = "middle") -> None:  # fmt: skip
        """Lettering on its baseline at (x, y), or reading up the page. Its size is rounded to
        half a point, as Revit's own exporter is reported to do."""
        size = round(size * PT * 2) / 2 / PT
        w = text_width(s, size) * {"start": 0.0, "middle": 0.5, "end": 1.0}[anchor]
        self.words.append((s, x if up else x - w, y + w if up else y, size, 90.0 if up else 0.0))


def _pens(ratio: float) -> dict[int, float]:
    """Each pen's width in mm at a view scale: the column nearest it."""
    column = min((20, 50, 100, 200), key=lambda r: abs(math.log(r / ratio)))
    return {r["number"]: float(r[f"w{column}_mm"]) for r in rows("takeoff", "pen")}


def _hidden(a: Point, b: Point, boxes: list[Box]) -> list[tuple[Point, Point]]:
    """The pieces of a level or upright line outside every box: hidden lines removed."""
    level = abs(a[1] - b[1]) < abs(a[0] - b[0])
    k, m = (0, 1) if level else (1, 0)
    spans = [(min(a[k], b[k]), max(a[k], b[k]))]
    for bx in boxes:
        lo, hi, near, far = bx[k], bx[k + 2], bx[m], bx[m + 2]
        if not near < a[m] < far:
            continue
        spans = [s for p, q in spans for s in ((p, min(q, lo)), (max(p, hi), q)) if s[1] - s[0] > 1]
    return [((p, a[1]), (q, a[1])) if level else ((a[0], p), (a[0], q)) for p, q in spans]


def _dimensions(plot: _Plot, stops: list[float], at: float, place, level: bool,
                imperial: bool, width: float) -> None:  # fmt: skip
    """A dimension string: its line, a witness line and a tick at each stop, a text a span."""
    k = 0 if level else 1
    on = [place((s, 0.0))[0] if level else place((0.0, s))[1] for s in stops]

    def pt(u: float, v: float) -> Point:
        return (u, v) if level else (v, u)

    plot.line(pt(on[0] - 2, at), pt(on[-1] + 2, at), width)
    for u in on:
        plot.line(pt(u, at - 2), pt(u, at + 8), width)
        plot.line((pt(u, at)[0] - 1.2, pt(u, at)[1] + 1.2),
                  (pt(u, at)[0] + 1.2, pt(u, at)[1] - 1.2), width * 2, rough=False)  # fmt: skip
    for (s0, s1), (u0, u1) in zip(pairwise(stops),
                                  pairwise(on), strict=True):  # fmt: skip
        x, y = pt((u0 + u1) / 2, at - 1.0)
        plot.text(x, y, _length_text(s1 - s0, imperial), 2.4, up=k == 1)


def _title(plot: _Plot, x: float, y: float, number: str, name: str, under: str) -> None:
    """A view title: its number in a circle, a line, the name over it and the scale under."""
    r = 5.0
    ring = [(x + r * math.cos(i * math.pi / 16), y + r * math.sin(i * math.pi / 16))
            for i in range(33)]  # fmt: skip
    for a, b in pairwise(ring):
        plot.line(a, b, 0.25, rough=False)
    plot.text(x, y + 1.3, number, 3.6)
    plot.line((x + r, y), (x + r + 95, y), 0.35)
    plot.text(x + r + 2, y - 1.5, name, 4.0, anchor="start")
    if under:
        plot.text(x + r + 2, y + 4.0, under, 2.4, anchor="start")


def _title_block(plot: _Plot, w: float, h: float, seed: int, text_notice: str) -> None:
    for a, b in _box(12, 12, w - 24, h - 24):
        plot.line(a, b, 0.7)
    x = w - 92
    plot.line((x, 12), (x, h - 12), 0.5)
    for y in (90, 200, 330, 420, 480, 520):
        plot.line((x, y), (w - 12, y), 0.25)
    cx = x + 40
    plot.text(cx, 50, "MADE-UP FIRM", 6)
    plot.text(cx, 62, "SYNTHETIC DRAWING", 3)
    plot.text(cx, 68, "NOT FOR CONSTRUCTION", 3)
    plot.text(cx, 230, f"SYNTHETIC BUILDING {seed}", 4)
    plot.text(cx, 360, "ENLARGED TELECOM PLANS", 4)
    for y, k, v in ((440, "Project number", f"SYN-{seed}"), (446, "Date", "2026-12-22"),
                    (452, "Drawn by", "Author"), (458, "Checked by", "Checker")):  # fmt: skip
        plot.text(x + 4, y, k, 2.2, anchor="start")
        plot.text(x + 40, y, v, 2.2, anchor="start")
    plot.text(cx, 505, "T-401", 10)
    plot.text(x + 4, 530, "Scale", 2.2, anchor="start")
    plot.text(x + 40, 530, "As indicated", 2.2, anchor="start")
    plot.text(cx, h - 18, text_notice, 2.0)


def _symbol(plot: _Plot, segs, place, width: float) -> None:
    for a, b in segs:
        plot.line(place(a), place(b), width)


def _elevation(plot: _Plot, x: float, y: float, s: Scale) -> None:
    """Two racks from the front, at a scale of their own: boxes that are not racks in plan."""
    pens, k = _pens(s.ratio), 1 / s.ratio
    for i in range(2):
        x0 = x + i * 600 * k
        for a, b in _box(x0, y, 600 * k, ELEVATION_MM * k):
            plot.line(a, b, pens[2])
        for u in range(0, 43, 6):
            yy = y + (60 + u * 44.45) * k
            plot.line((x0 + 58 * k, yy), (x0 + 542 * k, yy), pens[1])
        plot.text(x0 + 300 * k, y - 2, f"A{i + 1:02d}", 2.4)
    plot.line((x - 10, y + ELEVATION_MM * k), (x + 1200 * k + 10, y + ELEVATION_MM * k), pens[5])


def _write(plot: _Plot, size: Point, *, rotate: int, text: str, print_scale: float,
           title: str, text_notice: str) -> bytes:  # fmt: skip
    """The PDF: strokes in no useful order, on a page turned by ``/Rotate``."""
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.pdfgen.canvas import Canvas

    from ..draw.pdf import CREDIT

    w, h = size[0] * PT * print_scale, size[1] * PT * print_scale
    grid = 72 / _PLOT_DPI

    def page(p: Point, snap: bool = True) -> Point:
        x, y = p[0] * PT * print_scale, h - p[1] * PT * print_scale
        x, y = {0: (x, y), 90: (h - y, x), 180: (w - x, h - y), 270: (y, w - x)}[rotate]
        return (round(x / grid) * grid, round(y / grid) * grid) if snap else (x, y)

    buffer = io.BytesIO()
    c = Canvas(buffer, pagesize=(w, h), invariant=1)  # it swaps them for a turned page
    c.setCreator(CREDIT)
    c.setProducer(CREDIT)
    c.setTitle(title)
    c.setSubject("Synthetic sheet in the style of a Revit export; not made with Revit")
    c.setKeywords(text_notice)
    c.setPageRotation(rotate)
    for poly, gray in plot.fills:
        c.setFillGray(gray)
        path = c.beginPath()
        path.moveTo(*page(poly[0]))
        for p in poly[1:]:
            path.lineTo(*page(p))
        path.close()
        c.drawPath(path, stroke=0, fill=1)
    strokes = list(plot.strokes)
    plot.rng.shuffle(strokes)
    look = None
    for s in strokes:
        if look != (s.width, s.gray):
            look = (s.width, s.gray)
            c.setLineWidth(s.width * PT * print_scale)
            c.setStrokeGray(s.gray)
        c.line(*page(s.a), *page(s.b))
    c.setFillGray(_BLACK)
    face = "ICTDrawing"
    if text == "font":
        pdfmetrics.registerFont(TTFont(face, FONT_FILE))
    glyphs = _glyphs() if text == "outlines" else None
    for word, x, y, size_mm, angle in plot.words:
        at = page((x, y), snap=False)
        turn = angle + {0: 0, 90: 90, 180: 180, 270: 270}[rotate]
        size_pt = size_mm * PT * print_scale
        c.saveState()
        c.translate(*at)
        c.rotate(turn)
        if glyphs is None:
            c.setFont(face, size_pt)
            c.drawString(0, 0, word)
        else:
            _outlined(c, glyphs, word, size_pt)
        c.restoreState()
    c.showPage()
    c.save()
    return buffer.getvalue()


def _glyphs():
    """A function that gives a character's outline in ems, from the bundled font."""
    import ctypes
    from functools import cache
    from pathlib import Path

    import pypdfium2
    import pypdfium2.raw as raw

    data = Path(FONT_FILE).read_bytes()
    doc = pypdfium2.PdfDocument.new()
    held = (ctypes.c_uint8 * len(data)).from_buffer_copy(data)
    font = raw.FPDFText_LoadFont(doc.raw, held, len(data), raw.FPDF_FONT_TRUETYPE, 1)

    @cache
    def outline(ch: str) -> tuple[tuple[int, float, float], ...]:
        assert held is not None and doc.raw  # both must outlive the font
        path = raw.FPDFFont_GetGlyphPath(font, ord(ch), 1.0)
        out = []
        for i in range(raw.FPDFGlyphPath_CountGlyphSegments(path) if path else 0):
            seg = raw.FPDFGlyphPath_GetGlyphPathSegment(path, i)
            x, y = ctypes.c_float(), ctypes.c_float()
            raw.FPDFPathSegment_GetPoint(seg, x, y)
            out.append((raw.FPDFPathSegment_GetType(seg), x.value, y.value))
        return tuple(out)

    return outline


def _outlined(c, glyphs, s: str, size_pt: float) -> None:
    """A word as filled shapes: nothing on the page says which letters they are."""
    at = 0.0
    k = 1.0
    for ch in s:
        path, curve = c.beginPath(), []
        drawn = False
        for kind, x, y in glyphs(ch):
            p = (at + x * k * size_pt, y * k * size_pt)
            if kind == 2:
                path.moveTo(*p)
                drawn = True
            elif kind == 0:
                path.lineTo(*p)
            else:
                curve.append(p)
                if len(curve) == 3:
                    path.curveTo(*curve[0], *curve[1], *curve[2])
                    curve = []
        if drawn:
            c.drawPath(path, stroke=0, fill=1)
        at += text_width(ch, size_pt)


def revit_sheet(seed: int, *, problems: tuple[str, ...] | None = None, rotate: int | None = None,
                text: str = "font", print_scale: float = 1.0) -> RevitSheet:  # fmt: skip
    """A synthetic telecom room sheet in the style of a Revit export, the same for the same
    ``seed``.

    Parameters
    ----------
    seed
        The seed; the generator draws only from its own ``random.Random(seed)``.
    problems
        Which ``PROBLEMS`` to plant; none or one of them, chosen by the seed, when None.
        ``"front"`` and ``"blocked"`` can't both be planted.
    rotate
        The page's ``/Rotate``: 0, 90, 180 or 270; chosen by the seed when None.
    text
        ``"font"`` for lettering a reader can extract, ``"outlines"`` for filled shapes.
    print_scale
        The size of the print: 0.5 for a half-size set.

    Returns
    -------
    RevitSheet
        The PDF and its answer.

    Raises
    ------
    RevitSheetError
        For an unknown problem, a turn that isn't a quarter turn, an unknown ``text`` or a
        ``print_scale`` that isn't above 0.
    """
    from ..refsheets.layout import notice

    rng = random.Random(seed)
    pick = rng.choice(("", *PROBLEMS))
    turn = rng.choice((0, 90, 270))
    planted = {pick} - {""} if problems is None else set(problems)
    if planted - set(PROBLEMS) or {"front", "blocked"} <= planted:
        raise RevitSheetError(f"Plant any of {', '.join(PROBLEMS)}, and not both front and "
                              f"blocked; not {', '.join(sorted(planted))}.")  # fmt: skip
    rotate = turn if rotate is None else rotate
    if rotate not in (0, 90, 180, 270):
        raise RevitSheetError(f"A page turns by 0, 90, 180 or 270 degrees, not {rotate}.")
    if text not in ("font", "outlines"):
        raise RevitSheetError(f"Text is 'font' or 'outlines', not {text!r}.")
    if not print_scale > 0:
        raise RevitSheetError(f"A print scale is above 0, not {print_scale:g}.")

    text_notice = notice()
    imperial = rng.random() < 0.6
    s = scale(rng.choice(('1/2" = 1\'-0"', '3/8" = 1\'-0"')) if imperial
              else rng.choice(("1:20", "1:25")))  # fmt: skip
    other = scale('3/4" = 1\'-0"' if imperial else "1:10")
    width, depth, items, jamb = _design(rng, planted)
    turns = rng.randint(0, 3)
    sheet_w, sheet_h = paper("ARCH D").width_mm, paper("ARCH D").height_mm
    pens, k = _pens(s.ratio), 1 / s.ratio
    ox, oy = 70.0, 70.0  # the room's inside corner on the sheet
    room_w, room_d = (width, depth) if turns % 2 == 0 else (depth, width)
    plot = _Plot(rng)

    def place(p: Point) -> Point:
        return ox + p[0] * k, oy + p[1] * k

    def turned(p: Point) -> Point:
        return _turned(p, turns, width, depth)

    def turned_box(x: float, y: float, w: float, h: float) -> Box:
        (ax, ay), (bx, by) = turned((x, y)), turned((x + w, y + h))
        return min(ax, bx), min(ay, by), max(ax, bx), max(ay, by)

    boxes = {i.id: turned_box(i.x, i.y, *i.size) for i in items}

    # The door, on the wall the row faces, before the turn: from ``jamb``, hinged at its far end.
    door_w = 900.0
    door = turned_box(jamb, depth, door_w, WALL_MM)
    # Walls: both faces on the cut pen with the door cut out, a finish line, a diagonal hatch.
    t = WALL_MM
    faces = (
        [(0, 0), (room_w, 0), (room_w, room_d), (0, room_d)],
        [(-t, -t), (room_w + t, -t), (room_w + t, room_d + t), (-t, room_d + t)],
        [(-16, -16), (room_w + 16, -16), (room_w + 16, room_d + 16), (-16, room_d + 16)],
    )
    gap = (door[0] - 1, door[1] - 1, door[2] + 1, door[3] + 1)
    for n, face in enumerate(faces):
        for a, b in zip(face, face[1:] + face[:1], strict=True):
            for p, q in _hidden(a, b, [gap]):
                plot.line(place(p), place(q), pens[1] if n == 2 else pens[5])
    if door[2] - door[0] > door[3] - door[1]:
        jambs = [((x, door[1]), (x, door[3])) for x in (door[0], door[2])]
    else:
        jambs = [((door[0], y), (door[2], y)) for y in (door[1], door[3])]
    for a, b in jambs:
        plot.line(place(a), place(b), pens[5])
    for band in ((-t, -t, room_w + t, 0), (-t, room_d, room_w + t, room_d + t),
                 (-t, 0, 0, room_d), (room_w, 0, room_w + t, room_d)):  # fmt: skip
        _hatch(plot, band, gap, place, pens[1])
    hinge, closed = (jamb, depth + t), (jamb + door_w, depth + t)
    swing = [turned((hinge[0] + door_w * math.cos(i * math.pi / 32),
                     hinge[1] + door_w * math.sin(i * math.pi / 32)))
             for i in range(17)]  # fmt: skip
    for a, b in pairwise(swing):
        plot.line(place(a), place(b), pens[1], rough=False)
    leaf = [
        turned(p)
        for p in (
            (hinge[0], hinge[1]),
            (hinge[0], hinge[1] + door_w),
            (hinge[0] + 45, hinge[1] + door_w),
            (hinge[0] + 45, hinge[1]),
        )
    ]
    for a, b in zip(leaf, leaf[1:] + leaf[:1], strict=True):
        plot.line(place(a), place(b), pens[3])

    # The floor's tile pattern, in halftone, hidden under everything that stands on it.
    covers = list(boxes.values())
    for i in range(1, int(room_w // 600) + 1):
        for a, b in _hidden((i * 600.0, 0), (i * 600.0, room_d), covers):
            plot.line(place(a), place(b), pens[1], GRAY)
    for j in range(1, int(room_d // 600) + 1):
        for a, b in _hidden((0, j * 600.0), (room_w, j * 600.0), covers):
            plot.line(place(a), place(b), pens[1], GRAY)

    for i in items:
        if i.kind == "column":
            x0, y0, x1, y1 = boxes[i.id]
            for a, b in _box(x0, y0, x1 - x0, y1 - y0):
                plot.line(place(a), place(b), pens[5])
            _hatch(plot, boxes[i.id], (0, 0, 0, 0), place, pens[1])
            continue

        def on_plan(p: Point, i=i) -> Point:
            return place(turned((i.x + p[0], i.y + p[1])))

        _symbol(plot, _SYMBOLS[i.kind](), on_plan, pens[2])
        x0, y0, x1, y1 = boxes[i.id]
        cx, cy = place(((x0 + x1) / 2, (y0 + y1) / 2))
        plot.text(cx, cy + 0.9, i.id, 2.4)

    # An overhead ladder tray over the row, dashed.
    row = next(i for i in items if i.kind == "rack")
    mid = row.y + RACK_D_MM / 2
    for off in (-150, 150):
        plot.dashed(place(turned((300, mid + off))), place(turned((width - 1200, mid + off))),
                    pens[2])  # fmt: skip
    for i in range(int((width - 1500) // 300)):
        x = 450 + i * 300
        plot.dashed(place(turned((x, mid - 150))), place(turned((x, mid + 150))), pens[1])

    rack_box = [boxes[i.id] for i in items if i.kind == "rack"]
    xs = sorted({0.0, min(b[0] for b in rack_box), max(b[2] for b in rack_box), room_w})
    ys = sorted({0.0, min(b[1] for b in rack_box), max(b[3] for b in rack_box), room_d})
    _dimensions(plot, xs, oy - t * k - 12, place, True, imperial, 0.13)
    _dimensions(plot, ys, ox - t * k - 12, place, False, imperial, 0.13)
    tx, ty = place((room_w / 2, room_d + t))
    plot.text(tx, ty + 55, "TELECOM ROOM 1A-104", 3.2)
    below = oy + (room_d + t) * k + 85
    if below > sheet_h - 60:
        raise RevitSheetError("The room doesn't fit the sheet at this scale.")
    _title(plot, 40, below, "1", "ENLARGED TELECOM ROOM PLAN", s.label)
    for shape in scale_bar(s, 160, below - 2, units="in" if imperial else "mm"):
        _bar(plot, shape)

    ex = 560.0
    _elevation(plot, ex + 20, 60, other)
    _title(plot, ex, 60 + 2000 / other.ratio + 25, "2", "RACK ELEVATIONS", other.label)
    lx, ly = ex + 5, 360.0
    legend = {"rack": "42U EQUIPMENT CABINET", "ups": "UPS", "cooler": "COOLING UNIT"}
    plot.text(lx - 5, ly - 8, "LEGEND", 4.0, anchor="start")
    parts = []
    for kind, label in legend.items():

        def in_legend(p: Point, ly=ly) -> Point:
            return lx + p[0] * k, ly + p[1] * k

        _symbol(plot, _SYMBOLS[kind](), in_legend, pens[2])
        w, d = _SIZES[kind]
        parts.append(Part(f"legend-{kind}", kind, (lx, ly, w * k, d * k), label))
        plot.text(lx + 60, ly + d * k / 2, label, 2.4, anchor="start")
        ly += d * k + 10
    _title_block(plot, sheet_w, sheet_h, seed, text_notice)

    facing = "south"
    for _ in range(turns):
        facing = _TURN[facing]
    model = rack_type("generic-cabinet-42u-600x1070")
    floor = Floor("Telecom room 1A-104", rect(0, 0, room_w, room_d))
    floor.keepouts = [Keepout(i.id, rect(b[0], b[1], b[2] - b[0], b[3] - b[1]),
                              "column" if i.kind == "column" else "equipment")
                      for i in items if i.kind != "rack" for b in [boxes[i.id]]]  # fmt: skip
    layout = Layout(floor, name="Telecom room 1A-104")
    layout.racks = [PlacedRack(Rack(model, name=i.id), boxes[i.id][0], boxes[i.id][1], facing)
                    for i in items if i.kind == "rack"]  # fmt: skip
    ends = sorted((turned((300, mid)), turned((width - 1200, mid))))
    layout.pathways = [Pathway("Tray 1", tuple(ends), width_mm=300.0, elevation_mm=2300.0,
                               carrier="ladder")]  # fmt: skip
    opening = _opening(floor.outline, door, turned(hinge), turned(closed))

    ps = print_scale
    parts += [Part(i.id, i.kind, _sheet_box(boxes[i.id], place), i.id, "1") for i in items]
    parts = [Part(p.id, p.kind, _scaled(p.box_mm, ps), p.title, p.view)
             for p in parts]  # fmt: skip
    plan_box = (ox - t * k, oy - t * k, (room_w + 2 * t) * k, (room_d + 2 * t) * k)
    view = View("1", _scaled(plan_box, ps),
                s.label, s.ratio / ps, (k * ps, 0.0, 0.0, k * ps, ox * ps, oy * ps),
                "Enlarged telecom room plan")  # fmt: skip
    pmap = PartMap((Page(0, "T-401", (sheet_w * ps, sheet_h * ps), (view,), tuple(parts)),))
    pdf = _write(plot, (sheet_w, sheet_h), rotate=rotate, text=text, print_scale=ps,
                 title=f"Synthetic building {seed} · T-401", text_notice=text_notice)  # fmt: skip
    example = next(p.box_mm for p in parts if p.id == "legend-rack")
    return RevitSheet(seed, VERSION, pdf, "T-401", s.label, s.ratio / ps, layout, (opening,),
                      example, pmap, tuple(p for p in PROBLEMS if p in planted),
                      text_notice)  # fmt: skip


def _scaled(b: Box, by: float) -> Box:
    x, y, w, h = (round(v * by, 3) for v in b)
    return x, y, w, h


def _sheet_box(b: Box, place) -> Box:
    (x0, y0), (x1, y1) = place((b[0], b[1])), place((b[2], b[3]))
    return x0, y0, x1 - x0, y1 - y0


def _bar(plot: _Plot, shape) -> None:
    """A piece of the graphic scale: a block or a label."""
    from ..draw import Rect
    from ..draw.drawing import INK

    if isinstance(shape, Rect):
        for a, b in _box(shape.x, shape.y, shape.w, shape.h):
            plot.line(a, b, 0.18, rough=False)
        if shape.fill == INK:
            plot.fills.append((tuple(a for a, _ in _box(shape.x, shape.y, shape.w, shape.h)),
                               _BLACK))  # fmt: skip
        return
    anchor = shape.anchor or "middle"
    plot.text(shape.x, shape.y + shape.size * 0.36, shape.text, shape.size, anchor=anchor)


def _hatch(plot: _Plot, box: Box, gap: Box, place, width: float) -> None:
    """A 45° hatch in a box, each line a stroke, stopping at ``gap``."""
    x0, y0, x1, y1 = box
    c = x0 - (y1 - y0)
    while c < x1:
        a, b = max(c, x0), min(c + y1 - y0, x1)
        if b - a > 5:
            p, q = (a, y0 + a - c), (b, y0 + b - c)
            mx, my = (p[0] + q[0]) / 2, (p[1] + q[1]) / 2
            if not (gap[0] < mx < gap[2] and gap[1] < my < gap[3]):
                plot.line(place(p), place(q), width, rough=False)
        c += 75


def _opening(outline, door: Box, hinge: Point, closed: Point) -> WallOpening:
    """The door as a native opening of the room's walls."""
    from ..spaces.walls import walls

    cx, cy = (door[0] + door[2]) / 2, (door[1] + door[3]) / 2

    def off(w) -> float:
        nx, ny = w.outward
        return abs((cx - w.start[0]) * nx + (cy - w.start[1]) * ny - WALL_MM / 2)

    def along(w, p: Point) -> float:
        dx, dy = w.end[0] - w.start[0], w.end[1] - w.start[1]
        return ((p[0] - w.start[0]) * dx + (p[1] - w.start[1]) * dy) / w.length_mm

    wall = min(walls(outline), key=off)
    a, b = along(wall, hinge), along(wall, closed)
    return WallOpening(wall.number, round(abs(a - b), 3), 2100.0, name="Door",
                       offset_mm=round(min(a, b), 3), hinge="start" if a < b else "end",
                       swing="out")  # fmt: skip
