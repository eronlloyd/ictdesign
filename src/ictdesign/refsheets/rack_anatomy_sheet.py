"""The rack anatomy sheet: the rack unit and the EIA/ECA-310 hole pattern drawn to scale,
the panel and hole spacing across the rails, a cabinet's depth zones, and the library's
generic racks, from ``spaces.rails``, ``spaces.racks`` and ``spaces.rack_views``.
"""

from typing import TYPE_CHECKING

from ..draw import Line, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..spaces.rack_views import frame
from ..spaces.racks import rack_height, rack_type, rack_types
from ..spaces.rails import hole_centers_mm, rail, rail_dimensions
from .blocks import GAP_MM, Block, column, compose, paragraph, table
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
SMALL = FONT_MM * 0.85
UNITS = 3  # units of rail drawn
DETAIL = 0.95  # the rail detail's scale
_ACROSS = 0.22  # the across-the-rails view's scale
PLAN = 0.115  # the cabinet plan's scale
CABINET = "generic-cabinet-42u-600x1070"
_RAIL_FILL, _HOLE_FILL = "#d9d7d0", "#fcfcfb"
_FRONT_FILL, _MOUNT_FILL, _REAR_FILL = "#e3eefb", "#f4f3ef", "#fbe9dc"
FORMS = {"2-post-frame": "2-post frame", "4-post-frame": "4-post frame",
         "4-post-cabinet": "Cabinet", "wall-cabinet": "Wall cabinet",
         "wall-frame": "Wall frame"}  # fmt: skip


def _mm(slug: str) -> str:
    d = rail(slug)
    return f"{d.length_mm:g} mm ({d.length_in:g} in)"


def _dim_v(x: float, y0: float, y1: float, text: str, side: str = "end") -> list:
    """A vertical dimension at ``x`` from ``y0`` to ``y1``, its text beside it."""
    tx = x + 1.6 if side == "end" else x - 1.6
    return [Line(x, y0, x, y1, stroke=INK, width=0.2, arrow="both"),
            Text(tx, (y0 + y1) / 2, text, SMALL, color=INK,
                 anchor="start" if side == "end" else "end")]  # fmt: skip


def _dim_h(y: float, x0: float, x1: float, text: str) -> list:
    """A horizontal dimension at ``y`` from ``x0`` to ``x1``, its text above it."""
    return [Line(x0, y, x1, y, stroke=INK, width=0.2, arrow="both"),
            Text((x0 + x1) / 2, y - 1.8, text, SMALL, color=INK)]  # fmt: skip


def rail_detail() -> Block:
    """Three units of one rail, to scale, each hole and pitch dimensioned.

    >>> b = rail_detail()
    >>> round(b.height, 1)
    138.2
    """
    s = DETAIL
    u = rail("unit").length_mm * s
    flange = 16.0 * s
    hole = rail("square-hole").length_mm * s
    dim_w = SMALL * 2.2
    label_w = dim_w + text_width("U3", FONT_MM) + 3
    dims_w = text_width(_mm("long-pitch"), SMALL) + 12
    left_w = label_w + 6
    width = left_w + flange + 4 + dims_w + 18
    head = FONT_MM * 2.2
    height = head + UNITS * u + FONT_MM

    def parts(ox: float, oy: float) -> list:
        x0 = ox + left_w
        top = oy + head
        bottom = top + UNITS * u

        def y(mm_up: float) -> float:
            return bottom - mm_up * s

        out: list = [
            Text(
                ox,
                oy + FONT_MM * 0.6,
                "THREE UNITS OF RAIL, TO SCALE",
                FONT_MM,
                color=INK,
                anchor="start",
            ),  # fmt: skip
            Rect(x0, top, flange, UNITS * u, fill=_RAIL_FILL, stroke=INK, width=0.3),
        ]
        for n in range(UNITS + 1):
            yy = bottom - n * u
            out.append(Line(ox + label_w, yy, x0 + flange + 3, yy, stroke=INK, width=0.35,
                            dash=n not in (0, UNITS)))  # fmt: skip
        for n in range(UNITS):
            out.append(Text(ox + label_w - 2, bottom - (n + 0.5) * u, f"U{n + 1}", FONT_MM,
                            color=INK, anchor="end"))  # fmt: skip
        for c in hole_centers_mm(UNITS):
            out.append(Rect(x0 + (flange - hole) / 2, y(c) - hole / 2, hole, hole,
                            fill=_HOLE_FILL, stroke=INK, width=0.25,
                            title=f"Hole center {c:g} mm up"))  # fmt: skip
        xd = x0 + flange + 6
        c2 = hole_centers_mm(2)
        out += _dim_v(xd, y(0), y(c2[0]), _mm("first-hole"))
        out += _dim_v(xd, y(c2[0]), y(c2[1]), _mm("long-pitch"))
        out += _dim_v(xd, y(c2[1]), y(c2[2]), _mm("long-pitch"))
        out += _dim_v(xd, y(c2[2]), y(c2[3]), _mm("short-pitch") + ", across units")
        out.append(Line(x0 + flange / 2, y(c2[0]), xd, y(c2[0]), stroke=MUTED, width=0.15))
        out.append(Line(x0 + flange / 2, y(c2[1]), xd, y(c2[1]), stroke=MUTED, width=0.15))
        out.append(Line(x0 + flange / 2, y(c2[2]), xd, y(c2[2]), stroke=MUTED, width=0.15))
        out.append(Line(x0 + flange / 2, y(c2[3]), xd, y(c2[3]), stroke=MUTED, width=0.15))
        xu = ox + dim_w
        out.append(Line(xu, bottom - 3 * u, xu, bottom - 2 * u, stroke=INK, width=0.2,
                        arrow="both"))  # fmt: skip
        out.append(Text(xu - SMALL * 0.9, bottom - 2.5 * u, "1U = " + _mm("unit"), SMALL,
                        color=INK, rotate=90))  # fmt: skip
        return out

    return Block(width, height, parts)


def across_rails() -> Block:
    """The front of a 19 in panel between two rails: its width, its hole centers and the
    opening.

    >>> round(across_rails().width, 1)
    106.2
    """
    s = _ACROSS
    panel = rail("panel-width").length_mm * s
    holes = rail("hole-spacing").length_mm * s
    opening = rail("opening").length_mm * s
    flange = 15.875 * s * 1.4
    width = panel
    head = FONT_MM * 2.2
    dims = FONT_MM * 3 * 2.0
    body = 26.0
    height = head + dims + body + FONT_MM * 1.2

    def parts(ox: float, oy: float) -> list:
        cx = ox + width / 2
        top = oy + head + dims
        out: list = [Text(ox, oy + FONT_MM * 0.6, "ACROSS THE RAILS", FONT_MM, color=INK,
                          anchor="start")]  # fmt: skip
        out.append(Rect(cx - panel / 2, top + 6, panel, body - 12, fill="#ffffff", stroke=INK,
                        width=0.3, title="19 in panel"))  # fmt: skip
        for side in (-1, 1):
            edge = cx + side * opening / 2
            x = edge if side > 0 else edge - flange
            out.append(Rect(x, top, flange, body, fill=_RAIL_FILL, stroke=INK, width=0.3))
            out.append(Rect(cx + side * holes / 2 - 0.9, top + body / 2 - 0.9, 1.8, 1.8,
                            fill=_HOLE_FILL, stroke=INK, width=0.2))  # fmt: skip
        step = FONT_MM * 2.0
        out += _dim_h(top - 3 * step + 2, cx - panel / 2, cx + panel / 2, _mm("panel-width"))
        out += _dim_h(top - 2 * step + 2, cx - holes / 2, cx + holes / 2,
                      "Hole centers " + _mm("hole-spacing"))  # fmt: skip
        out += _dim_h(top - step + 2, cx - opening / 2, cx + opening / 2,
                      "Opening " + _mm("opening"))  # fmt: skip
        return out

    return Block(width, height, parts)


def _depth_zones() -> Block:
    """A cabinet in plan, front to rear: the door space, the mounting depth between the rails
    and the rear zone, with each depth dimensioned.

    >>> f = frame(rack_type(CABINET))
    >>> f.front_rail_mm, f.rear_rail_mm, f.depth_mm
    (160.0, 910.0, 1070.0)
    """
    s = PLAN
    f = frame(rack_type(CABINET))
    depth, w = f.depth_mm * s, f.width_mm * s
    head = FONT_MM * 2.2
    height = head + w + FONT_MM * 6.4
    width = depth + 4

    def parts(ox: float, oy: float) -> list:
        x0, top = ox + 2, oy + head
        fr, rr = x0 + f.front_rail_mm * s, x0 + f.rear_rail_mm * s
        out: list = [Text(ox, oy + FONT_MM * 0.6, "DEPTH ZONES, CABINET IN PLAN", FONT_MM,
                          color=INK, anchor="start")]  # fmt: skip
        for a, b, fill, name in ((x0, fr, _FRONT_FILL, "Front"), (fr, rr, _MOUNT_FILL,
                                  "Equipment"), (rr, x0 + depth, _REAR_FILL, "Rear")):  # fmt: skip
            out.append(Rect(a, top, b - a, w, fill=fill, stroke=None, title=name))
        out.append(Rect(x0, top, depth, w, stroke=INK, width=0.4))
        for x in (fr, rr):
            out.append(Rect(x - 0.8, top + 2, 1.6, w - 4, fill=INK, stroke=INK,
                            title="Mounting rail"))  # fmt: skip
        mid = top + w / 2
        out.append(Text((x0 + fr) / 2, mid - FONT_MM * 0.7, "Door,", SMALL, color=INK))
        out.append(Text((x0 + fr) / 2, mid + FONT_MM * 0.7, "cables", SMALL, color=INK))
        out.append(Text((fr + rr) / 2, mid - FONT_MM * 0.7, "Mounting depth", SMALL, color=INK))
        out.append(Text((fr + rr) / 2, mid + FONT_MM * 0.7, "(rail to rail)", SMALL,
                        color=MUTED))  # fmt: skip
        out.append(Text((rr + x0 + depth) / 2, mid - FONT_MM * 0.7, "PDUs,", SMALL, color=INK))
        out.append(Text((rr + x0 + depth) / 2, mid + FONT_MM * 0.7, "cables", SMALL, color=INK))
        base = top + w + FONT_MM * 2.2
        for a, b, mm in ((x0, fr, f.front_rail_mm), (fr, rr, f.rear_rail_mm - f.front_rail_mm),
                         (rr, x0 + depth, f.depth_mm - f.rear_rail_mm)):  # fmt: skip
            out.append(Line(a, base, b, base, stroke=INK, width=0.2, arrow="both"))
            out.append(Text((a + b) / 2, base + FONT_MM * 1.2, f"{mm:,.0f}", SMALL, color=INK))
        out.append(Text(x0, base + FONT_MM * 2.8, f"FRONT (cold aisle), {f.depth_mm:,.0f} mm "
                        "deep overall, REAR (hot aisle)", SMALL, color=MUTED,
                        anchor="start"))  # fmt: skip
        return out

    return Block(width, height, parts)


def dimension_rows() -> list[tuple[str, str, str]]:
    """Every rail dimension: its name, mm and inches.

    >>> dimension_rows()[0]
    ('Rack unit (1U)', '44.45', '1.75')
    """
    return [(d.name, f"{d.length_mm:g}", f"{d.length_in:g}") for d in rail_dimensions().values()]


def rack_rows() -> list[tuple[str, ...]]:
    """The library's generic racks: form, units, outer size, mounting depth and height.

    >>> rack_rows()[2]
    ('Cabinet', '42', '600 × 1,070', '750', '2,000')
    """
    out: list[tuple[str, ...]] = []
    for rt in (r for r in rack_types().values() if r.width == 19):  # EIA/ECA-310 racks
        f = frame(rt)
        out.append((FORMS.get(rt.form_factor, rt.form_factor), f"{rt.u_height}",
                    f"{f.width_mm:,.0f} × {f.depth_mm:,.0f}",
                    f"{rt.mounting_depth_mm:,.0f}" if rt.mounting_depth_mm else "–",
                    f"{rack_height(rt).mm:,.0f}"))  # fmt: skip
    return out


def anatomy_drawing() -> "Drawing":
    """The full-size rail on the left, the two views beside it, the tables on the right."""
    dims = Table("EIA/ECA-310 dimensions", [Column("Dimension", 66), Column("mm", 16, "end"),
                                            Column("in", 16, "end")],
                 dimension_rows(), size=FONT_MM)  # fmt: skip
    racks = Table("Generic racks (data/racks.toml)",
                  [Column("Form", 26), Column("U", 10, "end"), Column("W × D, mm", 28, "end"),
                   Column("Mount, mm", 20, "end"), Column("H, mm", 16, "end")],
                  rack_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Count units from the bottom of the rails. A unit's three holes sit 5/8 in apart, "
        "with the 1/2 in gap between units: find two holes 1/2 in apart and the unit edge "
        "lies halfway between them. A 1U panel is 1/32 in short of its unit so neighbors "
        "clear. Mounting depth is front rail to rear rail; the space in front of the front "
        "rail and behind the rear one holds doors, cable managers and PDUs.",
        max(dims.width, racks.width), FONT_MM, heading="How to read it")  # fmt: skip
    views = column([across_rails(), _depth_zones()], GAP_MM)
    return compose([[rail_detail(), views, column([table(dims), table(racks), how], GAP_MM)]],
                   "Rack anatomy")  # fmt: skip


def _dimension_table() -> DataTable:
    """The rail dimensions, as data."""
    rows: tuple[DataRow, ...] = tuple(
        {
            "id": d.slug,
            "dimension": d.name,
            "length_mm": d.length_mm,
            "length_in": d.length_in,
            "source": d.source,
        }
        for d in rail_dimensions().values()
    )
    return DataTable("rails", "EIA/ECA-310 rail dimensions", "dimension",
                     (Field("dimension", "Dimension"), Field("length_mm", "Metric", "mm"),
                      Field("length_in", "Inches", "in")), rows)  # fmt: skip


def rack_anatomy() -> ReferenceSheet:
    """Rack anatomy.

    >>> s = rack_anatomy()
    >>> s.slug, s.category
    ('rack-anatomy', 'Pathways and spaces')
    """
    alt = ("Three units of a 19 in rack rail to scale with its square holes: "
           + "; ".join(f"{a} {b} mm ({c} in)" for a, b, c in dimension_rows())
           + ". A cabinet in plan with its front, mounting and rear depth zones. Generic racks: "
           + "; ".join(", ".join(r) for r in rack_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="rack-anatomy",
        title="Rack anatomy: rack units, EIA-310 holes and depth zones",
        lede=(
            "A 19 in rack is measured in rack units of 1.75 in, each with three holes in a "
            "pattern that repeats up the rails; across the rails, panels, holes and the "
            "opening have fixed widths, and front to rear a cabinet splits into zones."
        ),
        body=anatomy_drawing(),
        alt=alt,
        notes=(
            "Square holes take cage nuts; some rails are tapped (10-32 or 12-24) or round. "
            "Mounting depth is adjustable on most 4-post racks.",
        ),
        sources=tuple(dict.fromkeys(d.source for d in rail_dimensions().values()))
        + (rack_type(CABINET).source,),
        verify=("EIA/ECA-310-E dimensions in data/rack_rails.toml",),
        formats=("wide", "letter", "a4"),
        data=(_dimension_table(),),
        category="Pathways and spaces",
        revision=4,  # r4: lines end inside their arrowheads
    )
