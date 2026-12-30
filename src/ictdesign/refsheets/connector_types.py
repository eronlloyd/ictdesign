"""Reference sheet: every connector type the library draws, by family, each fiber plug's face
in both singlemode housing colors (UPC blue, APC green), its side, the standard or maker that
defines it and the facts its data row cites, with the end-face polishes drawn in profile and
the least return loss TIA-568.3 sets for each."""

from functools import cache

from ..draw import Drawing, Rect, Text, Use, scale, translate, wrap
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
from .connectors import FERRULES, GAP, LATCHES, PAD, extent, facts
from .data import DataTable, Field
from .layout import ReferenceSheet

FACE_SCALE = 2.6  # every face at this scale, so their sizes compare
SIDE_SCALE = 1.3
_PROFILE_SCALE = 6.0  # the polish profiles
CELL_W, CELL_H = 130.0, 116.0
SMALL = 5.0  # the size of every fact on the sheet
LINE = 5.7  # from one line of facts to the next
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

    Parameters
    ----------
    p
        The plug.

    Returns
    -------
    str
        The family.

    Examples
    --------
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


def _faces(p: Plug) -> list[tuple[str, Use]]:
    """Each face a plug's cell shows, with its label: UPC and APC for fiber, one for copper."""
    positions = 12 if p.ferrule == "mt" else 0
    if not _fiber(p):
        return [
            (
                "",
                Use(plug_face(p.slug, 0, pins="", tone="copper", numbers=False), scale(FACE_SCALE)),
            )
        ]
    return [(label, Use(plug_face(p.slug, positions, pins="unpinned", tone=tone, numbers=False),
                        scale(FACE_SCALE)))
            for label, tone in (("UPC", "smf-upc"), ("APC", "smf-apc"))]  # fmt: skip


def _side(p: Plug) -> Use:
    return Use(plug_side(p.slug, "smf-upc" if _fiber(p) else "copper"), scale(SIDE_SCALE))


def title(p: Plug) -> str:
    """A plug's name on the sheet, with the compatible connectors drawn the same.

    Parameters
    ----------
    p
        The plug.

    Returns
    -------
    str
        The name.

    Examples
    --------
    >>> title(plugs()["mpo"]), title(plugs()["lc"])
    ('MPO and MTP', 'LC')
    """
    return " and ".join([p.name, *(name for name, _ in p.variants)])


def _name(p: Plug, x: float, y: float) -> Text:
    return Text(x + PAD, y + 10, title(p), 7.5, anchor="start", style="part-label")


def _family(p: Plug, x: float, y: float) -> Text:
    return Text(x + PAD, y + 18, FAMILIES[family(p)], SMALL, anchor="start", style="part-label")


@cache
def _grid() -> dict[str, float]:
    """Where things sit in every cell, the same in each so they line up, each clear of the
    one above by ``GAP`` at its tallest: the face columns' centers, the faces' center line,
    the labels' baseline, the side views' center line and the first fact's baseline."""
    rows = list(plugs().values())
    faces = [extent(f) for p in rows for _, f in _faces(p)]
    sides = [extent(_side(p)) for p in rows]
    width = max(b[2] - b[0] for b in faces)
    small = extent(Text(0, 0, "Ag", SMALL))  # a line of small text about its baseline
    g: dict[str, float] = {"left": PAD + width / 2, "right": CELL_W - 6 - PAD - width / 2}
    g["faces"] = extent(_family(rows[0], 0, 0))[3] + GAP - min(b[1] for b in faces)
    g["labels"] = g["faces"] + max(b[3] for b in faces) + GAP - small[1]
    g["sides"] = g["labels"] + small[3] + GAP - min(b[1] for b in sides)
    g["facts"] = g["sides"] + max(b[3] for b in sides) + GAP - small[1]
    return g


def _fact_lines(p: Plug) -> list[str]:
    """A plug's facts, each wrapped to the cell's width."""
    return [part for line in facts(p) for part in wrap(line, SMALL, CELL_W - 6 - 2 * PAD)]


def cell_parts(p: Plug, x: float, y: float) -> list[list]:
    """What a plug's cell shows, one list per thing a reader tells apart (its name and family,
    standard, each face and its label, its side and its facts), ``GAP`` apart at least.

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
    g = _grid()
    out: list[list] = [
        [_name(p, x, y)],
        [_family(p, x, y)],
        [Text(x + CELL_W - 6 - PAD, y + 10, p.standard, SMALL, anchor="end",
              style="part-label")],
    ]  # fmt: skip
    faces = _faces(p)
    columns = (g["left"], g["right"]) if len(faces) > 1 else ((g["left"] + g["right"]) / 2,)
    for cx, (label, face) in zip(columns, faces, strict=True):
        out.append([Use(face.component, translate(x + cx, y + g["faces"]) @ face.transform)])
        if label:
            out.append([Text(x + cx, y + g["labels"], label, SMALL, style="part-label")])
    side = _side(p)
    out.append([Use(side.component, translate(x + PAD - extent(side)[0], y + g["sides"])
                    @ side.transform)])  # fmt: skip
    out.append([Text(x + PAD, y + g["facts"] + k * LINE, line, SMALL, anchor="start",
                     style="part-label") for k, line in enumerate(_fact_lines(p))])  # fmt: skip
    return out


def _cell(p: Plug, x: float, y: float) -> list:
    out: list = [Rect(x, y, CELL_W - 6, CELL_H - 6, rx=2.5, fill="#f3f2ee", stroke="#e2e0d9",
                      width=0.3)]  # fmt: skip
    return out + [it for part in cell_parts(p, x, y) for it in part]


def return_loss_db(po: Polish) -> float | None:
    """The least return loss of a mated pair with this polish, dB, as ``data/joins.toml``
    gives it for an adapter (TIA-568.3).

    Parameters
    ----------
    po
        The polish.

    Returns
    -------
    float | None
        The return loss, in dB, or None.

    Examples
    --------
    >>> [return_loss_db(p) for p in polishes().values()]
    [20, 40, 60]
    """
    return dict(join(RETURN_LOSS_JOIN).mated_return_loss_db).get(po.return_loss)


def _fiber_kind(po: Polish) -> str:
    return "Multimode" if po.tone.startswith("mmf") else "Singlemode"


def polish_parts(x: float, y: float, w: float) -> list[list]:
    """What the polish panel shows, one list per thing a reader tells apart (its heading, and
    for each polish its profile, its facts and its color), ``GAP`` apart at least.

    Parameters
    ----------
    x
        The panel's left edge.
    y
        The panel's top edge.
    w
        The panel's width.

    Returns
    -------
    list[list]
        The groups of shapes.
    """
    out: list[list] = [[
        Text(x + PAD, y + 10, "End-face polish", 7.5, anchor="start", style="part-label"),
        Text(x + PAD, y + 17, f"Ferrule tips in profile, ×{_PROFILE_SCALE:g}; domes "
             "exaggerated, angles to scale", SMALL, anchor="start", style="part-label"),
    ]]  # fmt: skip
    small = extent(Text(0, 0, "Ag", SMALL))
    rows = list(polishes().values())
    profiles = [Use(polish_profile(po.slug), scale(_PROFILE_SCALE)) for po in rows]
    boxes = [extent(u) for u in profiles]
    top = extent(*out[0])[3] + GAP
    mid = top - min(b[1] for b in boxes)
    name_y = mid + max(b[3] for b in boxes) + GAP - extent(Text(0, 0, "Ag", 6))[1]
    col = w / len(rows)
    for k, (po, u, b) in enumerate(zip(rows, profiles, boxes, strict=True)):
        cx = x + col * k + col / 2
        out.append([Use(u.component, translate(cx - (b[0] + b[2]) / 2, mid) @ u.transform)])
        angle = f"{po.angle_deg:g}° angled face" if po.angle_deg else "Square face, domed"
        lines = [po.title, angle, f"Mated return loss ≥ {return_loss_db(po):g} dB"]
        block = [Text(cx, name_y, po.name, 6, style="part-label")]
        block += [Text(cx, name_y + 6 + k * LINE, line, SMALL, style="part-label")
                  for k, line in enumerate(lines)]  # fmt: skip
        out.append(block)
        swatch_y = extent(*block)[3] + GAP
        kind = Text(cx - 6, swatch_y - small[1], _fiber_kind(po), SMALL, anchor="start",
                    style="part-label")  # fmt: skip
        out.append([Rect(cx - 14, swatch_y, 6, small[3] - small[1], rx=0.8,
                         style=f"housing-{po.tone}"), kind])  # fmt: skip
    return out


def _polish_panel(x: float, y: float, w: float) -> list:
    out: list = [Rect(x, y, w, CELL_H - 6, rx=2.5, fill="#f3f2ee", stroke="#e2e0d9", width=0.3)]
    return out + [it for part in polish_parts(x, y, w) for it in part]


def _connector_types_drawing() -> Drawing:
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


_TYPE_FIELDS = (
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
    Field("variants", "Compatible variants drawn the same"),
)
_POLISH_FIELDS = (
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
                     "polishes": "UPC blue, APC green" if _fiber(p) else None,
                     "variants": "; ".join(f"{n}: {how}" for n, how in p.variants)
                     or None}  # fmt: skip
        for f in _TYPE_FIELDS:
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
    return DataTable("types", "Connector types", "name", _TYPE_FIELDS, tuple(rows))


def _polish_table() -> DataTable:
    """A row for each end-face polish: its angle, least mated return loss and housing color."""
    rows: list[dict] = []
    src = join(RETURN_LOSS_JOIN).return_loss_source
    for po in polishes().values():
        rows.append({"id": po.slug, "name": po.name, "title": po.title,
                     "angle_deg": po.angle_deg, "return_loss_db": return_loss_db(po),
                     "color": TONE_LABELS[po.tone], "source": f"{po.source}; {src}"})  # fmt: skip
    return DataTable("polishes", "End-face polishes", "name", _POLISH_FIELDS, tuple(rows))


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
        + "".join(f" {name} is {how}." for p in rows for name, how in p.variants)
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
        body=_connector_types_drawing(),
        alt=alt,
        notes=(
            " ".join(
                [
                    "Plug bodies are drawn in proportion; ferrules, pitches and contacts follow "
                    "the sources. MPO and MMC are unpinned, E2000's shutter open.",
                    *(
                        f"{name} is compatible with {p.name} and drawn as it."
                        for p in rows
                        for name, _ in p.variants
                    ),
                ]
            ),
        ),  # fmt: skip
        sources=sources,
        verify=(
            "IEC 61754 interface standards and TIA-604 FOCIS (#79)",
            "ANSI/TIA-568.3-E colors and return loss (#77)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(type_table(), _polish_table()),
        category="Connectors and pluggables",
        revision=3,  # r3: IBM Plex and the new logo
    )
