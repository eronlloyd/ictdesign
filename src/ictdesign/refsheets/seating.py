"""Reference sheet: seating layouts and accessible seating, the planning dimensions of each
layout, the clear width between rows, and the wheelchair spaces and assistive listening
receivers an assembly area needs, from ``av.seating`` and ``data/av_seating.toml``."""

from .. import data
from ..av.seating import (
    assistive_listening_required,
    layouts,
    row_clearance_required_mm,
    wheelchair_spaces_required,
)
from ..draw import Dim, Drawing, Line, Rect, Text
from ..draw.drawing import INK
from ..draw.sheets import Column, Table
from ..units import M_PER_FT
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 4.0
_SKETCH_SCALE = 1 / 25  # the row section, on paper
_ROW_SEATS = (7, 10, 14, 20, 30, 50, 100)  # seats in a row, for the clear widths
_CAPACITIES = (25, 50, 100, 150, 300, 500, 1000, 2000)  # seats, for the accessible counts
_SEAT_SOURCE = "ictdesign.dev design-practice defaults (data/av_seating.toml)"
_ROW_SOURCE = "IBC 2021 Chapter 10, assembly seating, by reference (data/av_seating.toml)"
_ACCESS_SOURCE = (
    "2010 ADA Standards for Accessible Design 219.3, 221.2.1.1 and 221.3; IBC 2021 Chapter 11; "
    "by reference (data/av_seating.toml)"
)


def _dash(mm: float) -> str:
    return f"{mm:.0f}" if mm else "–"


def layout_rows() -> list[tuple[str, ...]]:
    """Each seat layout and its planning dimensions in mm: width a person takes, row pitch,
    aisle, and front wall to the first row.

    >>> layout_rows()[0]
    ('Theater (rows of chairs)', '560', '915', '1220', '3000')
    """
    return [(lay.name, f"{lay.seat_width_mm:.0f}", _dash(lay.row_pitch_mm),
             _dash(lay.aisle_width_mm), f"{lay.first_row_mm:.0f}")
            for lay in layouts()]  # fmt: skip


def _one_end_limit() -> int:
    """The most theater seats a row with an aisle at one end only holds within its path."""
    path_ft = next(r for r in data.rows("av_seating", "row_clearance") if r["ends"] == 1)
    seat_mm = next(lay for lay in layouts() if lay.slug == "theater").seat_width_mm
    return int(path_ft["max_path_ft"] * M_PER_FT * 1000 // seat_mm)


def clearance_rows() -> list[tuple[str, str, str]]:
    """For rows of each length, the least clear width between rows (mm) with an aisle at
    both ends and at one end only (– where a one-ended row is too long for its path).

    >>> clearance_rows()[0], clearance_rows()[-1]
    (('7', '305', '305'), ('100', '559', '–'))
    """
    limit = _one_end_limit()
    return [(f"{n}", f"{row_clearance_required_mm(n, 2):.0f}",
             f"{row_clearance_required_mm(n, 1):.0f}" if n <= limit else "–")
            for n in _ROW_SEATS]  # fmt: skip


def access_rows() -> list[tuple[str, str, str, str]]:
    """For each seating capacity, the wheelchair spaces (each with a companion seat) fixed
    seating needs, and the assistive listening receivers, and how many of them work with
    hearing aids, an amplified area needs.

    >>> access_rows()[2]
    ('100', '4', '4', '1')
    """
    out = []
    for n in _CAPACITIES:
        receivers, hearing_aid = assistive_listening_required(n)
        out.append((f"{n:,}", f"{wheelchair_spaces_required(n)}", f"{receivers}",
                    f"{hearing_aid}"))  # fmt: skip
    return out


def access_table() -> DataTable:
    """The accessible seating counts as data, one item per capacity.

    >>> access_table().rows[0]["wheelchair_spaces"]
    1
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"{n}-seats", "capacity": n, "wheelchair_spaces": wheelchair_spaces_required(n),
         "companion_seats": wheelchair_spaces_required(n),
         "receivers": assistive_listening_required(n)[0],
         "hearing_aid_receivers": assistive_listening_required(n)[1], "source": _ACCESS_SOURCE}
        for n in _CAPACITIES
    )  # fmt: skip
    return DataTable(
        "accessible",
        "Accessible seating by capacity",
        "capacity",
        (Field("capacity", "Seats"), Field("wheelchair_spaces", "Wheelchair spaces"),
         Field("companion_seats", "Companion seats"), Field("receivers", "Receivers"),
         Field("hearing_aid_receivers", "Hearing-aid compatible")),
        rows,
    )  # fmt: skip


def layout_table() -> DataTable:
    """The layouts' planning dimensions as data, one item per layout.

    >>> layout_table().rows[0]["row_pitch_mm"]
    915.0
    """
    rows: tuple[Row, ...] = tuple(
        {"id": lay.slug, "layout": lay.name, "seat_width_mm": float(lay.seat_width_mm),
         "row_pitch_mm": float(lay.row_pitch_mm), "aisle_width_mm": float(lay.aisle_width_mm),
         "first_row_mm": float(lay.first_row_mm), "source": lay.source}
        for lay in layouts()
    )  # fmt: skip
    return DataTable(
        "layouts",
        "Seat layouts",
        "layout",
        (Field("layout", "Layout"), Field("seat_width_mm", "Per person", "mm"),
         Field("row_pitch_mm", "Row pitch", "mm"), Field("aisle_width_mm", "Aisle", "mm"),
         Field("first_row_mm", "First row", "mm")),
        rows,
    )  # fmt: skip


def _row_section(x: float, y: float) -> tuple[list, float, float]:
    """Three theater rows in section, seats raised, to scale: the row pitch and the clear
    width between rows the code measures. Returns the shapes, their width and height."""
    lay = next(lay for lay in layouts() if lay.slug == "theater")
    k = _SKETCH_SCALE
    pitch, depth = lay.row_pitch_mm * k, lay.chair_depth_mm * k
    clear_mm = lay.row_pitch_mm - lay.chair_depth_mm
    floor = y + 52.0
    out: list = [Text(x, y + 4, "Theater rows in section, seats raised (1:25)", FONT_MM,
                      color=INK, anchor="start", layer="notes")]  # fmt: skip
    for i, row in enumerate("ABC"):
        fx = x + 4 + i * pitch
        # The side standard and armrest over the chair's depth, the back at the rear, and
        # the seat folded up against it.
        out.append(Rect(fx, floor - 650 * k, depth, 650 * k, fill="#f4f8fb", stroke=INK,
                        width=0.2, layer="notes"))  # fmt: skip
        out.append(Rect(fx + depth - 90 * k, floor - 900 * k, 90 * k, 900 * k, fill="#d1e5f0",
                        stroke=INK, width=0.2, layer="notes"))  # fmt: skip
        out.append(Rect(fx + depth - 180 * k, floor - 850 * k, 70 * k, 430 * k, fill="#d1e5f0",
                        stroke=INK, width=0.2, layer="notes"))  # fmt: skip
        out.append(Text(fx + depth / 2, floor + 5, f"Row {row}", FONT_MM * 0.75, color=INK,
                        layer="notes"))  # fmt: skip
    end = x + 4 + 2 * pitch + depth + 4
    out.append(Line(x, floor, end, floor, stroke=INK, width=0.3, layer="notes"))
    top = floor - 900 * k
    out.append(Dim(x + 4, top - 2, x + 4 + pitch, top - 2,
                   f"Row pitch {lay.row_pitch_mm:.0f}", 4, size=FONT_MM * 0.7))  # fmt: skip
    gap_x = x + 4 + depth
    out.append(Dim(gap_x, floor - 150 * k, gap_x + clear_mm * k, floor - 150 * k,
                   f"Clear {clear_mm:.0f}", -10, size=FONT_MM * 0.7))  # fmt: skip
    out.append(Text(x, floor + 12, "Front of room to the left; dimensions in mm.",
                    FONT_MM * 0.7, color=INK, anchor="start", layer="notes"))  # fmt: skip
    return out, end - x, floor + 14 - y


def _seating_drawing() -> Drawing:
    """The layout, row clearance and accessible seating tables."""
    lay = Table(
        "Seat layouts (mm)",
        [Column("Layout", 72), Column("Per person", 22, "end"), Column("Row pitch", 22, "end"),
         Column("Aisle", 16, "end"), Column("First row", 20, "end")],
        layout_rows(),
        size=3.6,
    )  # fmt: skip
    clear = Table(
        "Clear width between rows (mm)",
        [Column("Seats in row", 26, "end"), Column("Aisle both ends", 32, "end"),
         Column("One end", 20, "end")],
        clearance_rows(),
        size=3.6,
    )  # fmt: skip
    access = Table(
        "Accessible seating by capacity",
        [Column("Seats", 18, "end"), Column("Wheelchair spaces", 34, "end"),
         Column("Receivers", 22, "end"), Column("For hearing aids", 32, "end")],
        access_rows(),
        size=3.6,
    )  # fmt: skip
    gap = 12.0
    sketch, sketch_w, sketch_h = _row_section(lay.width + gap, 0)
    width = max(lay.width + gap + sketch_w, clear.width + gap + access.width)
    top = max(lay.height(), sketch_h) + gap
    height = top + max(clear.height(), access.height())
    d = Drawing(view=(0, 0, width, height), units="mm", stroke=0.25, font=FONT_MM,
                title="Seating layouts and accessible seating")  # fmt: skip
    d.add(*lay.draw(0, 0))
    d.add(*sketch)
    d.add(*clear.draw(0, top))
    d.add(*access.draw(clear.width + gap, top))
    return d


def seating_and_access() -> ReferenceSheet:
    """Planning dimensions for each seat layout, the clear width rows need, and the
    wheelchair spaces and assistive listening receivers by capacity.

    >>> s = seating_and_access()
    >>> s.slug, s.category
    ('seating-and-access', 'Physical security and A/V')
    """
    alt = (
        "Table of seat layouts with the width each person takes, row pitch, aisle and the "
        "distance from the front wall to the first row, in mm: "
        + "; ".join(f"{r[0]}: {', '.join(r[1:])}" for r in layout_rows())
        + ". Table of the least clear width between rows in mm by seats in the row, with an "
        "aisle at both ends and at one end: "
        + "; ".join(f"{r[0]} seats: {r[1]}, {r[2]}" for r in clearance_rows())
        + ". Table of wheelchair spaces, assistive listening receivers and hearing-aid "
        "compatible receivers by seating capacity: "
        + "; ".join(f"{r[0]} seats: {r[1]}, {r[2]}, {r[3]}" for r in access_rows())
        + "."
    )
    return ReferenceSheet(
        slug="seating-and-access",
        title="Seating layouts and accessible seating",
        lede=(
            "Lay seats out from a layout's planning dimensions, keep the clear width the code "
            "asks between rows for their length, and give the room the wheelchair spaces and "
            "assistive listening receivers its capacity needs."
        ),
        body=_seating_drawing(),
        alt=alt,
        notes=(
            "Layout dimensions are design-practice defaults, not code values; av.seating.arrange "
            "takes any of them as an override. Clear width is measured from the back of one "
            "row, with seats raised, to the nearest part of the row behind.",
            "Wheelchair spaces apply to fixed seating, each with a companion seat beside it, "
            "dispersed through the room. Receivers apply where the room amplifies sound.",
        ),
        sources=(_SEAT_SOURCE, _ROW_SOURCE, _ACCESS_SOURCE),
        verify=(
            "IBC 2021 Chapters 10 and 11, ICC A117.1-2017 and the 2010 ADA Standards 219 and "
            "221 (#411)",
        ),
        formats=("wide", "letter", "a4"),
        data=(layout_table(), access_table()),
        category="Physical security and A/V",
        revision=3,  # r3: IBM Plex and the new logo
    )
