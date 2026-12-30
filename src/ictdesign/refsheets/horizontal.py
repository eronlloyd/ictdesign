"""Reference sheet: horizontal cabling at a glance, the three ways a horizontal link reaches a
work area (straight to an outlet, through a consolidation point, to a multi-user outlet) with
the rules that hold on each, from ``cabling.horizontal`` (``data/outlets.toml``) and
``copper.transmission``.

Every limit is a data row with its source, marked needs validation: ANSI/TIA-568.1 is cited by
clause, never quoted.
"""

from ..cabling.horizontal import MOUNTINGS, LinkRules, faceplates, link_rules, mounting, work_area
from ..copper.transmission import MAX_CORDS_M, TIA_CORDS_M, combined_cord_length_m
from ..draw import Drawing, Group, Line, Rect, Text, translate
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

FONT_MM = 3.6
GAP_MM = 12.0
_BOX_W_MM, BOX_H_MM = 30.0, 14.0
ROW_H_MM = 40.0
CABLE, CORD, _CP_FILL, ROOM = "#5b8c3a", "#1f5fa8", "#f4c9a8", "#e9eef6"
_HORIZONTALS_M = (90, 85, 80, 75, 70)


def _m(v: float) -> str:
    return f"{v:g} m"


def _box(x: float, y: float, label: str, sub: str = "", fill: str = "#ffffff") -> list:
    sz = FONT_MM * 0.85
    out: list = [Rect(x, y, _BOX_W_MM, BOX_H_MM, fill=fill, stroke=INK, width=0.3)]
    if sub:
        out.append(Text(x + _BOX_W_MM / 2, y + BOX_H_MM * 0.38, label, sz, color=INK))
        out.append(Text(x + _BOX_W_MM / 2, y + BOX_H_MM * 0.72, sub, sz * 0.8, color=MUTED))
    else:
        out.append(Text(x + _BOX_W_MM / 2, y + BOX_H_MM / 2, label, sz, color=INK))
    return out


def _run(x0: float, x1: float, y: float, color: str, label: str, dash: bool = False) -> list:
    sz = FONT_MM * 0.8
    return [Line(x0, y, x1, y, stroke=color, width=1.1, dash=dash),
            Text((x0 + x1) / 2, y - sz * 0.9, label, sz, color=INK, valign="baseline")]  # fmt: skip


def topology(r: LinkRules) -> list:
    """The three arrangements, one row each: the room on the left, the work area on the right,
    each run labeled with the rule that holds on it."""
    sz = FONT_MM
    gap = 56.0
    xs = [0.0, _BOX_W_MM + gap, 2 * (_BOX_W_MM + gap), 3 * (_BOX_W_MM + gap)]
    out: list = []
    rows = [
        ("1. Straight to the outlet",
         [("Patch panel", "in the TR"), ("", ""), ("Outlet (TO)", "faceplate"),
          ("Device", "work area")],
         [(f"horizontal cable ≤ {_m(r.max_permanent_link_m)}", CABLE, (0, 2)),
          ("work area cord", CORD, (2, 3))]),
        ("2. Through a consolidation point (CP)",
         [("Patch panel", "in the TR"), ("CP", f"≤ {r.cp_max_work_areas} work areas"),
          ("Outlet (TO)", "faceplate"), ("Device", "work area")],
         [(f"≥ {_m(r.cp_min_from_room_m)}", CABLE, (0, 1)), ("CP cable", CABLE, (1, 2)),
          ("work area cord", CORD, (2, 3))]),
        ("3. To a multi-user outlet (MUTOA)",
         [("Patch panel", "in the TR"), ("", ""),
          ("MUTOA", f"≤ {r.mutoa_max_work_areas} work areas"), ("Device", "work area")],
         [("horizontal cable H", CABLE, (0, 2)), ("long work area cord W", CORD, (2, 3))]),
    ]  # fmt: skip
    for i, (title, boxes, runs) in enumerate(rows):
        y = i * ROW_H_MM
        out.append(Text(0, y, title, sz * 1.05, color=INK, anchor="start", valign="baseline"))
        by = y + sz * 1.6
        for (a, b), x in zip([(lbl, sub) for lbl, sub in boxes], xs, strict=True):
            if a:
                fill = ROOM if x == 0 else _CP_FILL if a in ("CP", "MUTOA") else "#ffffff"
                out += _box(x, by, a, b, fill)
        for label, color, (s, e) in runs:
            out += _run(xs[s] + _BOX_W_MM, xs[e], by + BOX_H_MM / 2, color, label,
                        dash=color == CORD)  # fmt: skip
        # the permanent link's extent under the fixed cabling
        link_end = 2
        ly = by + BOX_H_MM + sz * 1.3
        out.append(Line(xs[0], ly, xs[link_end] + _BOX_W_MM, ly, stroke=MUTED, width=0.25,
                        arrow="both"))  # fmt: skip
        out.append(Text((xs[0] + xs[link_end] + _BOX_W_MM) / 2, ly + sz * 1.2,
                        f"permanent link ≤ {_m(r.max_permanent_link_m)}", sz * 0.8,
                        color=MUTED, valign="baseline"))  # fmt: skip
    return out


def cord_rows() -> list[tuple[str, ...]]:
    """For each horizontal length H, the most cord the channel may have (C, ANSI/TIA-568.0's
    MUTOA formula) and what is left for the work area cord W after the room's cords, for 24 and
    26 AWG cords.

    >>> cord_rows()[0]
    ('90 m', '10 m', '3 m', '8 m', '1 m')
    """
    out: list[tuple[str, ...]] = []
    for h in _HORIZONTALS_M:
        c24, c26 = combined_cord_length_m(h, 24), combined_cord_length_m(h, 26)
        out.append((_m(h), _m(c24), _m(round(c24 - TIA_CORDS_M, 2)), _m(c26),
                    _m(round(c26 - TIA_CORDS_M, 2))))  # fmt: skip
    return out


def mounting_rows() -> list[tuple[str, ...]]:
    """Each outlet mounting with its usual center height and the faceplates the library has
    for it.

    >>> mounting_rows()[0]
    ('Wall outlet box', '457 mm (18 in)', '1, 2, 4, 6 or 12 ports; MUTOA 12')
    """
    out: list[tuple[str, ...]] = []
    for slug in MOUNTINGS:
        m = mounting(slug)
        h = ("ceiling height" if m.height_mm is None
             else f"{m.height_mm:g} mm ({m.height_mm / 25.4:.0f} in)")  # fmt: skip
        plates = faceplates(slug)
        plain = sorted({f.ports for f in plates if not f.mutoa})
        ports = (", ".join(map(str, plain[:-1])) + f" or {plain[-1]}" if len(plain) > 1
                 else str(plain[0]) if plain else "")  # fmt: skip
        text = f"{ports} ports" if ports else ""
        mutoa = [f.ports for f in plates if f.mutoa]
        if mutoa:
            text += f"; MUTOA {mutoa[0]}"
        out.append((m.name, h, text))
    return out


def _horizontal_drawing() -> Drawing:
    """The topology on the left, the cord and mounting tables on the right, placed from their
    measured extents."""
    sz = FONT_MM
    r = link_rules()
    topo = topology(r)
    box = Drawing(view=(0, 0, 1, 1)).add(*topo).bounds()
    assert box is not None
    tx0, ty0, tx1, ty1 = box
    legend: list = []
    lx = 0.0
    for color, name, dash in ((CABLE, "Horizontal or CP cable (solid)", False),
                              (CORD, "Cord (stranded)", True)):  # fmt: skip
        legend.append(Line(lx, 0, lx + 10, 0, stroke=color, width=1.1, dash=dash))
        legend.append(Text(lx + 12, 0, name, sz * 0.85, color=INK, anchor="start"))
        lx += 12 + text_width(name, sz * 0.85) + 10
    cords = Table(f"Cords with a MUTOA (C, with {_m(TIA_CORDS_M)} of cords in the TR)",
                  [Column("Horizontal H", 34, "end"), Column("C, 24 AWG", 24, "end"),
                   Column("W, 24 AWG", 24, "end"), Column("C, 26 AWG", 24, "end"),
                   Column("W, 26 AWG", 24, "end")], cord_rows(), size=sz)  # fmt: skip
    mounts = Table("Outlet mountings and their usual center height",
                   [Column("Mounting", 66), Column("Height", 34), Column("Faceplates", 50)],
                   mounting_rows(), size=sz)  # fmt: skip
    left_h = ty1 - ty0 + sz * 3
    x_r = tx1 - tx0 + GAP_MM
    right_w = max(cords.width, mounts.width)
    right_h = cords.height() + GAP_MM * 0.8 + mounts.height()
    d = Drawing(view=(0, 0, x_r + right_w, max(left_h, right_h)), units="mm", stroke=0.25,
                font=sz, title="Horizontal cabling at a glance")  # fmt: skip
    d.add(Group(tuple(topo), transform=translate(-tx0, -ty0)))
    d.add(Group(tuple(legend), transform=translate(0, ty1 - ty0 + sz * 2)))
    d.add(*cords.draw(x_r, 0))
    d.add(*mounts.draw(x_r, cords.height() + GAP_MM * 0.8))
    return d


def rules_table() -> DataTable:
    """The horizontal link rules and the work area minimum, as data.

    >>> rules_table().rows[0]["max_permanent_link_m"]
    90
    """
    r, w = link_rules(), work_area()
    rows: tuple[DataRow, ...] = (
        {"id": r.slug, "name": r.name, "max_permanent_link_m": r.max_permanent_link_m,
         "cp_min_from_room_m": r.cp_min_from_room_m, "cp_max_work_areas": r.cp_max_work_areas,
         "mutoa_max_work_areas": r.mutoa_max_work_areas, "min_ports": w.min_ports,
         "min_category": w.min_category, "max_cords_m": MAX_CORDS_M,
         "source": f"{r.source}; {w.source}"},
    )  # fmt: skip
    return DataTable("rules", "Horizontal link rules", "name",
                     (Field("name", "Rules"),
                      Field("max_permanent_link_m", "Longest permanent link", "m"),
                      Field("cp_min_from_room_m", "CP at least this far from the TR", "m"),
                      Field("cp_max_work_areas", "Work areas a CP serves, at most"),
                      Field("mutoa_max_work_areas", "Work areas a MUTOA serves, at most"),
                      Field("min_ports", "Outlet ports per work area, at least"),
                      Field("min_category", "First port's category, at least"),
                      Field("max_cords_m", "Cords in a 100 m channel, at most", "m")),
                     rows)  # fmt: skip


def _cords_table() -> DataTable:
    """The MUTOA cord lengths, as data."""
    rows: list[DataRow] = []
    for h in _HORIZONTALS_M:
        c24, c26 = combined_cord_length_m(h, 24), combined_cord_length_m(h, 26)
        rows.append({"id": f"h-{h}", "horizontal_m": h, "c_24awg_m": c24,
                     "w_24awg_m": round(c24 - TIA_CORDS_M, 2), "c_26awg_m": c26,
                     "w_26awg_m": round(c26 - TIA_CORDS_M, 2),
                     "source": "ANSI/TIA-568.0-D MUTOA formula (copper.transmission."
                               "combined_cord_length_m); needs validation"})  # fmt: skip
    return DataTable("mutoa-cords", "MUTOA cord lengths", "horizontal_m",
                     (Field("horizontal_m", "Horizontal cable H", "m"),
                      Field("c_24awg_m", "All cords C, 24 AWG", "m"),
                      Field("w_24awg_m", "Work area cord W, 24 AWG", "m"),
                      Field("c_26awg_m", "All cords C, 26 AWG", "m"),
                      Field("w_26awg_m", "Work area cord W, 26 AWG", "m")),
                     tuple(rows))  # fmt: skip


def horizontal_cabling() -> ReferenceSheet:
    """The three ways a horizontal link reaches a work area, with the rules on each, the cords a
    MUTOA allows and where outlets mount.

    >>> s = horizontal_cabling()
    >>> s.title
    'Horizontal cabling at a glance: outlets, CPs and MUTOAs'
    >>> s.item("h-80")[1]["w_24awg_m"]
    11.33
    """
    r, w = link_rules(), work_area()
    alt = (
        "Three rows, each from a patch panel in the telecommunications room to a device in the "
        f"work area. 1: horizontal cable of at most {_m(r.max_permanent_link_m)} to an outlet, "
        "then a work area cord. 2: horizontal cable to a consolidation point at least "
        f"{_m(r.cp_min_from_room_m)} from the room, serving at most {r.cp_max_work_areas} work "
        "areas, then a CP cable to the outlet and a work area cord. 3: horizontal cable H to a "
        f"multi-user outlet serving at most {r.mutoa_max_work_areas} work areas, then a long "
        "work area cord W. In each, the permanent link is at most "
        f"{_m(r.max_permanent_link_m)}. A table of cord lengths with a MUTOA: "
        + "; ".join(f"H {a}: C {b} and W {c} at 24 AWG, C {d} and W {e} at 26 AWG"
                    for a, b, c, d, e in cord_rows())
        + ". A table of outlet mountings: "
        + "; ".join(f"{a} at {b}" + (f", {c}" if c else "") for a, b, c in mounting_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="horizontal-cabling",
        title="Horizontal cabling at a glance: outlets, CPs and MUTOAs",
        lede=(
            f"Fixed cabling from the room's patch panel to the outlet runs at most "
            f"{_m(r.max_permanent_link_m)} whichever way it goes; a consolidation point adds a "
            "connection in the ceiling, and a MUTOA trades horizontal cable for longer cords. "
            f"Every work area gets at least {w.min_ports} outlet ports."
        ),
        body=_horizontal_drawing(),
        alt=alt,
        notes=(
            f"The channel adds at most {_m(MAX_CORDS_M)} of cords to the permanent link. With a "
            "MUTOA, C = (102 − H) / (1 + D), where D is the cord's derating, and W = C less the "
            f"cords in the room (taken as {_m(TIA_CORDS_M)}); the standard also caps W, so check "
            "the edition. A CP is not a cross-connect: no "
            "patching there. Heights are typical specification practice; the project's code "
            "and accessibility rules set them.",
        ),
        sources=(
            r.source,
            w.source,
            "ANSI/TIA-568.0-D MUTOA cord formula",
            mounting("wall").source,
        ),  # fmt: skip
        verify=("ANSI/TIA-568.0 and 568.1, the edition the project names (#571)",),
        formats=("wide", "letter", "a4"),
        data=(rules_table(), _cords_table()),
        category="Pathways and spaces",
        revision=4,  # r4: lines end inside their arrowheads
    )
