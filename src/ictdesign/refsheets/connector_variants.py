"""Reference sheet: the variants of one connector a reader has to tell apart: the TIA-568.3
housing colors by fiber and polish, the end-face polishes in profile, MPO guide pins (pinned
and unpinned) and the fiber counts of MT ferrules (MPO-8, MPO-12, MPO-24 and MMC), each drawn
from ``parts.plugs``."""

from ..draw import Drawing, Rect, Text, Use, scale, translate
from ..parts.plugs import PART_STYLES, TONE_LABELS, TONE_SOURCE, plug, plug_face, polishes
from .connector_types import RETURN_LOSS_JOIN, polish_parts
from .connectors import GAP, PAD, extent
from .data import DataTable, Field
from .layout import ReferenceSheet

FACE_SCALE = 3.5  # every face at this scale, so their sizes compare
WIDTH = 600.0  # the drawing's width, mm
_BAND_H = 96.0  # each band's height
SMALL = 5.0
_COLOR_PLUG = "sc"  # whose face shows the housing colors: one large ferrule, one color
COLORS = ("smf-upc", "smf-apc", "mmf", "mmf-om3", "mmf-om5")  # TONE_LABELS, fiber only
_PIN_TONE = "smf-apc"
_MT_COUNTS = (("mpo", 8), ("mpo", 12), ("mpo", 24), ("mmc", 12), ("mmc", 16), ("mmc", 24))
_MT_TONE = "mmf-om3"


def _band(x: float, y: float, title: str, lede: str) -> list:
    return [
        Rect(x, y, WIDTH, _BAND_H - 6, rx=2.5, fill="#f3f2ee", stroke="#e2e0d9", width=0.3),
        Text(x + PAD, y + 10, title, 7.5, anchor="start", style="part-label"),
        Text(x + PAD, y + 17, lede, SMALL, anchor="start", style="part-label"),
    ]


def _row(x: float, y: float, cells: list[tuple[Use, list[str]]]) -> list:
    """Faces in a row across the band, centered in equal columns on one center line, their
    labels under them."""
    col = WIDTH / len(cells)
    boxes = [extent(u) for u, _ in cells]
    top = y + 17 + GAP + 4
    mid = top - min(b[1] for b in boxes)
    label_y = mid + max(b[3] for b in boxes) + GAP + 4
    out: list = []
    for k, ((u, lines), b) in enumerate(zip(cells, boxes, strict=True)):
        cx = x + col * k + col / 2
        out.append(Use(u.component, translate(cx - (b[0] + b[2]) / 2, mid) @ u.transform))
        for i, line in enumerate(lines):
            size = 6.0 if i == 0 else SMALL
            out.append(Text(cx, label_y + i * 6.2, line, size, style="part-label"))
    return out


def _face(slug: str, positions: int, pins: str, tone: str) -> Use:
    return Use(plug_face(slug, positions, pins=pins, tone=tone, numbers=False), scale(FACE_SCALE))


def _connector_variants_drawing() -> Drawing:
    """Four bands, one under another: housing colors, end-face polishes, guide pins and MT
    fiber counts."""
    d = Drawing(view=(0, 0, WIDTH, 4 * _BAND_H - 6), units="mm", stroke=0.2, font=3,
                styles=dict(PART_STYLES), title="Connector variants")  # fmt: skip
    y = 0.0
    sc = plug(_COLOR_PLUG).name
    d.add(*_band(0, y, "Housing colors", f"{sc} faces ×{FACE_SCALE:g}: the color says the "
                 "fiber and, on singlemode, the polish"))  # fmt: skip
    d.add(*_row(0, y, [(_face(_COLOR_PLUG, 0, "", t), [TONE_LABELS[t]]) for t in COLORS]))
    y += _BAND_H
    d.add(Rect(0, y, WIDTH, _BAND_H - 6, rx=2.5, fill="#f3f2ee", stroke="#e2e0d9", width=0.3))
    d.add(*(it for part in polish_parts(0, y, WIDTH) for it in part))
    y += _BAND_H
    mpo = plug("mpo")
    d.add(*_band(0, y, "Guide pins", f"MPO-12 faces ×{FACE_SCALE:g}, key up: "
                 f"{mpo.pin_mm:g} mm steel pins, or the holes that take them"))  # fmt: skip
    pins = [(_face("mpo", 12, "pinned", _PIN_TONE), ["Pinned", "male"]),
            (_face("mpo", 12, "unpinned", _PIN_TONE), ["Unpinned", "female"])]  # fmt: skip
    d.add(*_row(0, y, pins))
    y += _BAND_H
    d.add(*_band(0, y, "MT fiber counts", f"Faces ×{FACE_SCALE:g}, unpinned: lit fibers as "
                 "light points, unused places as faint rings"))  # fmt: skip
    d.add(*_row(0, y, [(_face(s, n, "unpinned", _MT_TONE), [f"{plug(s).name}-{n}", _rows(n)])
                       for s, n in _MT_COUNTS]))  # fmt: skip
    return d


def _rows(n: int) -> str:
    if n == 8:
        return "Outer 8 of a 12-fiber row"
    return f"{n} fibers, {'two rows' if n > 16 else 'one row'}"


_VARIANT_FIELDS = (
    Field("name", "Variant"),
    Field("kind", "Kind"),
    Field("connector", "Connector"),
    Field("detail", "What tells it apart"),
)


def variant_table() -> DataTable:
    """A row for each variant the sheet draws: housing color, polish, guide pins or fiber
    count, with the source of each.

    >>> t = variant_table()
    >>> [r["name"] for r in t.rows if r["kind"] == "Fiber count"]
    ['MPO-8', 'MPO-12', 'MPO-24', 'MMC-12', 'MMC-16', 'MMC-24']
    """
    rows: list[dict] = []
    sc = plug(_COLOR_PLUG)
    for t in COLORS:
        rows.append({"id": f"color-{t}", "name": TONE_LABELS[t], "kind": "Housing color",
                     "connector": sc.name, "detail": TONE_LABELS[t],
                     "source": TONE_SOURCE})  # fmt: skip
    for po in polishes().values():
        angle = f"{po.angle_deg:g}° angled face" if po.angle_deg else "Square face, domed"
        rows.append({"id": f"polish-{po.slug}", "name": po.name, "kind": "Polish",
                     "connector": "Any ferrule", "detail": f"{po.title}, {angle}",
                     "source": po.source})  # fmt: skip
    mpo = plug("mpo")
    for pins, word in (("pinned", "male"), ("unpinned", "female")):
        rows.append({"id": f"pins-{pins}", "name": pins.capitalize(), "kind": "Guide pins",
                     "connector": "MPO", "detail": f"{word.capitalize()}, {mpo.pin_mm:g} mm pins"
                     if pins == "pinned" else f"{word.capitalize()}, guide holes",
                     "source": mpo.source})  # fmt: skip
    for s, n in _MT_COUNTS:
        p = plug(s)
        rows.append({"id": f"{s}-{n}", "name": f"{p.name}-{n}", "kind": "Fiber count",
                     "connector": p.name, "detail": _rows(n), "source": p.source})  # fmt: skip
    return DataTable("variants", "Connector variants", "name", _VARIANT_FIELDS, tuple(rows))


def connector_variants() -> ReferenceSheet:
    """The variants of a connector to tell apart: housing colors, polishes, guide pins and MT
    fiber counts, drawn from ``parts.plugs``.

    >>> s = connector_variants()
    >>> s.title
    'Connector variants: colors, polishes, pins and fiber counts'
    """
    table = variant_table()
    colors = "; ".join(TONE_LABELS[t] for t in COLORS)
    pols = "; ".join(
        f"{po.name}, {po.angle_deg:g}° angled" if po.angle_deg else f"{po.name}, square"
        for po in polishes().values()
    )
    counts = ", ".join(f"{plug(s).name}-{n}" for s, n in _MT_COUNTS)
    alt = (
        f"Four bands of connector faces. Housing colors on {plug(_COLOR_PLUG).name} faces: "
        f"{colors}. End-face polishes in profile: {pols}. MPO-12 faces pinned (male, "
        f"{plug('mpo').pin_mm:g} mm steel pins) and unpinned (female, guide holes). MT fiber "
        f"counts: {counts}, lit fibers as light points and unused places as faint rings."
    )
    sources = tuple(dict.fromkeys(str(r["source"]) for r in table.rows))
    from ..parts.joins import join

    sources += (join(RETURN_LOSS_JOIN).return_loss_source,)
    return ReferenceSheet(
        slug="connector-variants",
        title="Connector variants: colors, polishes, pins and fiber counts",
        lede=(
            "What to check before two plugs meet: the housing color, the end-face polish, the "
            "guide pins and, on a multi-fiber plug, how many fibers it carries."
        ),
        body=_connector_variants_drawing(),
        alt=alt,
        notes=(
            "Faces are drawn looking into the plug, key up; position 1 is on the left. Domes "
            "are exaggerated to show; angles are to scale.",
        ),
        sources=sources,
        verify=(
            "ANSI/TIA-568.3-E colors and return loss (#77)",
            "IEC 61754 interface standards and TIA-604 FOCIS (#79)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(table,),
        category="Connectors and pluggables",
        revision=3,  # r3: IBM Plex and the new logo
    )
