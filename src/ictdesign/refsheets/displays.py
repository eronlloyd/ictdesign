"""Reference sheet: display size from viewing distance, how far the farthest viewer may sit
from each generic flat panel by the DISCAS methods, from ``av.display`` and
``data/av_displays.toml``."""

from ..av.display import Image, categories, farthest_viewer_mm, panels, viewing
from ..draw import Drawing, Line, Rect, Text
from ..draw.drawing import INK
from ..draw.sheets import Column, Table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 4.0
ELEMENT_PCTS = (3, 4)  # element heights shown for basic decision making, % of image height
ROWS_PX = (1080, 2160)  # pixel rows shown for analytical decision making
EXAMPLE_IN = 86  # the ruler's panel
SCALE_MM_PER_M = 26.0  # the ruler, on paper
SIZING = {"bdm": "200 element heights", "adm": "1 arcminute a pixel row", "none": "not sized"}
COLORS = ("#2166ac", "#67a9cf", "#ef8a62", "#b2182b")
SOURCE = (
    "AVIXA V202.01:2016 DISCAS and ANSI/AVIXA V201.01:2021, by reference; generic flat panel "
    "sizes (data/av_displays.toml)"
)


def _methods() -> list[tuple[str, str, dict]]:
    """Each sizing shown: its column label, its id and the ``farthest_viewer_mm`` arguments."""
    return [
        *((f"BDM {p} %", f"bdm_{p}pct_m", {"method": "bdm", "element_height_pct": p})
          for p in ELEMENT_PCTS),
        *((f"ADM {r}", f"adm_{r}_m", {"method": "adm", "vertical_px": r}) for r in ROWS_PX),
    ]  # fmt: skip


def _farthest_m(img: Image, kw: dict) -> float:
    return round(farthest_viewer_mm(img.height_mm, **kw) / 1000, 1)


def panel_rows() -> list[tuple[str, ...]]:
    """For each generic 16:9 flat panel, its image height and width (mm) and the farthest
    viewer (m) by each method shown.

    >>> panel_rows()[0]
    ('43', '536', '952', '3.2', '4.3', '1.7', '0.9')
    """
    return [
        (f"{p.nominal_in:g}", f"{p.height_mm:.0f}", f"{p.width_mm:.0f}",
         *(f"{_farthest_m(p, kw):.1f}" for _, _, kw in _methods()))
        for p in panels()
    ]  # fmt: skip


def category_rows() -> list[tuple[str, str, str]]:
    """Each viewing category, how it is sized and its least image contrast.

    >>> category_rows()[1]
    ('Basic decision making', '200 element heights', '15:1')
    """
    return [(c.name, SIZING[c.sizing], f"{c.min_contrast:g}:1") for c in categories()]


def panel_table() -> DataTable:
    """The panel distances as data, one item per panel.

    >>> panel_table().rows[0]["bdm_3pct_m"]
    3.2
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"{p.nominal_in:g}-in", "diagonal_in": p.nominal_in,
         "height_mm": round(p.height_mm), "width_mm": round(p.width_mm),
         **{key: _farthest_m(p, kw) for _, key, kw in _methods()}, "source": SOURCE}
        for p in panels()
    )  # fmt: skip
    return DataTable(
        "panels",
        "Farthest viewer for each flat panel",
        "diagonal_in",
        (Field("diagonal_in", "Panel", "in"), Field("height_mm", "Image height", "mm"),
         Field("width_mm", "Image width", "mm"),
         *(Field(key, label, "m") for label, key, _ in _methods())),
        rows,
    )  # fmt: skip


def ruler(x: float, y: float) -> list:
    """The example panel's farthest viewer by each method along the floor, to scale."""
    img = next(p for p in panels() if p.nominal_in == EXAMPLE_IN)
    out: list = [Text(x, y + 4, f"A {EXAMPLE_IN} in panel ({img.height_mm:.0f} mm high): "
                      "the farthest viewer by each method", FONT_MM, color=INK,
                      anchor="start", layer="notes")]  # fmt: skip
    top = y + 10
    marks = sorted(((_farthest_m(img, kw), label) for label, _, kw in _methods()))
    length = marks[-1][0] * SCALE_MM_PER_M + 6
    # The panel on its wall, then the floor as a ruler in meters.
    out.append(Rect(x - 3, top, 3, 14, fill=INK, stroke=INK, width=0.2, layer="notes"))
    out.append(Text(x - 1.5, top + 26, "Panel", FONT_MM * 0.7, color=INK, layer="notes"))
    out.append(Line(x, top + 14, x + length, top + 14, stroke=INK, width=0.3, layer="notes"))
    for m in range(int(marks[-1][0]) + 1):
        mx = x + m * SCALE_MM_PER_M
        out.append(Line(mx, top + 14, mx, top + 16, stroke=INK, width=0.2, layer="notes"))
        out.append(Text(mx, top + 20, f"{m} m", FONT_MM * 0.7, color=INK, layer="notes"))
    for k, ((dist, label), color) in enumerate(zip(marks, COLORS[::-1], strict=True)):
        mx = x + dist * SCALE_MM_PER_M
        out.append(Line(mx, top + 2, mx, top + 14, stroke=color, width=0.8, layer="notes"))
        out.append(Text(mx + 1, top + 1 + (k % 2) * 5, f"{label}: {dist:.1f} m",
                        FONT_MM * 0.75, color=INK, anchor="start", layer="notes"))  # fmt: skip
    return out


def display_drawing() -> Drawing:
    """The panel table, the category table and the example ruler."""
    method_cols = [Column(label, 22, "end") for label, _, _ in _methods()]
    distances = Table(
        "Farthest viewer for each 16:9 flat panel (m)",
        [Column("Panel (in)", 22, "end"), Column("Height", 20, "end", unit="mm"),
         Column("Width", 20, "end", unit="mm"), *method_cols],
        panel_rows(),
        size=3.6,
    )  # fmt: skip
    cats = Table(
        "Viewing categories",
        [Column("Category", 50), Column("Sized by", 46), Column("Contrast", 24, "end")],
        category_rows(),
        size=3.6,
    )
    gap = 12.0
    width = distances.width + gap + cats.width
    top = max(distances.height(), cats.height()) + gap
    d = Drawing(view=(0, 0, width, top + 38), units="mm", stroke=0.25, font=FONT_MM,
                title="Display size from viewing distance")  # fmt: skip
    d.add(*distances.draw(0, 0))
    d.add(*cats.draw(distances.width + gap, 0))
    d.add(*ruler(4, top))
    return d


def display_size() -> ReferenceSheet:
    """How far the farthest viewer may sit from each generic flat panel, by basic and
    analytical decision making, and the contrast each viewing category needs.

    >>> s = display_size()
    >>> s.slug, s.category
    ('display-size', 'Physical security and A/V')
    """
    rows = panel_rows()
    v = viewing()
    labels = [label for label, _, _ in _methods()]
    alt = (
        "Table of the farthest viewer in meters for each 16:9 flat panel, with its image "
        f"height and width in mm, for {', '.join(labels)}: "
        + "; ".join(f"{r[0]} in ({r[1]} x {r[2]} mm): {', '.join(r[3:])}" for r in rows)
        + ". Table of viewing categories, how each is sized and its least contrast: "
        + "; ".join(f"{n}, {s}, {c}" for n, s, c in category_rows())
        + f". A ruler along the floor marks the farthest viewer of an {EXAMPLE_IN} in panel "
        "by each method."
    )
    biggest = panels()[-1]
    return ReferenceSheet(
        slug="display-size",
        revision=2,  # r2: the ruler's Panel label clear of the notes
        title="Display size from viewing distance: DISCAS at a glance",
        lede=(
            "Size an image from its farthest viewer. To read it (basic decision making) the "
            "viewer may sit 200 times the height of the smallest element away; to inspect "
            "every detail (analytical decision making) each pixel row must subtend at least "
            "one arcminute, 3438 rows to the radian."
        ),
        body=display_drawing(),
        alt=alt,
        notes=(
            "An element is the smallest detail a viewer must read, such as a line of text, as "
            "a percentage of the image height. Distances are from the image to the viewer's "
            "eye; a seat off to the side or below a high image sits farther than its distance "
            "along the floor.",
            f"Every seat sits within {v.max_horizontal_deg:g}° of the perpendicular at each "
            f"image edge and looks up no more than {v.max_vertical_deg:g}° to the top of the "
            f"image (seated eye {v.seated_eye_mm:g} mm, standing {v.standing_eye_mm:g} mm, "
            "design defaults). "
            f"Past the {biggest.nominal_in:g} in panel ({biggest.height_mm:.0f} mm high), use "
            "a projected image or an LED wall; av.display.panel returns None there.",
            "Panel sizes are nominal market classes; check the maker's visible image size.",
        ),
        sources=(SOURCE,),
        verify=("AVIXA V202.01 DISCAS sizing and ANSI/AVIXA V201.01 contrast minimums (#411)",),
        formats=("wide", "letter", "a4"),
        data=(panel_table(),),
        category="Physical security and A/V",
    )
