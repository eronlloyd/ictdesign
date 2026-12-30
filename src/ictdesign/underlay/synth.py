"""A synthetic civil sheet with a proposed duct bank and a known answer, for testing the readers
and the duct bank review (#743, phases 1 and 7).

``synth(seed)`` draws a made-up street corner the way a Civil 3D plan sheet shows it: two
streets with their curbs, curb returns, centerlines, sidewalks and right-of-way, two buildings,
the existing utilities in the streets and the strips beside them (water, gas, sewer, storm and
electric, each on its own layer and labeled), and a proposed communications duct bank from one
building to the other through maintenance holes, each run with its callout (``(4) 4" PVC DUCT
BANK, 36" MIN COVER``) and each maintenance hole with its tag and size. Layers are named in the
style of the U.S. National CAD Standard (``C-ROAD-CURB``, ``C-COMM-DUCT``); the sheet is
``C-101`` on ARCH D at 1" = 40'.

The seed moves things about and plants some of the problems a reviewer looks for: a run longer
than the owner allows between structures, a run with too much bending, a maintenance hole in
the roadway, a street crossed on a skew, too few ducts, too little cover and gas laid too close
along the duct bank. ``CivilSheet.planted`` says which, so a test knows what the review should
find; ``CivilSheet.transform`` is the true map from the site grid (mm, x east, y south) to the
page (points, y up), which calibration should recover.

The same seed gives the same bytes; ``VERSION`` changes whenever it would not. Everything on
the sheet is made up, and the sheet says so. It credits ictdesign.dev and carries the notice
"© <year> ictdesign.dev · CC BY 4.0". Needs ``ictdesign[pdf]``.

>>> s = synth(3)
>>> s.sheet, s.scale, len(s.runs), len(s.structures)
('C-101', '1" = 40\\'-0"', 5, 4)
>>> s.pdf[:5]
b'%PDF-'
"""

import random
from dataclasses import dataclass, field

from ..errors import ICTDesignError
from ..geometry.plan import fillet, line_length

__all__ = ["FORMAT", "LAYERS", "PROBLEMS", "VERSION", "CivilSheetError", "CivilSheet", "PlannedRun",
           "PlannedStructure", "synth", "raster"]  # fmt: skip

VERSION = 1  # bump whenever the same seed would give a different sheet or answer
FORMAT = "ictdesign-synthetic-civil"

Point = tuple[float, float]

# The layers of the sheet, as a Civil 3D drawing names them after the U.S. National CAD
# Standard (discipline, major group, minor group), with the look each has on the sheet.
LAYERS = {
    "C-ROAD-CURB": ("Curb", "#000000", 0.5, ""),
    "C-ROAD-CNTR": ("Road centerline", "#6e6e6e", 0.18, "CENTER"),
    "C-ROAD-PVMT": ("Edge of pavement", "#8c8c8c", 0.18, ""),
    "C-WALK": ("Sidewalk", "#8c8c8c", 0.18, ""),
    "C-PROP-RWAY": ("Right-of-way", "#000000", 0.35, "PHANTOM"),
    "C-BLDG": ("Building", "#000000", 0.5, ""),
    "C-WATR": ("Existing water", "#0072ce", 0.25, "DASHED"),
    "C-NGAS": ("Existing gas", "#d4a017", 0.25, "DASHED"),
    "C-SSWR": ("Existing sanitary sewer", "#009a44", 0.25, "DASHED"),
    "C-STRM": ("Existing storm", "#009a44", 0.25, "DASHDOT"),
    "C-POWR": ("Existing electric", "#d0021b", 0.25, "DASHED"),
    "C-COMM-DUCT": ("Proposed duct bank", "#e8590c", 0.7, ""),
    "C-COMM-STRC": ("Proposed maintenance holes", "#e8590c", 0.35, ""),
    "C-ANNO-TEXT": ("Annotation", "#000000", 0.18, ""),
}

# What the seed may plant, by the owner requirement it breaks (data/checklists/osp-ductbank.toml).
PROBLEMS = ("spacing", "bends", "roadway", "crossing", "ducts", "cover", "separation")

M = 1000.0  # mm in a meter
_EXTENT_MM = (0.0, 0.0, 260 * M, 170 * M)  # x, y, width, height of the site shown
_MAIN_N, MAIN_S = 94 * M, 106 * M  # Main Street's curbs (y)
OAK_W, _OAK_E = 194 * M, 206 * M  # Oak Avenue's curbs (x)
_ROW_MAIN = (88 * M, 112 * M)
_ROW_OAK = (188 * M, 212 * M)
RETURN_MM = 9 * M  # curb return radius
_STRIP_N = 92 * M  # the duct bank's line in the strip north of Main Street


class CivilSheetError(ICTDesignError):
    """A problem to plant that the generator doesn't know."""


@dataclass(frozen=True, slots=True)
class PlannedStructure:
    """A maintenance hole of the proposed duct bank, as drawn: its ``tag``, center on the site grid
    and type (a ``pathways.structures`` slug)."""

    tag: str
    point: Point
    type: str


@dataclass(frozen=True, slots=True)
class PlannedRun:
    """A run of the proposed duct bank, as drawn: its ``name``, ``points`` on the site grid,
    the structures or buildings at its ends, its ducts, their trade size and its cover (mm)."""

    name: str
    points: tuple[Point, ...]
    a: str
    b: str
    ducts: int
    size_in: int
    cover_mm: float

    @property
    def callout(self) -> str:
        """Its callout on the sheet."""
        return (f'{self.name}: ({self.ducts}) {self.size_in}" PVC DUCT BANK, '
                f'{round(self.cover_mm / 25.4)}" MIN COVER')  # fmt: skip


@dataclass(frozen=True, slots=True)
class CivilSheet:
    """A synthetic civil sheet: the ``seed`` and ``version`` it came from, the vector ``pdf``,
    its ``sheet`` number and ``scale``, the true ``transform`` from the site grid (mm) to the
    page (points, y up) as ``(a, b, c, d, e, f)`` (x' = a·x + c·y + e, y' = b·x + d·y + f),
    the ``structures`` and ``runs`` drawn, the ``buildings`` (name, footprint), the
    ``utilities`` (layer, label, points) and which ``PROBLEMS`` were ``planted``."""

    seed: int
    version: int
    pdf: bytes
    sheet: str
    scale: str
    transform: tuple[float, float, float, float, float, float]
    structures: tuple[PlannedStructure, ...]
    runs: tuple[PlannedRun, ...]
    buildings: tuple[tuple[str, tuple[Point, ...]], ...]
    utilities: tuple[tuple[str, str, tuple[Point, ...]], ...]
    planted: tuple[str, ...]
    notice: str
    extra: dict = field(default_factory=dict, compare=False, repr=False)

    def to_page(self, point: Point) -> Point:
        """Where a site grid point (mm) lands on the page (points, y up)."""
        a, b, c, d, e, f = self.transform
        x, y = point
        return (a * x + c * y + e, b * x + d * y + f)


def _m(*pts) -> tuple[Point, ...]:
    return tuple((x * M, y * M) for x, y in pts)


def _curbs() -> list[tuple[Point, ...]]:
    """The four curb lines, each with its curb return, as polylines."""
    r = RETURN_MM
    corners = [
        [(0, _MAIN_N), (OAK_W, _MAIN_N), (OAK_W, 0)],
        [(_OAK_E, 0), (_OAK_E, _MAIN_N), (_EXTENT_MM[2], _MAIN_N)],
        [(0, MAIN_S), (OAK_W, MAIN_S), (OAK_W, _EXTENT_MM[3])],
        [(_OAK_E, _EXTENT_MM[3]), (_OAK_E, MAIN_S), (_EXTENT_MM[2], MAIN_S)],
    ]
    return [tuple(fillet(c, r)) for c in corners]


def pavement() -> tuple[Point, ...]:
    """The roadway between the curbs, as one closed outline on the site grid.

    Returns
    -------
    tuple[Point, ...]
        Its corners, the first not repeated.
    """
    nw, ne, sw, se = _curbs()
    w, h = _EXTENT_MM[2], _EXTENT_MM[3]
    out = [*nw, *ne, (w, MAIN_S), *reversed(se), (OAK_W, h), *reversed(sw)]
    clean: list[Point] = []
    for p in out:
        if not clean or abs(clean[-1][0] - p[0]) + abs(clean[-1][1] - p[1]) > 1:
            clean.append(p)
    return tuple(clean)


def _rows() -> list[tuple[Point, ...]]:
    a, b = _ROW_MAIN
    c, d = _ROW_OAK
    w, h = _EXTENT_MM[2], _EXTENT_MM[3]
    return [((0, a), (c, a), (c, 0)), ((d, 0), (d, a), (w, a)),
            ((0, b), (c, b), (c, h)), ((d, h), (d, b), (w, b))]  # fmt: skip


def _design(rng: random.Random, planted: set[str]):
    """The proposed duct bank: its maintenance holes and runs, with the planted problems."""
    hh = "mh-4x6x7-h20"  # deep enough for a two-high encased bank at 36 in of cover
    x1 = 35 * M if "spacing" in planted else rng.choice((55, 60, 65)) * M
    hh1 = PlannedStructure("MH-1", (x1, _STRIP_N), hh)
    hh2 = PlannedStructure("MH-2", (191 * M, 78 * M), hh)
    hh3 = PlannedStructure("MH-3", (191 * M, rng.choice((48, 50, 52)) * M), hh)
    y4 = hh3.point[1] - (14 * M if "crossing" in planted else 0)
    x4 = 202 * M if "roadway" in planted else 209 * M
    hh4 = PlannedStructure("MH-4", (x4, y4), hh)
    ducts = 2 if "ducts" in planted else 4
    cover = 609.6 if "cover" in planted else 914.4  # 24 in or 36 in
    bend = 180 * M
    d2 = [hh1.point]
    if "bends" in planted:  # a dogleg round something that isn't there, and back
        d2 += [(100 * M, _STRIP_N), (103 * M, 89 * M), (115 * M, 89 * M), (118 * M, _STRIP_N)]
    d2 += [(bend, _STRIP_N), (hh2.point[0], 83 * M), hh2.point]
    bx = rng.choice((22, 24, 26)) * M  # Building B spans every place MH-4 may be
    a_door = (x1 if 30 * M < x1 < 90 * M else 60 * M, 70 * M)
    runs = [
        PlannedRun("D-1", (a_door, hh1.point), "Building A", "MH-1", ducts, 4, cover),
        PlannedRun("D-2", tuple(d2), "MH-1", "MH-2", ducts, 4, cover),
        PlannedRun("D-3", (hh2.point, hh3.point), "MH-2", "MH-3", ducts, 4, cover),
        PlannedRun("D-4", (hh3.point, hh4.point), "MH-3", "MH-4", ducts, 4, cover),
        PlannedRun("D-5", (hh4.point, (225 * M, hh4.point[1])), "MH-4", "Building B", ducts,
                   4, cover),
    ]  # fmt: skip
    buildings = (("Building A", _m((30, 25), (90, 25), (90, 70), (30, 70))),
                 ("Building B", ((225 * M, bx), (255 * M, bx), (255 * M, bx + 40 * M),
                                 (225 * M, bx + 40 * M))))  # fmt: skip
    return (hh1, hh2, hh3, hh4), runs, buildings


def _utilities(rng: random.Random, planted: set[str]):
    """The existing utilities: layer, label and points."""
    w, h = _EXTENT_MM[2], _EXTENT_MM[3]
    gas_y = _STRIP_N + 250 if "separation" in planted else 89.6 * M
    storm_x = rng.choice((110, 120, 130)) * M
    return (
        ("C-WATR", 'EX 12" W', ((0, 97.5 * M), (w, 97.5 * M))),
        ("C-NGAS", 'EX 6" G', ((0, gas_y), (OAK_W - RETURN_MM - 6 * M, gas_y))),
        ("C-SSWR", 'EX 10" SAN', ((201 * M, 0), (201 * M, h))),
        ("C-STRM", 'EX 18" RCP', ((storm_x, 70 * M), (storm_x, 112 * M))),
        ("C-POWR", "EX UG ELEC", ((210.8 * M, 0), (210.8 * M, h))),
    )


def _text(x, y, s, size, rotate=0.0, anchor="middle"):
    from ..draw import Text

    return Text(x, y, s, size, layer="C-ANNO-TEXT", rotate=rotate, anchor=anchor,
                color="#000000")  # fmt: skip


def _drawing(structures, runs, buildings, utilities):
    """The plan, on the site grid, in civil layers."""
    from ..draw import Drawing, Layer, Polygon, Polyline, Rect, Style
    from ..pathways.structures import structure_type

    layers = {k: Layer(7, label=k) for k in LAYERS}  # a CAD layer plots as a group of its name
    styles = {k: Style(layer=k, stroke=v[1], width=v[2] * 480, linetype=v[3] or None,
                       fill="none")
              for k, v in LAYERS.items()}  # fmt: skip
    d = Drawing(units="mm", font=1100.0, stroke=100.0, styles=styles, layers=layers,
                title="Main Street and Oak Avenue: site utility plan")  # fmt: skip
    x0, y0, w, h = _EXTENT_MM
    d.view = (x0, y0, w, h)
    d.add(Polygon(pavement(), style="C-ROAD-PVMT"))
    for c in _curbs():
        d.add(Polyline(c, style="C-ROAD-CURB"))
    d.add(Polyline(((0, 100 * M), (w, 100 * M)), style="C-ROAD-CNTR"),
          Polyline(((200 * M, 0), (200 * M, h)), style="C-ROAD-CNTR"))  # fmt: skip
    for row in _rows():
        d.add(Polyline(row, style="C-PROP-RWAY"))
    walk = [
        ((0, 89 * M), (186 * M, 89 * M)),
        ((0, 90.5 * M), (186 * M, 90.5 * M)),
        ((0, 109.5 * M), (186 * M, 109.5 * M)),
        ((0, 111 * M), (186 * M, 111 * M)),
    ]
    for p in walk:
        d.add(Polyline(p, style="C-WALK"))
    for name, fp in buildings:
        d.add(Polygon(fp, style="C-BLDG"))
        cx = sum(p[0] for p in fp) / len(fp)
        cy = sum(p[1] for p in fp) / len(fp)
        d.add(_text(cx, cy, name.upper(), 1800))
    d.add(_text(60 * M, 100 * M - 600, "MAIN STREET", 2000),
          _text(200 * M - 600, 30 * M, "OAK AVENUE", 2000, rotate=-90))  # fmt: skip
    for layer, label, pts in utilities:
        d.add(Polyline(pts, style=layer))
        (ax, ay), (bx, by) = pts[0], pts[-1]
        vertical = abs(bx - ax) < abs(by - ay)
        at = (ax + (bx - ax) * 0.82, ay + (by - ay) * 0.82)
        if vertical:
            d.add(_text(at[0] + 900, at[1], label, 900, rotate=-90))
        else:
            d.add(_text(at[0], at[1] - 500, label, 900))
    for r in runs:
        d.add(Polyline(r.points, style="C-COMM-DUCT"))
        longest = max(zip(r.points, r.points[1:], strict=False),
                      key=lambda s: line_length(s))  # fmt: skip
        (ax, ay), (bx, by) = longest
        mx, my = (ax + bx) / 2, (ay + by) / 2
        vertical = abs(bx - ax) < abs(by - ay)
        if vertical:
            d.add(_text(mx - 1500, my, r.callout, 800, rotate=-90))
        else:
            d.add(_text(mx, my + 2400, r.callout, 800))
    for s in structures:
        t = structure_type(s.type)
        L, W = t.inside_length_mm, t.inside_width_mm
        x, y = s.point
        d.add(Rect(x - L / 2, y - W / 2, L, W, style="C-COMM-STRC"))
        size = (f"{round(t.inside_width_mm / 304.8)}'x{round(t.inside_length_mm / 304.8)}'x"
                f"{round(t.inside_depth_mm / 304.8)}' {t.rating.upper()}")  # fmt: skip
        d.add(
            _text(x + 2200, y - 2600, s.tag, 1000, anchor="start"),
            _text(x + 2200, y - 1500, f"PROP. MAINTENANCE HOLE {size}", 700, anchor="start"),
        )
    return d


def synth(seed: int, *, problems: tuple[str, ...] | None = None) -> CivilSheet:
    """A synthetic Civil 3D style plan sheet with a proposed duct bank, the same for the same
    ``seed``.

    Parameters
    ----------
    seed
        The seed; the generator draws only from its own ``random.Random(seed)``.
    problems
        Which ``PROBLEMS`` to plant; two to four of them, chosen by the seed, when None.

    Returns
    -------
    CivilSheet
        The PDF and its answer.

    Raises
    ------
    CivilSheetError
        If a problem is not one of ``PROBLEMS``.
    """
    from ..draw.pdf import pdf_pages
    from ..draw.sheets import Project, Sheet, SheetSet, View
    from ..refsheets.layout import notice

    rng = random.Random(seed)
    if problems is None:
        planted = set(rng.sample(PROBLEMS, rng.randint(2, 4)))
    else:
        bad = [p for p in problems if p not in PROBLEMS]
        if bad:
            raise CivilSheetError(f"{bad[0]!r} is not a problem; one of {', '.join(PROBLEMS)}.")
        planted = set(problems)
    structures, runs, buildings = _design(rng, planted)
    utilities = _utilities(rng, planted)
    plan = _drawing(structures, runs, buildings, utilities)
    text_notice = notice()
    project = Project(f"Synthetic street corner {seed}", number=f"SYN-C{seed}",
                      client="Made-up owner", firm="ictdesign.dev", stamps=("PE",),
                      notice=text_notice, drawn="Synthetic",
                      division="Civil · Site utilities")  # fmt: skip
    ss = SheetSet(project, [], "ARCH D", cover=False, index_number="")
    box = ss.split(notes=True)[0]
    ss.sheets.append(
        Sheet(
            "C-101",
            "Site utility plan",
            [View(plan, box, '1" = 40\'-0"', "Site utility plan", "1", north_deg=0.0)],
            notes=[
                "Synthetic drawing made for testing and training; not for "
                "construction. Streets, utilities and the duct bank are "
                "made up.",
                "Existing utilities shown from records; depths not known.",
                "Proposed duct bank: PVC Schedule 40, concrete encased.",
            ],
        )
    )
    drawn = ss.pages()
    pmap = ss.part_map(drawn)
    pdf = pdf_pages(drawn, title=f"{project.name} · C-101", invariant=True,
                    keywords=(text_notice,), subject="Synthetic civil sheet")  # fmt: skip
    page = next(p for p in pmap.pages if p.sheet == "C-101")
    view = page.views[0]
    # The view's transform maps the plan (mm) to the sheet (mm, y down); the page is points, y up.
    a, b, c, d, e, f = view.transform
    k = 72 / 25.4
    hpt = page.size_mm[1] * k
    t = (a * k, -b * k, c * k, -d * k, e * k, hpt - f * k)
    return CivilSheet(seed, VERSION, pdf, "C-101", view.scale, t, structures, tuple(runs),
                      buildings, utilities, tuple(p for p in PROBLEMS if p in planted),
                      text_notice, {"part_map": pmap})  # fmt: skip


def raster(sheet: CivilSheet | bytes, *, dpi: float = 100.0) -> bytes:
    """A scanned copy of a sheet: its first page rendered at ``dpi`` and placed as one image on
    a page of the same size, with no linework or text left to read. Needs
    ``ictdesign[pdf,markups]``.

    Parameters
    ----------
    sheet
        The sheet, or a PDF's bytes.
    dpi
        The scan's resolution.

    Returns
    -------
    bytes
        The scanned PDF.
    """
    import io

    import pypdfium2
    from reportlab.lib.utils import ImageReader
    from reportlab.pdfgen.canvas import Canvas

    from ..draw.pdf import CREDIT

    pdf = sheet.pdf if isinstance(sheet, CivilSheet) else sheet
    doc = pypdfium2.PdfDocument(pdf)
    page = doc[0]
    w, h = page.get_size()
    image = page.render(scale=dpi / 72, grayscale=True).to_pil()
    buffer = io.BytesIO()
    canvas = Canvas(buffer, pagesize=(w, h), invariant=1)
    canvas.setCreator(CREDIT)
    canvas.setProducer(CREDIT)
    canvas.drawImage(ImageReader(image), 0, 0, w, h)
    canvas.showPage()
    canvas.save()
    return buffer.getvalue()
