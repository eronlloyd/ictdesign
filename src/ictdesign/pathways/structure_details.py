"""Hand hole, pull box and maintenance hole details (#670): each below-grade structure type of
``data/osp_structures.toml`` drawn to scale in plan and in section, dimensioned in inches and
millimeters, named, with its cover, its load rating, the heaviest setting that rating suits and
what the type is typically used for.

* ``detail`` draws one type: its plan (the cover as seen from above, the walls round it) beside
  its section (cut along its length: grade, the cover or the frame and grade rings, the walls,
  the gravel base under an open-bottomed hand hole or the floor of a maintenance hole, a duct
  through each end wall, and the soil round it), then its sizes, cover, rating and use.
* ``gallery`` sets details of several types in a grid at one scale, with a graphic scale in
  meters and in feet, as a sheet of typical sizes.

The sizes are generic rows, typical of makers' catalogs and not products (needs validation,
#670). Drawings are in paper mm at ``1:scale``; a ``gallery`` printed at its size keeps that
scale, and its graphic scale stays true when it is printed smaller.

>>> d = detail("handhole-17x30x24-t15")
>>> [t.text for t in d.items if getattr(t, "text", "").startswith("Hand hole 17")]
['Hand hole 17 × 30 × 24 in, Tier 15']
>>> heaviest_setting("tier-15").slug
'driveway'
>>> size_text(in_to_mm(30))
'30 in · 762 mm'
"""

from __future__ import annotations

from collections.abc import Iterable

from ..draw import INK, MUTED, Circle, Drawing, Earth, Group, Line, Rect, Text, translate
from ..draw.sheets import Scale, scale_bar
from ..draw.text import text_width, wrap
from ..units import in_to_mm, mm_to_in, n_to_lbf
from .structures import (
    BELOW_GRADE,
    KINDS,
    Setting,
    StructureError,
    StructureType,
    rating,
    settings,
    structure_type,
    structure_types,
)

__all__ = ["FONT_MM", "detail", "gallery", "heaviest_setting", "size_text", "cover_text",
           "rating_text", "detail_types"]  # fmt: skip

FONT_MM = 3.0  # the details' text size on paper
WALL_FILL = {"maintenance-hole": "#d6d3cc", "handhole": "#c3c9d0", "pull-box": "#c3c9d0"}
COVER_FILL = "#a9a59c"
GRAVEL_FILL = "#ece6d4"
DUCT = "#ff8200"  # communication plant's locate color, as on the site plan
COVER_THICK_MM = in_to_mm(2)  # a hand hole's cover, or a maintenance hole's frame and cover
GRAVEL_MM = in_to_mm(6)  # the gravel base under an open-bottomed hand hole, as drawn
RING_MM = in_to_mm(4)  # the wall of a maintenance hole's neck of grade rings, as drawn
SOIL_MM = in_to_mm(12)  # how much soil the section shows round the structure
_GAP = 2.0  # FONT_MMs between parts of a detail
_SMALL = 0.9  # the size of view labels, as a share of the text size


def size_text(mm: float) -> str:
    """A length in whole inches (or to a tenth) and whole millimeters: ``30 in · 762 mm``."""
    inches = mm_to_in(mm)
    shown = f"{inches:.0f}" if abs(inches - round(inches)) < 0.05 else f"{inches:.1f}"
    return f"{shown} in · {mm:.0f} mm"


def _pair(a_mm: float, b_mm: float) -> str:
    def i(mm: float) -> str:
        return f"{mm_to_in(mm):.0f}"

    return f"{i(a_mm)} × {i(b_mm)} in ({a_mm:.0f} × {b_mm:.0f} mm)"


def cover_text(t: StructureType) -> str:
    """What a type's cover is: ``Cover 30 × 17 in (762 × 432 mm), one piece``, or a round
    frame and cover on its grade rings."""
    if t.round_cover:
        return (f"Frame and cover {mm_to_in(t.cover_diameter_mm):.0f} in "
                f"({t.cover_diameter_mm:.0f} mm) round, on {mm_to_in(t.neck_mm):.0f} in "
                f"({t.neck_mm:.0f} mm) of grade rings")  # fmt: skip
    if t.cover_length_mm:
        pieces = "one piece" if t.cover_pieces <= 1 else f"{t.cover_pieces} pieces"
        return f"Cover {_pair(t.cover_length_mm, t.cover_width_mm)}, {pieces}"
    return "Cover not given"


def heaviest_setting(rating_slug: str) -> Setting | None:
    """The heaviest setting (``data/osp_structures.toml``) whose least rating ``rating_slug``
    meets, or None when it meets none."""
    r = rating(rating_slug)
    fits = [s for s in settings() if rating(s.min_rating).rank <= r.rank]
    return max(fits, key=lambda s: rating(s.min_rating).rank) if fits else None


def rating_text(t: StructureType) -> str:
    """A type's cover rating, its design load and the heaviest setting it suits."""
    if not t.rating:
        return "No cover rating"
    r = rating(t.rating)
    s = heaviest_setting(t.rating)
    where = f": up to {s.label[0].lower()}{s.label[1:]}" if s else ""
    return f"{r.label}, {n_to_lbf(r.design_load_n):,.0f} lbf{where}"


def detail_types(kinds: Iterable[str] = BELOW_GRADE) -> tuple[StructureType, ...]:
    """The below-grade types of ``kinds``, smallest inside footprint first.

    >>> [t.slug for t in detail_types(["maintenance-hole"])][:2]
    ['mh-3x5x4-h20', 'mh-4x6x7-h20']
    """
    found = [t for k in kinds for t in structure_types(k)]
    return tuple(sorted(found, key=lambda t: (t.inside_length_mm * t.inside_width_mm,
                                              t.inside_depth_mm)))  # fmt: skip


def _type(t: str | StructureType) -> StructureType:
    t = structure_type(t) if isinstance(t, str) else t
    if t.kind not in BELOW_GRADE:
        raise StructureError(f"{t.slug} is a {t.kind}, not a below-grade structure to detail.")
    return t


def _hdim(items: list, x1: float, x2: float, y: float, text: str, font: float) -> float:
    """A horizontal dimension line from x1 to x2 at y, ticked, its text centered under it;
    returns the bottom of the text."""
    tick = font * 0.35
    items.append(Line(x1, y, x2, y, stroke=INK, width=0.2, layer="dimensions"))
    for x in (x1, x2):
        items.append(Line(x, y - font * 0.9, x, y + tick, stroke=INK, width=0.15,
                          layer="dimensions"))  # fmt: skip
        items.append(Line(x - tick, y + tick, x + tick, y - tick, stroke=INK, width=0.3,
                          layer="dimensions"))  # fmt: skip
    items.append(Text((x1 + x2) / 2, y + font * 0.8, text, font, anchor="middle", valign="top",
                      color=INK, layer="dimensions"))  # fmt: skip
    return y + font * 2.0


def _vdim(items: list, x: float, y1: float, y2: float, lines: list[str], font: float) -> float:
    """A vertical dimension line at x from y1 to y2, ticked, its text beside it to the right;
    returns the right edge of the text."""
    tick = font * 0.35
    items.append(Line(x, y1, x, y2, stroke=INK, width=0.2, layer="dimensions"))
    for y in (y1, y2):
        items.append(Line(x - font * 0.9, y, x + tick, y, stroke=INK, width=0.15,
                          layer="dimensions"))  # fmt: skip
        items.append(Line(x - tick, y + tick, x + tick, y - tick, stroke=INK, width=0.3,
                          layer="dimensions"))  # fmt: skip
    text = "\n".join(lines)
    items.append(Text(x + font * 0.6, (y1 + y2) / 2, text, font, anchor="start",
                      valign="middle", color=INK, layer="dimensions"))  # fmt: skip
    return x + font * 0.6 + max(text_width(s, font) for s in lines)


def _plan(t: StructureType, k: float, x: float, y: float, font: float) -> tuple[list, float, float]:
    """The plan at (x, y), its top left; returns its shapes, right edge and bottom."""
    w = t.wall_mm * k
    lo, wo = t.inside_length_mm * k + 2 * w, t.inside_width_mm * k + 2 * w
    items: list = [Rect(x, y, lo, wo, fill=WALL_FILL[t.kind], stroke=INK, width=0.3,
                        layer="pathways/structures")]  # fmt: skip
    cx, cy = x + lo / 2, y + wo / 2
    small = font * _SMALL
    if t.round_cover:
        items.append(Rect(x + w, y + w, lo - 2 * w, wo - 2 * w, fill=None, stroke=INK,
                          width=0.2, dash=True, layer="pathways/structures"))  # fmt: skip
        r = t.cover_diameter_mm * k / 2
        items.append(Circle(cx, cy, r + RING_MM * k, fill="#ebe9e4", stroke=INK, width=0.2,
                            layer="pathways/structures"))  # fmt: skip
        items.append(Circle(cx, cy, r, fill=COVER_FILL, stroke=INK, width=0.3,
                            layer="pathways/structures"))  # fmt: skip
    else:
        cl, cw = t.cover_length_mm * k, t.cover_width_mm * k
        items.append(Rect(cx - cl / 2, cy - cw / 2, cl, cw, fill=COVER_FILL, stroke=INK,
                          width=0.3, layer="pathways/structures"))  # fmt: skip
        for p in range(1, max(t.cover_pieces, 1)):
            px = cx - cl / 2 + cl * p / t.cover_pieces
            items.append(Line(px, cy - cw / 2, px, cy + cw / 2, stroke=INK, width=0.3,
                              layer="pathways/structures"))  # fmt: skip
    word = "Cover"
    if text_width(word, small) < (lo - 2 * w) * 0.8 and small * 1.2 < (wo - 2 * w):
        items.append(Text(cx, cy, word, small, color=INK, layer="labels"))
    bottom = _hdim(items, x + w, x + lo - w, y + wo + font * 1.4,
                   "L " + size_text(t.inside_length_mm), font)  # fmt: skip
    right = _vdim(items, x + lo + font * 1.4, y + w, y + wo - w,
                  ["W " + size_text(t.inside_width_mm).split(" · ")[0],
                   size_text(t.inside_width_mm).split(" · ")[1]], font)  # fmt: skip
    right = max(right, x + lo / 2 + text_width("L " + size_text(t.inside_length_mm), font) / 2)
    items.append(Text(x, bottom + font * 0.4, "Plan", small, anchor="start", valign="top",
                      color=MUTED, layer="labels"))  # fmt: skip
    return items, right, bottom + font * 1.6


def _depths(t: StructureType) -> tuple[float, float, float]:
    """From grade, in mm: the top of the inside, the bottom of the inside and the bottom of
    the structure (its floor, or the gravel under an open bottom)."""
    if t.has_floor:
        top = t.neck_mm + t.wall_mm
        return top, top + t.inside_depth_mm, top + t.inside_depth_mm + t.wall_mm
    return 0.0, t.inside_depth_mm, t.inside_depth_mm + GRAVEL_MM


def _section(t: StructureType, k: float, x: float, grade: float,
             font: float) -> tuple[list, float, float]:  # fmt: skip
    """The section, cut along the length, its soil's left edge at x and grade at ``grade``;
    returns its shapes, right edge and bottom."""
    w = t.wall_mm * k
    lo = t.inside_length_mm * k + 2 * w
    soil = SOIL_MM * k
    x0 = x + soil
    top, low, bottom = (v * k for v in _depths(t))
    fill = WALL_FILL[t.kind]
    small = font * _SMALL
    layer = "pathways/structures"
    body_top = t.neck_mm * k if t.round_cover else 0.0
    holes = [(x0, grade + body_top, lo, bottom - body_top)]
    if t.round_cover:
        r = t.cover_diameter_mm * k / 2 + RING_MM * k
        holes.append((x0 + lo / 2 - r, grade, 2 * r, body_top))
    items: list = [Earth(x, grade, lo + 2 * soil, bottom + soil, tuple(holes), tile=2.5,
                         layer="spaces")]  # fmt: skip
    items.append(Line(x - font, grade, x + lo + 2 * soil + font, grade, stroke=INK, width=0.4,
                      layer="spaces"))  # fmt: skip
    items.append(Text(x - font, grade - font * 0.5, "Grade", small, anchor="start",
                      valign="bottom", color=MUTED, layer="labels"))  # fmt: skip
    if t.has_floor:
        # walls, roof (with the neck's opening) and floor
        items.append(Rect(x0, grade + body_top, w, bottom - body_top, fill=fill, stroke=INK,
                          width=0.3, layer=layer))  # fmt: skip
        items.append(Rect(x0 + lo - w, grade + body_top, w, bottom - body_top, fill=fill,
                          stroke=INK, width=0.3, layer=layer))  # fmt: skip
        items.append(Rect(x0, grade + low, lo, bottom - low, fill=fill, stroke=INK, width=0.3,
                          layer=layer))  # fmt: skip
        if t.round_cover:
            r = t.cover_diameter_mm * k / 2
            ring = RING_MM * k
            c = x0 + lo / 2
            for a, b in ((x0, c - r), (c + r, x0 + lo)):
                items.append(Rect(a, grade + body_top, b - a, top - body_top, fill=fill,
                                  stroke=INK, width=0.3, layer=layer))  # fmt: skip
            for a in (c - r - ring, c + r):
                items.append(Rect(a, grade, ring, body_top, fill=fill, stroke=INK, width=0.3,
                                  layer=layer))  # fmt: skip
            items.append(Rect(c - r, grade, 2 * r, COVER_THICK_MM * k, fill=COVER_FILL,
                              stroke=INK, width=0.3, layer=layer))  # fmt: skip
            label = "Frame and cover"
        else:
            items.append(Rect(x0 + w, grade, lo - 2 * w, top, fill=COVER_FILL, stroke=INK,
                              width=0.3, layer=layer))  # fmt: skip
            for p in range(1, max(t.cover_pieces, 1)):
                px = x0 + w + (lo - 2 * w) * p / t.cover_pieces
                items.append(Line(px, grade, px, grade + top, stroke=INK, width=0.3,
                                  layer=layer))  # fmt: skip
            label = "Lid"
        items.append(Text(x0 + w + font * 0.4, grade + low - font * 0.5, "Floor", small,
                          anchor="start", valign="bottom", color=MUTED,
                          layer="labels"))  # fmt: skip
    else:
        for a in (x0, x0 + lo - w):
            items.append(Rect(a, grade, w, low, fill=fill, stroke=INK, width=0.3, layer=layer))
        items.append(Rect(x0 + w, grade, lo - 2 * w, COVER_THICK_MM * k, fill=COVER_FILL,
                          stroke=INK, width=0.3, layer=layer))  # fmt: skip
        items.append(Rect(x0, grade + low, lo, bottom - low, fill=GRAVEL_FILL, stroke=INK,
                          width=0.2, layer=layer))  # fmt: skip
        if small * 1.1 < bottom - low and text_width("Gravel", small) < lo * 0.9:
            items.append(Text(x0 + lo / 2, grade + (low + bottom) / 2, "Gravel", small,
                              color=MUTED, layer="labels"))  # fmt: skip
        label = "Cover"
    # the cover's name over it, where it clears the "Grade" label
    if x0 + lo / 2 - text_width(label, small) / 2 > x - font + text_width("Grade", small) + font:
        items.append(Text(x0 + lo / 2, grade - font * 0.5, label, small, anchor="middle",
                          valign="bottom", color=INK, layer="labels"))  # fmt: skip
    # a duct (two on a maintenance hole) through each end wall, a third of the way up
    duct = min(in_to_mm(4), t.inside_depth_mm / 5) * k
    n = 2 if t.has_floor else 1
    inside = low - top
    y_low = grade + low - inside / 3
    stub = soil * 0.8
    for j in range(n):
        yc = y_low - j * duct * 1.6
        items.append(Rect(x0 - stub, yc - duct / 2, stub + w, duct, fill="#ffffff",
                          stroke=DUCT, width=0.3, layer="pathways/underground"))  # fmt: skip
        items.append(Rect(x0 + lo - w, yc - duct / 2, stub + w, duct, fill="#ffffff",
                          stroke=DUCT, width=0.3, layer="pathways/underground"))  # fmt: skip
    yd = y_low - (n - 1) * duct * 1.6 - duct / 2 - font * 0.3
    word = "Ducts" if n > 1 else "Duct"
    if text_width(word, small) + font * 0.8 < lo - 2 * w and yd - small > grade + top:
        items.append(Text(x0 + w + font * 0.4, yd, word, small, anchor="start",
                          valign="bottom", color=DUCT, layer="labels"))  # fmt: skip
    # dimensions: the inside depth, and from grade to the bottom of a maintenance hole
    right_x = x + lo + 2 * soil + font * 1.4
    inside_d = size_text(t.inside_depth_mm).split(" · ")
    right = _vdim(items, right_x, grade + top, grade + low, ["D " + inside_d[0], inside_d[1]],
                  font)  # fmt: skip
    if t.has_floor:
        over = size_text(bottom / k).split(" · ")
        right = _vdim(items, right + font * 1.6, grade, grade + bottom,
                      ["Grade to", "bottom", over[0], over[1]], font)  # fmt: skip
    end = grade + bottom + soil
    items.append(Text(x, end + font * 0.4, "Section along the length", small, anchor="start",
                      valign="top", color=MUTED, layer="labels"))  # fmt: skip
    return items, right, end + font * 1.6


def _info(t: StructureType) -> list[str]:
    return [
        f"Inside L × W × D: {mm_to_in(t.inside_length_mm):.0f} × "
        f"{mm_to_in(t.inside_width_mm):.0f} × {mm_to_in(t.inside_depth_mm):.0f} in "
        f"({t.inside_length_mm:.0f} × {t.inside_width_mm:.0f} × {t.inside_depth_mm:.0f} mm)",
        cover_text(t),
        rating_text(t),
        f"Use: {t.use}" if t.use else "",
    ]


def _detail_items(t: StructureType, k: float, font: float,
                  width: float | None) -> tuple[list, float, float]:  # fmt: skip
    """A type's detail with its top left at (0, 0): its shapes, width and height."""
    items: list = [Text(0, 0, t.label, font * 1.3, anchor="start", valign="top", color=INK,
                        layer="labels")]  # fmt: skip
    items.append(Text(0, font * 1.9, f"{KINDS[t.kind][1]} · {t.slug}", font * _SMALL,
                      anchor="start", valign="top", color=MUTED, layer="labels"))  # fmt: skip
    views = font * 3.4 + font * 2.0  # under the header, room for labels above grade
    lo = t.inside_length_mm * k + 2 * t.wall_mm * k
    shift = max(0.0, (text_width("L " + size_text(t.inside_length_mm), font) - lo) / 2)
    plan, pright, pbottom = _plan(t, k, shift, views + font * 0.5, font)
    sec, sright, sbottom = _section(t, k, pright + _GAP * font, views, font)
    items += plan + sec
    natural = max(sright, text_width(t.label, font * 1.3))
    width = max(width or 0.0, natural)
    y = max(pbottom, sbottom) + font * 0.8
    items.append(Line(0, y, width, y, stroke="#d6d3cc", width=0.2, layer="labels"))
    y += font * 0.8
    for line in _info(t):
        for part in wrap(line, font, width):
            items.append(Text(0, y, part, font, anchor="start", valign="top", color=INK,
                              layer="labels"))  # fmt: skip
            y += font * 1.35
    return items, width, y


def detail(t: str | StructureType, *, scale_ratio: float = 20.0, font_mm: float = FONT_MM,
           width_mm: float | None = None) -> Drawing:  # fmt: skip
    """A below-grade structure type drawn to scale in plan and in section, dimensioned in
    inches and millimeters, with its name, cover, load rating and use.

    Parameters
    ----------
    t
        A type, or its slug in ``data/osp_structures.toml``.
    scale_ratio
        The drawing's scale, 1:``scale_ratio``.
    font_mm
        The text size on paper.
    width_mm
        The detail's width, to wrap its notes to; its views' width when None or less.

    Returns
    -------
    Drawing
        The detail, in paper mm.

    Raises
    ------
    StructureError
        The type is a pedestal, which stands above grade.
    """
    st = _type(t)
    items, w, h = _detail_items(st, 1.0 / scale_ratio, font_mm, width_mm)
    m = font_mm
    d = Drawing(view=(-m, -m, w + 2 * m, h + 2 * m), units="mm", stroke=0.3, font=font_mm,
                title=f"{st.label}: plan and section, 1:{scale_ratio:g}",
                desc=f"{st.label}. " + ". ".join(s for s in _info(st) if s) + ".")  # fmt: skip
    d.add(*items)
    return d


def gallery(types: Iterable[str | StructureType] | None = None, *, scale_ratio: float = 20.0,
            columns: int = 3, font_mm: float = FONT_MM, title: str = "") -> Drawing:  # fmt: skip
    """Details of several below-grade types at one scale, in a grid of equal cells read
    across, smallest first as given, with a graphic scale in meters and in feet under them.

    Parameters
    ----------
    types
        The types or their slugs; every below-grade type, smallest first, when None.
    scale_ratio
        The scale of every detail, 1:``scale_ratio``.
    columns
        How many details a row.
    font_mm
        The text size on paper.
    title
        A heading drawn over the details, with the scale, and the drawing's title; when
        empty, no heading, and the title names the types' kinds and the scale.

    Returns
    -------
    Drawing
        The gallery, in paper mm.

    Examples
    --------
    >>> g = gallery(["pull-box-12x12x12-t8", "handhole-17x30x24-t15"], columns=2)
    >>> g.title
    'Pull box and hand hole details, 1:20'
    """
    found = [_type(t) for t in (detail_types() if types is None else types)]
    if not found:
        raise StructureError("A gallery needs at least one structure type.")
    k = 1.0 / scale_ratio
    widths = [_detail_items(t, k, font_mm, None)[1] for t in found]
    cell = max(widths)
    drawn = [_detail_items(t, k, font_mm, cell) for t in found]
    gap_x, gap_y = font_mm * 5, font_mm * 4
    rows = [drawn[i : i + columns] for i in range(0, len(drawn), columns)]
    items: list = []
    y = 0.0
    if title:
        items.append(Text(0, 0, f"{title}, each drawn at 1:{scale_ratio:g}", font_mm * 1.6,
                          anchor="start", valign="top", color=INK, layer="labels"))  # fmt: skip
        y = font_mm * 4.0
    for row in rows:
        for j, (shapes, _, _) in enumerate(row):
            items.append(Group(tuple(shapes), translate(j * (cell + gap_x), y)))
        y += max(h for _, _, h in row) + gap_y
    s = Scale(scale_ratio, f"1:{scale_ratio:g}")
    feet = Scale(scale_ratio / in_to_mm(1.0), s.label)  # model inches to paper mm
    bar_len = font_mm * 22
    for line in (f"Each detail drawn at 1:{scale_ratio:g}; the graphic scales stay true when the "
                 "page is printed smaller.",
                 "Orange: a duct through each end wall. Gray: the cover. L, W and D are inside; "
                 "the section is cut along the length."):  # fmt: skip
        items.append(Text(0, y, line, font_mm * _SMALL, anchor="start", valign="top",
                          color=MUTED, layer="labels"))  # fmt: skip
        y += font_mm * 1.4
    y += font_mm * 0.9
    items += scale_bar(s, 0.0, y, units="mm", length_mm=bar_len, size=font_mm * _SMALL)
    items += scale_bar(feet, bar_len + font_mm * 8, y, units="in", length_mm=bar_len,
                       size=font_mm * _SMALL)  # fmt: skip
    width = len(rows[0]) * cell + (len(rows[0]) - 1) * gap_x
    height = y + font_mm * 5
    kinds = list(dict.fromkeys(KINDS[t.kind][1].lower() for t in found))
    name = " and ".join(kinds)
    m = font_mm
    d = Drawing(view=(-m, -m, width + 2 * m, height + 2 * m), units="mm", stroke=0.3,
                font=font_mm,
                title=f"{title or name[0].upper() + name[1:] + ' details'}, 1:{scale_ratio:g}",
                desc="; ".join(f"{t.label}: {cover_text(t)}; {rating_text(t)}"
                               for t in found))  # fmt: skip
    d.add(*items)
    return d
