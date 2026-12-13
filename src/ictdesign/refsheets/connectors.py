"""Reference sheet: a field guide to connectors, each plug's face and side drawn to one scale,
with the facts its data row cites, and the TIA-568 housing colors."""

from ..draw import Drawing, Rect, Text, Use, scale, translate, wrap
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
CELL_W, CELL_H = 118.0, 92.0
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
FIBER_TONE = "smf-upc"


def _tone(p: Plug) -> str:
    return "copper" if p.ferrule in ("contacts", "pin") else FIBER_TONE


def facts(p: Plug) -> list[str]:
    """What a plug's data row cites (its ferrule, fibers, contacts or thread) as short lines,
    and how it latches; never the body proportions, which are drawn, not sourced."""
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
PLUG_FIELDS = (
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
        for f in PLUG_FIELDS:
            if f.name not in row:
                row[f.name] = getattr(p, f.name, 0) or None
        if p.ferrule == "pin":  # data/plugs.toml gives a center conductor as its ferrule_mm
            row["conductor_mm"], row["ferrule_mm"] = row["ferrule_mm"], None
        if p.ferrule != "round":
            row["ferrules"] = None
        rows.append(row)
    return DataTable("plugs", "Plugs", "name", PLUG_FIELDS, tuple(rows))


def _cell(p: Plug, x: float, y: float) -> list:
    tone = _tone(p)
    out: list = [Rect(x, y, CELL_W - 6, CELL_H - 6, rx=2.5, fill="#f3f2ee", stroke="#e2e0d9",
                      width=0.3),
                 Text(x + 5, y + 10, p.name, 7.5, anchor="start", style="part-label")]  # fmt: skip
    positions = 12 if p.ferrule == "mt" else 0
    out.append(Use(plug_face(p.slug, positions, "unpinned", tone, numbers=False),
                   translate(x + 27, y + 40) @ scale(FACE_SCALE)))  # fmt: skip
    out.append(Use(plug_side(p.slug, tone), translate(x + 57, y + 40) @ scale(SIDE_SCALE)))
    for k, line in enumerate(facts(p)):
        out.append(Text(x + 5, y + 66 + k * 6.2, line, 3.8, anchor="start", style="part-label"))
    return out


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


def field_guide_drawing() -> Drawing:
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
        body=field_guide_drawing(),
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
    )
