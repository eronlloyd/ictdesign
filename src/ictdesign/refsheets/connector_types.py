"""Reference sheet: every connector type the library draws, by family, each fiber plug's face
in both singlemode housing colors (UPC blue, APC green), its side, the standard or maker that
defines it and the facts its data row cites, with the end-face polishes drawn in profile and
the least return loss TIA-568.3 sets for each."""

from ..draw import Drawing, Rect, Text, Use, scale, translate
from ..parts.joins import join
from ..parts.plugs import (
    PART_STYLES,
    TONE_LABELS,
    TONE_SOURCE,
    Plug,
    Polish,
    plug_face,
    plug_side,
    plugs,
    polish_profile,
    polishes,
)
from .connectors import FERRULES, LATCHES, facts
from .data import DataTable, Field
from .layout import ReferenceSheet

FACE_SCALE = 2.6  # every face at this scale, so their sizes compare
SIDE_SCALE = 1.3
PROFILE_SCALE = 6.0  # the polish profiles
CELL_W, CELL_H = 118.0, 96.0
SMALL = 4.4  # the size of every fact on the sheet
COLUMNS = 5
RETURN_LOSS_JOIN = "lc-adapter"  # whose mated return loss the polish panel quotes
FAMILIES = {
    "simplex": "One round ferrule",
    "duplex": "Two ferrules in one plug (VSFF)",
    "mt": "Multi-fiber, MT ferrule",
    "copper": "Copper",
}  # the families the sheet groups plugs into, in order


def family(p: Plug) -> str:
    """The family a plug is grouped in on the sheet: ``simplex``, ``duplex``, ``mt`` or
    ``copper``.

    >>> [family(plugs()[s]) for s in ("lc", "cs", "mpo", "f")]
    ['simplex', 'duplex', 'mt', 'copper']
    """
    if p.ferrule in ("contacts", "pin"):
        return "copper"
    if p.ferrule == "mt":
        return "mt"
    return "duplex" if p.ferrules > 1 else "simplex"


def ordered() -> list[Plug]:
    """Every plug of ``data/plugs.toml``, family by family, in the data's order within one."""
    rows = list(plugs().values())
    return [p for f in FAMILIES for p in rows if family(p) == f]


def _fiber(p: Plug) -> bool:
    return family(p) != "copper"


def _cell(p: Plug, x: float, y: float) -> list:
    out: list = [Rect(x, y, CELL_W - 6, CELL_H - 6, rx=2.5, fill="#f3f2ee", stroke="#e2e0d9",
                      width=0.3),
                 Text(x + 5, y + 10, p.name, 7.5, anchor="start", style="part-label"),
                 Text(x + CELL_W - 11, y + 10, p.standard, SMALL, anchor="end",
                      style="part-label")]  # fmt: skip
    out.append(Text(x + 5, y + 17, FAMILIES[family(p)], SMALL, anchor="start",
                    style="part-label"))  # fmt: skip
    positions = 12 if p.ferrule == "mt" else 0
    cy = y + 37
    if _fiber(p):
        for cx, tone, label in ((x + 32, "smf-upc", "UPC"), (x + 80, "smf-apc", "APC")):
            out.append(Use(plug_face(p.slug, positions, "unpinned", tone, numbers=False),
                           translate(cx, cy) @ scale(FACE_SCALE)))  # fmt: skip
            out.append(Text(cx, y + 55, label, SMALL, style="part-label"))
    else:
        out.append(Use(plug_face(p.slug, 0, "", "copper", numbers=False),
                       translate(x + 56, cy) @ scale(FACE_SCALE)))  # fmt: skip
    out.append(Use(plug_side(p.slug, "smf-upc" if _fiber(p) else "copper"),
                   translate(x + 12, y + 66) @ scale(SIDE_SCALE)))  # fmt: skip
    for k, line in enumerate(facts(p)):
        out.append(Text(x + 5, y + 77 + k * 5.4, line, SMALL, anchor="start",
                        style="part-label"))  # fmt: skip
    return out


def return_loss_db(po: Polish) -> float | None:
    """The least return loss of a mated pair with this polish, dB, as ``data/joins.toml``
    gives it for an adapter (TIA-568.3).

    >>> [return_loss_db(p) for p in polishes().values()]
    [20, 40, 60]
    """
    return dict(join(RETURN_LOSS_JOIN).mated_return_loss_db).get(po.return_loss)


def _fiber_kind(po: Polish) -> str:
    return "Multimode" if po.tone.startswith("mmf") else "Singlemode"


def _polish_panel(x: float, y: float, w: float) -> list:
    out: list = [Rect(x, y, w, CELL_H - 6, rx=2.5, fill="#f3f2ee", stroke="#e2e0d9", width=0.3),
                 Text(x + 5, y + 10, "End-face polish", 7.5, anchor="start", style="part-label"),
                 Text(x + 5, y + 16, f"Ferrule tips in profile, ×{PROFILE_SCALE:g}; domes "
                      "exaggerated, angles to scale", SMALL, anchor="start",
                      style="part-label")]  # fmt: skip
    rows = list(polishes().values())
    col = w / len(rows)
    for k, po in enumerate(rows):
        cx = x + col * k + col / 2
        out.append(Use(polish_profile(po.slug), translate(cx - 14, y + 38) @ scale(PROFILE_SCALE)))
        out.append(Text(cx, y + 60, po.name, 6, style="part-label"))
        out.append(Text(cx, y + 66, po.title, SMALL, style="part-label"))
        angle = f"{po.angle_deg:g}° angled face" if po.angle_deg else "Square face, domed"
        out.append(Text(cx, y + 71.5, angle, SMALL, style="part-label"))
        rl = return_loss_db(po)
        out.append(Text(cx, y + 77, f"Mated return loss ≥ {rl:g} dB", SMALL,
                        style="part-label"))  # fmt: skip
        out.append(Rect(cx - 20, y + 80.5, 6, 4, rx=0.8, style=f"housing-{po.tone}"))
        out.append(Text(cx - 12, y + 84, _fiber_kind(po), SMALL,
                        anchor="start", style="part-label"))  # fmt: skip
    return out


def connector_types_drawing() -> Drawing:
    """Every plug of ``data/plugs.toml`` in a cell, family by family (faces ×2.4, UPC and APC
    for fiber, and sides ×1, the same for all), and a panel of the end-face polishes."""
    rows = ordered()
    span = 2  # cells the polish panel takes
    lines = -(-(len(rows) + span) // COLUMNS)
    d = Drawing(view=(0, 0, COLUMNS * CELL_W - 6, lines * CELL_H - 6), units="mm", stroke=0.2,
                font=3, styles=dict(PART_STYLES), title="Connector types")  # fmt: skip
    for k, p in enumerate(rows):
        d.add(*_cell(p, (k % COLUMNS) * CELL_W, (k // COLUMNS) * CELL_H))
    k = len(rows)
    if k % COLUMNS + span > COLUMNS:  # the panel starts a new line rather than wrap
        k += COLUMNS - k % COLUMNS
    d.add(*_polish_panel((k % COLUMNS) * CELL_W, (k // COLUMNS) * CELL_H, span * CELL_W - 6))
    return d


TYPE_FIELDS = (
    Field("name", "Connector"),
    Field("family", "Family"),
    Field("standard", "Standard or maker"),
    Field("ferrule", "Ferrule or contacts"),
    Field("ferrules", "Ferrules"),
    Field("ferrule_mm", "Ferrule diameter", "mm"),
    Field("ferrule_pitch_mm", "Ferrule pitch", "mm"),
    Field("ferrule_layout", "Ferrules"),
    Field("ferrule_w_mm", "Ferrule width", "mm"),
    Field("ferrule_h_mm", "Ferrule height", "mm"),
    Field("fiber_pitch_mm", "Fiber pitch", "mm"),
    Field("contacts", "Contacts"),
    Field("thread_mm", "Thread", "mm"),
    Field("coupling", "Coupling"),
    Field("polishes", "Housing colors shown"),
)
POLISH_FIELDS = (
    Field("name", "Polish"),
    Field("title", "Name"),
    Field("angle_deg", "End-face angle", "°"),
    Field("return_loss_db", "Mated return loss, least", "dB"),
    Field("color", "Housing color"),
)


def type_table() -> DataTable:
    """A row for each connector type: its family, standard or maker, the ferrule facts its data
    row cites (a fact it doesn't have is left out) and how it couples.

    >>> row = {r["id"]: r for r in type_table().rows}["cs"]
    >>> row["family"], row["ferrule_pitch_mm"], row["ferrule_layout"]
    ('Two ferrules in one plug (VSFF)', 3.8, 'Side by side')
    """
    rows = []
    for p in ordered():
        row: dict = {"id": p.slug, "name": p.name, "family": FAMILIES[family(p)],
                     "standard": p.standard or None,
                     "ferrule": FERRULES.get(p.ferrule, p.ferrule),
                     "coupling": LATCHES.get(p.latch, p.latch.capitalize()),
                     "polishes": "UPC blue, APC green" if _fiber(p) else None}  # fmt: skip
        for f in TYPE_FIELDS:
            if f.name not in row:
                row[f.name] = getattr(p, f.name, 0) or None
        if p.ferrule == "round" and p.ferrules > 1:
            row["ferrule_layout"] = p.ferrule_layout.replace("-", " ").capitalize()
        else:
            row["ferrule_layout"] = None
        if p.ferrule != "round":
            row["ferrules"] = row["ferrule_mm"] = None
        row["source"] = p.source
        rows.append(row)
    return DataTable("types", "Connector types", "name", TYPE_FIELDS, tuple(rows))


def polish_table() -> DataTable:
    """A row for each end-face polish: its angle, least mated return loss and housing color."""
    rows: list[dict] = []
    src = join(RETURN_LOSS_JOIN).return_loss_source
    for po in polishes().values():
        rows.append({"id": po.slug, "name": po.name, "title": po.title,
                     "angle_deg": po.angle_deg, "return_loss_db": return_loss_db(po),
                     "color": TONE_LABELS[po.tone], "source": f"{po.source}; {src}"})  # fmt: skip
    return DataTable("polishes", "End-face polishes", "name", POLISH_FIELDS, tuple(rows))


def connector_types() -> ReferenceSheet:
    """Every connector type of ``parts.plugs``, by family, faces in UPC blue and APC green and
    sides at one scale, with the standard or maker, the cited facts, and the polishes.

    >>> s = connector_types()
    >>> s.title
    'Connector types: 13 plugs and 3 end-face polishes'
    >>> [p.name for p in ordered()][:6]
    ['LC', 'SC', 'MU', 'FC', 'ST', 'E2000']
    """
    rows = ordered()
    pols = list(polishes().values())
    alt = (
        f"A grid of {len(rows)} connector plugs grouped by family, each with its mating face "
        "in singlemode UPC blue and APC green (copper plugs in gray), its side view at one "
        "scale, its standard or maker and its facts. "
        + " ".join(
            f"{FAMILIES[f]}: "
            + "; ".join(
                f"{p.name} ({p.standard}), {', '.join(x.lower() for x in facts(p))}"
                for p in rows
                if family(p) == f
            )
            + "."
            for f in FAMILIES
        )  # fmt: skip
        + " A panel draws the end-face polishes in profile: "
        + "; ".join(
            f"{po.name}, {po.title.lower()}, "
            + (f"{po.angle_deg:g}° angled face" if po.angle_deg else "square domed face")
            + f", mated return loss at least {return_loss_db(po):g} dB, "
            + _fiber_kind(po).lower()
            for po in pols
        )
        + "."
    )
    sources = (
        *dict.fromkeys(p.source for p in rows),
        *dict.fromkeys(po.source for po in pols),
        join(RETURN_LOSS_JOIN).return_loss_source,
        TONE_SOURCE,
    )
    return ReferenceSheet(
        slug="connector-types",
        title=f"Connector types: {len(rows)} plugs and {len(pols)} end-face polishes",
        lede=(
            f"Faces ×{FACE_SCALE:g} and sides ×{SIDE_SCALE:g}, the same for every plug. Fiber "
            "faces are drawn in both singlemode housing colors: UPC blue and APC green."
        ),
        body=connector_types_drawing(),
        alt=alt,
        notes=(
            "Ferrules, pitches and contacts follow the sources; plug bodies are drawn in "
            "proportion, not to a standard. MPO and MMC are shown unpinned (female), "
            "E2000 with its shutter open. Which polishes a maker offers varies by connector.",
        ),
        sources=sources,
        verify=(
            "IEC 61754 interface standards and TIA-604 FOCIS (#79)",
            "ANSI/TIA-568.3-E colors and return loss (#77)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(type_table(), polish_table()),
    )
