"""Reference sheet: a field guide to connectors, each plug's face and side drawn to one scale,
with the facts its data row cites, and the TIA-568 housing colors."""

from functools import cache
from typing import Any

from ..draw import Drawing, Rect, Text, Use, scale, translate, wrap
from ..errors import ICTDesignError
from ..parts.plugs import (
    PART_STYLES,
    TONE_LABELS,
    TONE_SOURCE,
    TONES,
    Plug,
    plug_face,
    plug_side,
    plugs,
)
from .data import DataTable, Field
from .layout import ReferenceSheet

FACE_SCALE = 3.5  # every face at this scale, so their sizes compare
SIDE_SCALE = 1.0
CELL_W, CELL_H = 118.0, 94.0
COLUMNS = 5
LATCHES = {
    "latch": "Push-down latch",
    "grip": "Push-pull grip",
    "key": "Key up, push-pull",
    "tab": "Latch tab underneath",
    "thread": "Threaded nut",
    "pull-tab": "Push-pull tab",
    "bayonet": "Bayonet coupling",
    "shutter": "Push-pull, shutter over the ferrule",
}  # what the ``latch`` field of data/plugs.toml names
_FIBER_TONE = "smf-upc"


def _tone(p: Plug) -> str:
    return "copper" if p.ferrule in ("contacts", "pin") else _FIBER_TONE


def facts(p: Plug) -> list[str]:
    """What a plug's data row cites (its ferrule, fibers, contacts or thread) as short lines,
    and how it latches; never the body proportions, which are drawn, not sourced.

    Parameters
    ----------
    p
        The plug.

    Returns
    -------
    list[str]
        The lines.
    """
    if p.ferrule == "round":
        n = "One" if p.ferrules == 1 else ("Two" if p.ferrules == 2 else str(p.ferrules))
        out = [f"{n} {p.ferrule_mm:g} mm ferrule{'s' if p.ferrules > 1 else ''}",
               f"{p.ferrules} fiber{'s' if p.ferrules > 1 else ''}, simplex or duplex"
               if p.ferrules == 1 else f"{p.ferrules} fibers in one plug"]  # fmt: skip
        if p.thread_mm:  # FC: the coupling nut's metric thread
            return [*out, f"Threaded nut, M{p.thread_mm:g}"]
    elif p.ferrule == "mt":
        out = [f"MT ferrule {p.ferrule_w_mm:g} × {p.ferrule_h_mm:g} mm",
               f"12 fibers a row, {p.fiber_pitch_mm:g} mm apart"
               + (f"; rows {p.row_pitch_mm:g} mm" if p.row_pitch_mm else "")]  # fmt: skip
    elif p.ferrule == "contacts":
        out = [f"{p.contacts} contacts, {p.contact_pitch_mm:g} mm apart", "Four twisted pairs"]
    else:
        out = [f"{p.thread_mm:g} mm thread", f"{p.ferrule_mm:g} mm center conductor"]
    return [*out, LATCHES.get(p.latch, p.latch.capitalize())]


FERRULES = {
    "round": "Round ferrule",
    "mt": "MT ferrule",
    "contacts": "Contacts",
    "pin": "Center pin",
}  # what the ``ferrule`` field of data/plugs.toml names
_PLUG_FIELDS = (
    Field("name", "Plug"),
    Field("ferrule", "Ferrule or contacts"),
    Field("ferrules", "Ferrules"),
    Field("ferrule_mm", "Ferrule diameter", "mm"),
    Field("ferrule_pitch_mm", "Ferrule pitch", "mm"),
    Field("ferrule_w_mm", "Ferrule width", "mm"),
    Field("ferrule_h_mm", "Ferrule height", "mm"),
    Field("fiber_pitch_mm", "Fiber pitch", "mm"),
    Field("row_pitch_mm", "Row pitch", "mm"),
    Field("guide_pitch_mm", "Guide pin pitch", "mm"),
    Field("pin_mm", "Guide pin diameter", "mm"),
    Field("contacts", "Contacts"),
    Field("contact_pitch_mm", "Contact pitch", "mm"),
    Field("thread_mm", "Thread", "mm"),
    Field("conductor_mm", "Center conductor", "mm"),
    Field("latch", "Latch"),
)  # the cited facts of a plug; body proportions are drawn, not sourced, so they are left out


def plug_table() -> DataTable:
    """A row for each plug with the facts its data row cites (a fact it doesn't have is
    left out) and how it latches.

    >>> row = {r["id"]: r for r in plug_table().rows}["mpo"]
    >>> row["name"], row["ferrule_w_mm"], row["fiber_pitch_mm"]
    ('MPO', 6.4, 0.25)
    """
    rows = []
    for p in plugs().values():
        row: dict = {
            "id": p.slug,
            "name": p.name,
            "ferrule": FERRULES.get(p.ferrule, p.ferrule),
            "latch": LATCHES.get(p.latch, p.latch.capitalize()),
            "source": p.source,
        }
        for f in _PLUG_FIELDS:
            if f.name not in row:
                row[f.name] = getattr(p, f.name, 0) or None
        if p.ferrule == "pin":  # data/plugs.toml gives a center conductor as its ferrule_mm
            row["conductor_mm"], row["ferrule_mm"] = row["ferrule_mm"], None
        if p.ferrule != "round":
            row["ferrules"] = None
        rows.append(row)
    return DataTable("plugs", "Plugs", "name", _PLUG_FIELDS, tuple(rows))


GAP = 4.0  # the least clear space between any two things in a cell, and to its edge
PAD = 5.0  # a cell's inner margin


def extent(*items: Any) -> tuple[float, float, float, float]:
    """The box (x0, y0, x1, y1) that ``items`` take, components and text included.

    Parameters
    ----------
    *items
        The shapes.

    Returns
    -------
    tuple[float, float, float, float]
        (x0, y0, x1, y1).
    """
    b = Drawing().add(*items).bounds()
    if b is None:
        raise ICTDesignError("Nothing to measure.")
    return b


def _face(p: Plug) -> Use:
    positions = 12 if p.ferrule == "mt" else 0
    face = plug_face(p.slug, positions, pins="unpinned", tone=_tone(p), numbers=False)
    return Use(face, scale(FACE_SCALE))


def _side(p: Plug) -> Use:
    return Use(plug_side(p.slug, _tone(p)), scale(SIDE_SCALE))


@cache
def _rows_y() -> tuple[float, float]:
    """Where every cell's drawings center and its facts start, below the name: the same in
    every cell, so they line up, and clear of the tallest face or side by ``GAP``."""
    name_bottom = extent(Text(0, 10, "Ag", 7.5, anchor="start"))[3]
    tops = [min(extent(_face(p))[1], extent(_side(p))[1]) for p in plugs().values()]
    bottoms = [max(extent(_face(p))[3], extent(_side(p))[3]) for p in plugs().values()]
    center = name_bottom + GAP - min(tops)
    first = Text(0, 0, "Ag", 3.8, anchor="start")
    facts_y = center + max(bottoms) + GAP - extent(first)[1]
    return center, facts_y


def cell_parts(p: Plug, x: float, y: float) -> list[list]:
    """What a plug's cell shows, one list per thing a reader tells apart (its name, face,
    side and facts), each placed from the real extent of the ones before it, ``GAP`` apart.

    Parameters
    ----------
    p
        The plug.
    x
        The cell's left edge.
    y
        The cell's top edge.

    Returns
    -------
    list[list]
        The groups of shapes.
    """
    center, facts_y = _rows_y()
    face, side = _face(p), _side(p)
    fx0, _, fx1, _ = extent(face)
    sx0 = extent(side)[0]
    face_x = x + PAD - fx0
    side_x = face_x + fx1 + GAP - sx0
    return [
        [Text(x + PAD, y + 10, p.name, 7.5, anchor="start", style="part-label")],
        [Use(face.component, translate(face_x, y + center) @ face.transform)],
        [Use(side.component, translate(side_x, y + center) @ side.transform)],
        [Text(x + PAD, y + facts_y + k * 6.2, line, 3.8, anchor="start", style="part-label")
         for k, line in enumerate(facts(p))],
    ]  # fmt: skip


def _cell(p: Plug, x: float, y: float) -> list:
    out: list = [Rect(x, y, CELL_W - 6, CELL_H - 6, rx=2.5, fill="#f3f2ee", stroke="#e2e0d9",
                      width=0.3)]  # fmt: skip
    return out + [it for part in cell_parts(p, x, y) for it in part]


def _legend(x: float, y: float) -> list:
    out: list = [Text(x + 5, y + 10, "Housing colors", 5.5, anchor="start", style="part-label")]
    seen: set[str] = set()
    k = 0
    for tone, label in TONE_LABELS.items():
        color = TONES[tone]
        if color in seen:
            continue
        seen.add(color)
        yy = y + 20 + k * 10
        out.append(Rect(x + 5, yy - 3.5, 14, 7, rx=1.2, style=f"housing-{tone}"))
        for j, line in enumerate(wrap(label, 3.8, CELL_W - 34)):
            out.append(Text(x + 23, yy + j * 4.4, line, 3.8, anchor="start",
                            style="part-label"))  # fmt: skip
        k += 1
    return out


def _field_guide_drawing() -> Drawing:
    """Every plug of ``data/plugs.toml`` in a cell (face at ×3.5 and side at ×1, the same
    for all, so sizes compare), with its cited facts, and a legend of the housing colors."""
    rows = list(plugs().values())
    cells = len(rows) + 1
    lines = -(-cells // COLUMNS)
    d = Drawing(view=(0, 0, COLUMNS * CELL_W - 6, lines * CELL_H - 6), units="mm", stroke=0.2,
                font=3, styles=dict(PART_STYLES), title="Connector field guide")  # fmt: skip
    for k, p in enumerate(rows):
        d.add(*_cell(p, (k % COLUMNS) * CELL_W, (k // COLUMNS) * CELL_H))
    k = len(rows)
    d.add(*_legend((k % COLUMNS) * CELL_W, (k // COLUMNS) * CELL_H))
    return d


def connector_field_guide() -> ReferenceSheet:
    """Every plug of ``parts.plugs``, face and side at one scale, with the ferrule, fiber and
    contact facts their data rows cite.

    >>> s = connector_field_guide()
    >>> s.title
    'Connector field guide: LC, SC, MU, FC, ST, E2000, SN, CS, MDC, MPO, MMC, RJ45 and F'
    >>> facts(plugs()["mpo"])
    ['MT ferrule 6.4 × 2.5 mm', '12 fibers a row, 0.25 mm apart; rows 0.5 mm', 'Key up, push-pull']
    """
    rows = list(plugs().values())
    names = [p.name for p in rows]
    listed = ", ".join(names[:-1]) + " and " + names[-1]
    alt = (
        f"A grid of {len(rows)} plugs, each with its mating face and side view at one scale: "
        + "; ".join(f"{p.name}: {', '.join(f.lower() for f in facts(p))}" for p in rows)
        + ". A legend gives the housing colors: "
        + ", ".join(f"{TONE_LABELS[t].lower()}" for t in TONE_LABELS)
        + "."
    )
    return ReferenceSheet(
        slug="connector-field-guide",
        title=f"Connector field guide: {listed}",
        lede=(
            f"Faces ×{FACE_SCALE:g} and sides ×{SIDE_SCALE:g}, the same for every plug, so "
            "their sizes compare. Fiber plugs are shown singlemode UPC."
        ),
        body=_field_guide_drawing(),
        alt=alt,
        notes=(
            "Ferrules, fiber pitches and contacts follow the sources; plug bodies are drawn "
            "in proportion, not to a standard. MPO and MMC are shown unpinned (female).",
        ),
        sources=(*dict.fromkeys(p.source for p in rows), TONE_SOURCE),
        verify=(
            "IEC 61754 interface standards and TIA-604 FOCIS (#79)",
            "ANSI/TIA-568.3-E colors (#77)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(plug_table(),),
        category="Connectors and pluggables",
        revision=3,  # r3: IBM Plex and the new logo
    )
