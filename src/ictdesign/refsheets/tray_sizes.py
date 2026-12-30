"""Reference sheet: cable tray sizes, the common inside widths and loading depths in inches and
millimeters, with each size's cross-section, volume per unit length and the cable area its fill
limit allows, from ``data/tray_sizes.toml`` and ``pathways.tray``.

Every area is width times depth of the size as it is sold: an inch tray in square inches, a
metric tray (its nominal size in millimeters) in square centimeters. The cable area allowed is
worked out as ``pathways.tray.calculate`` works out ``max_area_mm2``, with its limits and depth
cap, so the sheet and a fill check never disagree: nothing on it is typed by hand.
"""

from dataclasses import dataclass
from functools import cache

from .. import data
from .._frozen import read_only
from ..draw import Circle, Dim, Drawing, Line, Polyline, Rect, Text
from ..draw.drawing import INK
from ..draw.layout import open_corner
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..errors import pick
from ..pathways.tray import DEPTH_CAP_MM, STANDARDS, TRAY_TYPES
from ..units import in_to_mm
from .data import DataTable, Field, Row, Value
from .layout import ReferenceSheet

FONT_MM = 3.6
TABLE_MM = 3.4
GAP_MM = 12.0
STEEL = "#5b6470"
AREA = "#dbe8f6"  # the loading area, width times depth
FILL = "#8fb8e8"  # the 50 % fill, drawn as an equal area along the bottom
MUTED = "#55606b"
EXAMPLE = ("tray", 12, 4)  # the dimensioned profile: a 12 × 4 in ladder tray
_BIG_MM_PER_IN = 11.0  # the dimensioned profile's scale on paper
_SMALL_MM_PER_IN = 3.6  # the four tray types' scale
_CM2 = 100.0  # mm² in a cm²
IN2 = in_to_mm(1.0) ** 2  # mm² in an in²
KINDS = (("ladder", "Ladder"), ("ventilated", "Ventilated trough"), ("solid", "Solid bottom"),
         ("basket", "Wire mesh (basket)"))  # fmt: skip
FILL_SLUG = {"ladder": "ladder", "ventilated": "ladder", "solid": "solid", "basket": "basket"}


@dataclass(frozen=True, slots=True)
class Family:
    """A family of tray sizes from ``data/tray_sizes.toml``: its inch sizes and the metric
    nominal size each is sold as, in the same order."""

    slug: str
    label: str
    carriers: tuple[str, ...]
    widths_in: tuple[float, ...]
    widths_mm: tuple[float, ...]
    depths_in: tuple[float, ...]
    depths_mm: tuple[float, ...]
    source: str


@cache
@read_only
def families() -> dict[str, Family]:
    """The tray size families, by slug.

    >>> f = families()["tray"]
    >>> f.widths_in[:3], f.widths_mm[:3], f.depths_in
    ((6, 9, 12), (150, 225, 300), (3, 4, 5, 6, 8))
    """
    out = {}
    for r in data.rows("tray_sizes", "family"):
        f = Family(r["slug"], r["label"], tuple(r["carriers"]), tuple(r["widths_in"]),
                   tuple(r["widths_mm"]), tuple(r["depths_in"]), tuple(r["depths_mm"]),
                   r["source"])  # fmt: skip
        if len(f.widths_in) != len(f.widths_mm) or len(f.depths_in) != len(f.depths_mm):
            raise data.DataError(f"tray_sizes.toml: {f.slug} needs a metric size for each.")
        out[f.slug] = f
    return out


def _num(x: float, places: int = 1) -> str:
    """A number with at most ``places`` decimals and thousands separators: 3456, 112.5."""
    text = f"{x:,.{places}f}"
    return text.rstrip("0").rstrip(".") if "." in text else text


def allowed_mm2(carrier: str, width_mm: float, depth_mm: float, standard: str = "nec") -> float:
    """The cable cross-section a tray's fill limit allows, as ``pathways.tray`` works it out
    (``max_area_mm2``): the width times at most 6 in of depth, times the standard's limit for
    the tray type.

    >>> round(allowed_mm2("ladder", in_to_mm(12), in_to_mm(4)) / IN2, 6)
    24.0
    >>> round(allowed_mm2("solid", in_to_mm(12), in_to_mm(8)) / IN2, 6)
    28.8
    """
    slug = FILL_SLUG[carrier]
    return width_mm * min(depth_mm, DEPTH_CAP_MM) * STANDARDS[standard].max_fraction(slug)


def size_rows(slug: str, metric: bool) -> list[tuple[str, ...]]:
    """Each width of a family: its cross-section and volume per unit length at each depth, in
    in² and in³/ft for the inch sizes or cm² and L/m for the metric ones.

    >>> size_rows("tray", False)[2][:3]
    ('12 in', '36 · 432', '48 · 576')
    >>> size_rows("tray", True)[2][:3]
    ('300 mm', '225 · 22.5', '300 · 30')
    """
    f = families()[slug]
    out = []
    for w_in, w_mm in zip(f.widths_in, f.widths_mm, strict=True):
        if metric:
            cells = [f"{_num(w_mm * d / _CM2)} · {_num(w_mm * d / _CM2 / 10)}" for d in f.depths_mm]
            out.append((f"{w_mm:g} mm", *cells))
        else:
            cells = [f"{_num(w_in * d)} · {_num(w_in * d * 12)}" for d in f.depths_in]
            out.append((f"{w_in:g} in", *cells))
    return out


def fill_rows(slug: str, metric: bool) -> list[tuple[str, ...]]:
    """Each width of a family: the cable area allowed at each depth, in in² or cm². For tray,
    each cell is the 50 % limit (ladder, ventilated) then the 40 % (solid bottom); basket has
    the 50 % alone.

    >>> fill_rows("tray", False)[2][:3]
    ('12 in', '18 / 14.4', '24 / 19.2')
    >>> fill_rows("tray", False)[2][-1]  # 8 in deep counts as 6 in
    '36 / 28.8'
    >>> fill_rows("basket", True)[0]
    ('50 mm', '12.5', '25', '37.5')
    """
    f = families()[slug]
    unit = _CM2 if metric else IN2
    out = []
    for w_in, w_mm in zip(f.widths_in, f.widths_mm, strict=True):
        cells = []
        for d_in, d_mm in zip(f.depths_in, f.depths_mm, strict=True):
            w, d = (w_mm, d_mm) if metric else (in_to_mm(w_in), in_to_mm(d_in))
            if slug == "basket":
                cells.append(_num(allowed_mm2("basket", w, d) / unit))
            else:
                cells.append(f"{_num(allowed_mm2('ladder', w, d) / unit)} / "
                             f"{_num(allowed_mm2('solid', w, d) / unit)}")  # fmt: skip
        out.append((f"{w_mm:g} mm" if metric else f"{w_in:g} in", *cells))
    return out


def _depth_heads(f: Family, metric: bool) -> list[str]:
    return [
        f"{d:g} mm" if metric else f"{d:g} in" for d in (f.depths_mm if metric else f.depths_in)
    ]


def _size_table(slug: str, metric: bool) -> Table:
    """A family's cross-sections and volumes, as the sheet draws it."""
    f = families()[slug]
    units = "cm² · L/m" if metric else "in² · in³/ft"
    system = "Metric" if metric else "Inch"
    name = "tray" if slug == "tray" else "basket"
    cols = [Column("Width", 22), *(Column(h, 30, "end") for h in _depth_heads(f, metric))]
    return Table(f"{system} {name}: cross-section · volume ({units})", cols,
                 size_rows(slug, metric), size=TABLE_MM)  # fmt: skip


def fill_table(slug: str, metric: bool) -> Table:
    """A family's allowed cable area, as the sheet draws it."""
    f = families()[slug]
    unit = "cm²" if metric else "in²"
    system = "Metric" if metric else "Inch"
    if slug == "tray":
        title = f"{system} tray: cable area at 50 % ladder / 40 % solid ({unit})"
    else:
        title = f"{system} basket: cable area at 50 % ({unit})"
    cols = [Column("Width", 22), *(Column(h, 30, "end") for h in _depth_heads(f, metric))]
    return Table(title, cols, fill_rows(slug, metric), size=TABLE_MM)


def sizes_table(slug: str) -> DataTable:
    """A family's sizes as data, one item per width and depth, in both systems.

    >>> t = sizes_table("tray")
    >>> r = t.rows[6]
    >>> r["id"], r["area_in2"], r["volume_in3_per_ft"], r["area_cm2"], r["volume_l_per_m"]
    ('tray-9x4-in', 36, 432, 225.0, 22.5)
    >>> r["fill_50_in2"], r["fill_40_in2"], r["fill_50_cm2"]
    (18.0, 14.4, 112.5)
    """
    f = pick(families(), slug, "tray family")
    rows: list[Row] = []
    for w_in, w_mm in zip(f.widths_in, f.widths_mm, strict=True):
        for d_in, d_mm in zip(f.depths_in, f.depths_mm, strict=True):
            w, d = in_to_mm(w_in), in_to_mm(d_in)
            row: dict[str, Value] = {
                "id": f"{slug}-{w_in:g}x{d_in:g}-in",
                "size": f"{w_in:g} × {d_in:g} in ({w_mm:g} × {d_mm:g} mm)",
                "width_in": w_in, "depth_in": d_in,
                "width_mm": w_mm, "depth_mm": d_mm,
                "area_in2": w_in * d_in, "volume_in3_per_ft": w_in * d_in * 12,
                "area_cm2": round(w_mm * d_mm / _CM2, 2),
                "volume_l_per_m": round(w_mm * d_mm / _CM2 / 10, 3),
            }  # fmt: skip
            if slug == "basket":
                row["fill_50_in2"] = round(allowed_mm2("basket", w, d) / IN2, 2)
                row["fill_50_cm2"] = round(allowed_mm2("basket", w_mm, d_mm) / _CM2, 2)
            else:
                row["fill_50_in2"] = round(allowed_mm2("ladder", w, d) / IN2, 2)
                row["fill_40_in2"] = round(allowed_mm2("solid", w, d) / IN2, 2)
                row["fill_50_cm2"] = round(allowed_mm2("ladder", w_mm, d_mm) / _CM2, 2)
                row["fill_40_cm2"] = round(allowed_mm2("solid", w_mm, d_mm) / _CM2, 2)
            row["source"] = f"{f.source}; fill: {STANDARDS['nec'].label} (pathways.tray)"
            rows.append(row)
    fields = [
        Field("size", "Size"), Field("width_in", "Inside width", "in"),
        Field("depth_in", "Loading depth", "in"),
        Field("width_mm", "Metric width", "mm"), Field("depth_mm", "Metric depth", "mm"),
        Field("area_in2", "Cross-section", "in²"),
        Field("volume_in3_per_ft", "Volume per foot", "in³/ft"),
        Field("area_cm2", "Metric cross-section", "cm²"),
        Field("volume_l_per_m", "Metric volume per meter", "L/m"),
        Field("fill_50_in2", "Cable area at 50 %", "in²"),
    ]  # fmt: skip
    if slug == "tray":
        fields.append(Field("fill_40_in2", "Cable area at 40 % (solid bottom)", "in²"))
    fields.append(Field("fill_50_cm2", "Metric cable area at 50 %", "cm²"))
    if slug == "tray":
        fields.append(Field("fill_40_cm2", "Metric cable area at 40 % (solid bottom)", "cm²"))
    return DataTable(slug if slug == "basket" else "trays", f.label, "size", tuple(fields),
                     tuple(rows))  # fmt: skip


# --- drawings ----------------------------------------------------------------------------------


def profile(kind: str, x: float, y: float, w: float, d: float, *, fill: bool = True) -> list:
    """A tray of ``kind`` in section, its loading area ``w`` × ``d`` with the top-left at
    (x, y): the area shaded, the 50 % fill as an equal area along the bottom, and the side
    rails and bottom (rung, slotted trough, solid sheet or wires) over it."""
    t = max(w / 90, 0.5)  # steel thickness on paper
    out: list = []
    if fill:
        out += [Rect(x, y, w, d, fill=AREA, stroke="none", layer="notes"),
                Rect(x, y + d / 2, w, d / 2, fill=FILL, stroke="none", layer="notes")]  # fmt: skip
    if kind == "basket":
        r = max(t * 0.7, 0.35)
        out.append(Polyline(((x, y), (x, y + d), (x + w, y + d), (x + w, y)), stroke=STEEL,
                            width=t * 0.6, layer="notes"))  # fmt: skip
        n = max(round(w / (d / 2)), 2)
        for k in range(n + 1):
            out.append(Circle(x + w * k / n, y + d, r, fill=STEEL, stroke=STEEL, width=0.1,
                              layer="notes"))  # fmt: skip
        for k in range(3):
            for xx in (x, x + w):
                out.append(Circle(xx, y + d * k / 2.5, r, fill=STEEL, stroke=STEEL, width=0.1,
                                  layer="notes"))  # fmt: skip
        return out
    lip = 3 * t
    for xx, s in ((x, -1), (x + w, 1)):  # C-shaped side rails, flanges turned out
        pts = ((xx + s * lip, y), (xx, y), (xx, y + d + t), (xx + s * lip, y + d + t))
        out.append(Polyline(pts,
                            stroke=STEEL, width=t, layer="notes"))  # fmt: skip
    if kind == "ladder":
        out.append(Rect(x, y + d, w, t, fill=STEEL, stroke=STEEL, width=0.1, layer="notes"))
    elif kind == "solid":
        out.append(Rect(x, y + d, w, t * 0.6, fill=STEEL, stroke=STEEL, width=0.1, layer="notes"))
    else:  # ventilated: a trough bottom with slots
        n = 9
        step = w / n
        for k in range(n):
            out.append(Rect(x + k * step + step * 0.3, y + d, step * 0.7, t * 0.6, fill=STEEL,
                            stroke=STEEL, width=0.1, layer="notes"))  # fmt: skip
    return out


def _label(x: float, y: float, text: str, size: float = FONT_MM, *, anchor: str = "start",
           color: str = INK) -> Text:  # fmt: skip
    return Text(x, y, text, size, color=color, anchor=anchor, layer="notes")


def _callout(x0: float, y0: float, x1: float, y1: float, text: str) -> list:
    """A leader from a point on the drawing (x0, y0) to a label at (x1, y1)."""
    return [Line(x0, y0, x1, y1, stroke=MUTED, width=0.2, layer="notes"),
            Circle(x0, y0, 0.5, fill=MUTED, stroke=MUTED, width=0.1, layer="notes"),
            _label(x1 + 1.2, y1, text, FONT_MM * 0.85)]  # fmt: skip


def _example_profile(x: float, y: float) -> tuple[list, float, float]:
    """The dimensioned section of the example tray, with its area, volume and fill worked out
    in both systems; its shapes, width and height."""
    _, w_in, d_in = EXAMPLE
    f = families()["tray"]
    w_nom = f.widths_mm[f.widths_in.index(w_in)]
    d_nom = f.depths_mm[f.depths_in.index(d_in)]
    w, d = w_in * _BIG_MM_PER_IN, d_in * _BIG_MM_PER_IN
    w_mm, d_mm = in_to_mm(w_in), in_to_mm(d_in)
    area_in2, area_cm2 = w_in * d_in, w_mm * d_mm / _CM2
    fill_in2 = allowed_mm2("ladder", w_mm, d_mm) / IN2
    fill_cm2 = allowed_mm2("ladder", w_mm, d_mm) / _CM2
    ox, oy = x + 18, y + 12
    lip = 3 * max(w / 90, 0.5)
    head = (
        f"Section: {w_in:g} × {d_in:g} in ladder tray (sold in metric as {w_nom:g} × {d_nom:g} mm)"
    )
    out: list = [_label(x, y + 2, head, FONT_MM * 1.1)]
    out += profile("ladder", ox, oy, w, d)
    out += [
        Dim(ox, oy + d + 3, ox + w, oy + d + 3,
            f"W, inside width: {w_in:g} in ({w_mm:g} mm)", -6.0, size=FONT_MM * 0.9),
        Dim(ox - lip - 3, oy, ox - lip - 3, oy + d,
            f"D: {d_in:g} in ({d_mm:g} mm)", -4.0, vertical=True,
            size=FONT_MM * 0.9),
    ]  # fmt: skip
    cx = ox + w + lip + 8
    out += _callout(ox + w, oy + 1.5, cx, oy + 1.5, "Side rail (flange out)")
    out += _callout(
        ox + w * 0.7, oy + d * 0.25, cx, oy + d * 0.25, "Loading area: W × D (D, loading depth)"
    )
    out += _callout(ox + w * 0.7, oy + d * 0.75, cx, oy + d * 0.75,
                    "50 % fill, as an equal area")  # fmt: skip
    out += _callout(ox + w * 0.7, oy + d + 0.7, cx, oy + d + 0.7, "Rung (ladder bottom)")
    ty = oy + d + 20
    lines = (
        f"Cross-section A = W × D = {area_in2:g} in² = {_num(area_cm2)} cm²",
        f"Volume per length = A × 1 ft = {_num(area_in2 * 12)} in³/ft, "
        f"A × 1 m = {_num(area_cm2 / 10, 2)} L/m",
        f"Cable area allowed at 50 % = {_num(fill_in2)} in² = {_num(fill_cm2)} cm² "
        f"(25 % initial target: {_num(fill_in2 / 2)} in²)",
        f"Only {DEPTH_CAP_MM / 25.4:g} in ({DEPTH_CAP_MM:g} mm) of depth counts for fill: "
        "an 8 in tray is checked as 6 in",
    )
    for k, text in enumerate(lines):
        out.append(_label(x, ty + k * FONT_MM * 1.45, text, FONT_MM * 0.9))
    width = cx + 48 - x
    return out, width, ty + len(lines) * FONT_MM * 1.45 - y


def tray_types(x: float, y: float) -> tuple[list, float, float]:
    """The four tray types in section, to one scale, each named with its fill limit."""
    w, d = 12 * _SMALL_MM_PER_IN, 4 * _SMALL_MM_PER_IN
    step = w + 16
    out: list = [_label(x, y + 2, "Tray types in section (12 × 4 in) and their fill limits",
                        FONT_MM * 1.1)]  # fmt: skip
    top = y + 10
    for k, (kind, name) in enumerate(KINDS):
        px = x + 4 + k * step
        out += profile(kind, px, top, w, d)
        limit = TRAY_TYPES[FILL_SLUG[kind]].nec_fraction
        cx = px + w / 2
        out.append(_label(cx, top + d + 6, name, FONT_MM * 0.9, anchor="middle"))
        note = f"NEC {limit:.0%}" + (", confirm with AHJ" if kind == "basket" else "")
        out.append(_label(cx, top + d + 10.5, note, FONT_MM * 0.8, anchor="middle", color=MUTED))
    tia = STANDARDS["tia"]
    text = f"{tia.label}: {tia.fixed_max:.0%} maximum and a {tia.target:.0%} initial target"
    out.append(_label(x, top + d + 17, f"{text} for every type", FONT_MM * 0.85))
    return out, 4 + 4 * step - 16, top + d + 19 - y


def legend(x: float, y: float) -> list:
    """What the shading in every section means."""
    sz = FONT_MM * 0.85
    out: list = [_label(x, y + 2, "Legend", FONT_MM)]
    for k, (color, text) in enumerate(
        (
            (AREA, "Loading area: inside width × loading depth"),
            (FILL, "50 % fill, drawn as an equal area"),
            (STEEL, "Steel or wire: rails, rungs, trough, mesh"),
        )
    ):
        yy = y + 7 + k * 6
        out += [Rect(x, yy - 2, 6, 4, fill=color, stroke=MUTED, width=0.15, layer="notes"),
                _label(x + 8, yy, text, sz)]  # fmt: skip
    return out


_LEGEND_W, _LEGEND_H = 82.0, 24.0


def _page_one() -> Drawing:
    """The dimensioned profile and the tray types on the left, the inch and metric size tables
    on the right, the legend in the open corner."""
    ex, ex_w, ex_h = _example_profile(0, 0)
    types, ty_w, ty_h = tray_types(0, ex_h + GAP_MM)
    left = max(ex_w, ty_w)
    inch, metric = _size_table("tray", False), _size_table("tray", True)
    x_r = left + GAP_MM
    right_h = inch.height() + GAP_MM * 0.7 + metric.height()
    height = max(ex_h + GAP_MM + ty_h + GAP_MM + _LEGEND_H, right_h)
    d = Drawing(view=(-2, -2, x_r + inch.width + 4, height + 4), units="mm", stroke=0.25,
                font=FONT_MM, title="Cable tray sizes")  # fmt: skip
    d.add(*ex, *types)
    d.add(*inch.draw(x_r, 0))
    d.add(*metric.draw(x_r, inch.height() + GAP_MM * 0.7))
    spot = open_corner(d, _LEGEND_W, _LEGEND_H)
    d.add(*legend(*(spot or (0, height - _LEGEND_H))))
    return d


def _page_two() -> Drawing:
    """Basket sizes, inch and metric, beside their allowed cable area."""
    tables = [_size_table("basket", False), fill_table("basket", False),
              _size_table("basket", True), fill_table("basket", True)]  # fmt: skip
    return _grid(tables, "Wire mesh (basket) tray sizes")


def _page_three() -> Drawing:
    """The cable area each tray size allows, inch and metric."""
    return _grid([fill_table("tray", False), fill_table("tray", True)], "Cable tray fill")


def _grid(tables: list[Table], title: str) -> Drawing:
    """Tables two to a row, left to right, then down."""
    col_w = max(max(t.width, text_width(t.title.upper(), t.size * 1.25)) for t in tables)
    out: list = []
    y = 0.0
    for k in range(0, len(tables), 2):
        row = tables[k : k + 2]
        for j, t in enumerate(row):
            out += t.draw(j * (col_w + GAP_MM), y)
        y += max(t.height() for t in row) + GAP_MM * 0.7
    d = Drawing(view=(-2, -2, 2 * col_w + GAP_MM + 4, y - GAP_MM * 0.7 + 4), units="mm",
                stroke=0.25, font=FONT_MM, title=title)  # fmt: skip
    d.add(*out)
    return d


def cable_tray_sizes() -> ReferenceSheet:
    """Common cable tray widths and depths in inches and millimeters, with each size's
    cross-section, volume per unit length and the cable area its fill limit allows.

    >>> s = cable_tray_sizes()
    >>> s.slug, s.category, s.pages
    ('cable-tray-sizes', 'Pathways and spaces', 3)
    """
    tray, basket = families()["tray"], families()["basket"]

    def summary(slug: str, metric: bool) -> str:
        heads = _depth_heads(families()[slug], metric)
        return "; ".join(f"{r[0]}: " + ", ".join(f"{h} {c}" for h, c in zip(heads, r[1:],
                                                                           strict=True))
                         for r in size_rows(slug, metric))  # fmt: skip

    alt = (
        "A dimensioned section of a 12 by 4 inch ladder tray (300 by 100 mm metric) with its "
        "side rails, rung, loading area and 50 percent fill shaded, and sections of ladder, "
        "ventilated trough, solid-bottom and wire basket tray with their NEC fill limits (50, "
        "50, 40 and 50 percent). Tables of cross-section and volume per length for each width "
        "and depth. Inch tray, in square inches and cubic inches per foot: "
        + summary("tray", False)
        + ". Metric tray, in square centimeters and liters per meter: "
        + summary("tray", True)
        + ". Further pages give wire basket sizes and the cable area "
        "each size allows at its fill limit."
    )
    return ReferenceSheet(
        slug="cable-tray-sizes",
        revision=5,  # r3: wire basket to 36 in, NEMA BI 50015; r5: IBM Plex and the new logo
        title="Cable tray sizes: widths, depths, cross-section and volume",
        lede=(
            f"Tray is sold by inside width and loading depth: {tray.widths_in[0]:g} to "
            f"{tray.widths_in[-1]:g} in ({tray.widths_mm[0]:g} to {tray.widths_mm[-1]:g} mm) "
            f"wide, {tray.depths_in[0]:g} to {tray.depths_in[-1]:g} in deep. Width × depth "
            "is the cross-section; times a length it is the volume; fill is a share of the "
            "cross-section."
        ),
        body=_page_one(),
        more=(_page_two(), _page_three()),
        alt=alt,
        notes=(
            "Each metric size is the metric tray's own nominal size, not a conversion: a "
            "12 × 4 in tray is 304.8 × 101.6 mm (309.7 cm²), about 3 % more than a "
            "300 × 100 mm tray. Each cell gives the cross-section, then the volume per foot or "
            "per meter (1 cm² × 1 m = 0.1 L).",
            "Cable area allowed is the sum of the cables' cross-sections, from pathways.tray: "
            "NEC 392.22(A) for control and signal cables (50 % ladder, ventilated and basket, "
            "40 % solid bottom), at most 6 in of depth. TIA-569 / BICSI practice: 50 % "
            "maximum, 25 % at the first installation. Basket widths and depths vary by maker.",
        ),
        sources=(
            tray.source,
            basket.source,
            STANDARDS["nec"].reference.rstrip("."),
            STANDARDS["tia"].reference.rstrip("."),
        ),  # fmt: skip
        verify=(
            "NEMA BI 50015 (formerly VE 1) standard widths, loading depths and metric "
            "designations (#707)",
            "Wire basket sizes against makers' catalogs (#707)",
            "NEC 392.22(A) fill for basket tray, with the AHJ",
        ),
        formats=("wide", "letter", "a4"),
        data=(sizes_table("tray"), sizes_table("basket")),
        category="Pathways and spaces",
    )
