"""Reference sheets on testing fiber, from ``optical.testing`` and ``optical.otdr``.

* ``otdr_event_signatures``: what each kind of event looks like on a trace, a reflective
  connection, a splice, a gainer, a ghost and the end, each planted in a synthetic trace, and
  why a splice is measured from both ends.
* ``tier1_testing``: the one-, two- and three-cord reference methods, what each leaves in the
  reading, and the limits for one channel worked out by each.
* ``end_face_zones``: an end face's inspection zones to scale and the defects and scratches
  allowed in each, for every set of criteria in ``data/inspection.toml``.
"""

from ..cabling.assemblies import End
from ..cabling.channels import Bulk, Channel, Equipment, Part
from ..draw import Circle, Drawing, Line, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..optical import otdr, testing
from ..optical.otdr import SyntheticEvent
from ..optical.otdr.draw import trace_drawing
from .blocks import GAP_MM, Block, caption, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
OTDR_SOURCE = ("Synthetic traces (optical.otdr.synthesize) with each kind of event planted; "
               "illustrative losses and reflectances, not measured or standard values")  # fmt: skip
LENGTH_M = 3000.0
PULSE_NS = 30
# Each signature: its name, the event planted, the window around it, and what to read.
SIGNATURES = (
    (
        "Reflective: a connection",
        SyntheticEvent(800.0, 0.3, -40.0, "connection"),
        "A spike (light reflected at the glass-air-glass gap) and a step down (its loss). The "
        "spike's height gives the reflectance; the dead zone after it hides the next few meters.",
    ),
    (
        "Non-reflective: a fusion splice",
        SyntheticEvent(1200.0, 0.08, None, "splice"),
        "A step down with no spike. A bend looks the same but loses more at 1550 nm than at "
        "1310 nm.",
    ),
    (
        "Gainer: a splice to a fiber with a smaller mode field",
        SyntheticEvent(2200.0, -0.06, None, "gainer"),
        "A step up: the fiber after the splice scatters more light back, so the trace rises. It "
        "is not gain; the splice still loses light, shown from the other end.",
    ),
    (
        "Ghost: an echo of the connection",
        SyntheticEvent(1600.0, 0.0, -62.0, "ghost"),
        "A small spike with no loss after it, at twice the distance of the strong reflection at "
        "800 m. "
        "Nothing is there: check that the distance matches an echo before hunting for it.",
    ),
    (
        "End of the fiber",
        None,
        "A large reflection (an open, cleaved end) or none (a break at an angle), then noise. "
        "Distance to the event is the fiber's length.",
    ),
)
# The splice measured from both ends: the A to B trace reads a gain, the B to A trace a loss.
GAINER_DB, LOSER_DB = -0.06, 0.18


def signature_traces() -> otdr.Trace:
    """One synthetic trace with every signature planted along it."""
    events = [e for _, e, _ in SIGNATURES if e is not None]
    return otdr.synthesize(events, LENGTH_M, pulse_width_ns=PULSE_NS, seed=7, noise_db=0.01)


def _window(e: SyntheticEvent | None) -> tuple[float, float]:
    at = LENGTH_M if e is None else e.position_m
    return (max(0.0, at - 120.0), min(LENGTH_M + 80.0, at + 120.0))


def signature_table() -> DataTable:
    """The signatures as data: each event planted and what to read in it.

    >>> signature_table().rows[0]["reflectance_db"]
    -40.0
    """
    rows: tuple[Row, ...] = tuple(
        {"id": (e.name if e else "end"), "signature": name,
         "position_m": e.position_m if e else LENGTH_M, "loss_db": e.loss_db if e else None,
         "reflectance_db": e.reflectance_db if e else None, "read": text, "source": OTDR_SOURCE}
        for name, e, text in SIGNATURES)  # fmt: skip
    return DataTable("signatures", "OTDR event signatures", "signature",
                     (Field("signature", "Event"), Field("position_m", "Planted at", "m"),
                      Field("loss_db", "Loss planted", "dB"),
                      Field("reflectance_db", "Reflectance planted", "dB"),
                      Field("read", "What to read")), rows)  # fmt: skip


def bidirectional_rows() -> list[tuple[str, str]]:
    """A gainer measured from both ends, and the true loss: the average.

    >>> bidirectional_rows()[-1]
    ('Average: the splice loss', '0.06 dB')
    """
    avg = testing.bidirectional_loss_db(GAINER_DB, LOSER_DB)
    return [("A to B reading", f"{GAINER_DB:+.2f} dB"), ("B to A reading", f"{LOSER_DB:+.2f} dB"),
            ("Average: the splice loss", f"{avg:.2f} dB")]  # fmt: skip


def signatures_drawing() -> Drawing:
    """A zoomed panel of each signature with its caption, and the bidirectional table."""
    t = signature_traces()
    cells: list[Block] = []
    for k, (name, e, text) in enumerate(SIGNATURES, 1):
        panel = trace_drawing(t, table=False, summary=False, width_mm=84.0, height_mm=42.0,
                              title=f"{k}. {name}", window_m=_window(e))  # fmt: skip
        cells.append(column([drawing(panel), caption(text, panel.view[2])], GAP_MM / 3))
    bi = Table("6. Measure splices from both ends",
               [Column("Trace", 46), Column("Loss", 22, "end")], bidirectional_rows(),
               size=FONT_MM)  # fmt: skip
    why = paragraph(
        "Fibers with different mode fields scatter back different amounts, so one direction "
        "reads high and the other low, even a gain. The average of the two is the splice's "
        "loss (optical.testing.bidirectional_loss_db).", 78.0, FONT_MM * 0.85)  # fmt: skip
    cells.append(column([table(bi), why], GAP_MM / 2))
    return compose([cells[:3], cells[3:]], "OTDR event signatures")


def otdr_event_signatures() -> ReferenceSheet:
    """What each kind of event looks like on an OTDR trace.

    >>> s = otdr_event_signatures()
    >>> s.slug, s.category
    ('otdr-event-signatures', 'Testing and OTDR')
    """
    alt = (
        "Six panels, each zoomed in on one event of a synthetic trace: "
        + "; ".join(f"{k}. {n}: {t}" for k, (n, _, t) in enumerate(SIGNATURES, 1))
        + ". 6. A table of a gainer read from both ends: "
        + "; ".join(f"{a} {b}" for a, b in bidirectional_rows())
        + "."
    )
    return ReferenceSheet(
        slug="otdr-event-signatures",
        title="OTDR event signatures: reflective, non-reflective, gainer, ghost",
        lede=(
            "An OTDR reads the light a fiber scatters back. Each kind of event leaves its own "
            "shape on the trace: learn the five shapes and a trace reads like a map of the "
            "fiber."
        ),
        body=signatures_drawing(),
        alt=alt,
        notes=(
            "The events are planted in a synthetic trace with illustrative values; a real "
            "trace adds noise and the instrument's own dead zones. Limits for each event are "
            "in optical.testing.otdr_events and the OTDR walkthrough.",
        ),
        sources=(OTDR_SOURCE,),
        verify=("IEC 61746 and Telcordia SR-4731 terms (#152, #153)",),
        formats=("letter", "a4"),
        data=(signature_table(),),
        category="Testing and OTDR",
    )


# --- Tier 1 --------------------------------------------------------------------------------

METHODS = (
    (
        "one-cord",
        "1 cord",
        "Zero the meter through the launch cord alone. The reading holds the "
        "link and both end connections: the method ANSI/TIA-568.3 prefers.",
    ),
    (
        "two-cord",
        "2 cords",
        "Zero through the launch and receive cords mated. One end "
        "connection is left out of the reading.",
    ),
    (
        "three-cord",
        "3 cords",
        "Zero through launch, a reference cord and receive cord. The "
        "reading holds neither end connection; use it when the ports don't match the cords.",
    ),
)


def tier1_channel() -> Channel:
    """The example: a 500 m OS2 link, spliced to pigtails at both ends, between two panels."""
    return Channel((Equipment("ODF A", "lc"), Bulk("Pigtail", "smf-os2", 2, a=End("lc")),
                    Part("fusion-splice-40"), Bulk("Feeder", "smf-os2", 500),
                    Part("fusion-splice-40"), Bulk("Pigtail", "smf-os2", 2, b=End("lc")),
                    Equipment("ODF B", "lc")))  # fmt: skip


def limit_rows() -> list[tuple[str, ...]]:
    """The example's Tier 1 limit by method at 1310 and 1550 nm.

    >>> limit_rows()[0]
    ('1 cord', '2', '2.60 dB', '2.60 dB')
    """
    ch = tier1_channel()
    out: list[tuple[str, ...]] = []
    for slug, name, _ in METHODS:
        a, b = (testing.loss_limit(ch, nm, method=slug) for nm in (1310, 1550))
        out.append((name, f"{a.end_connections}", f"{a.limit_db:.2f} dB", f"{b.limit_db:.2f} dB"))
    return out


def limit_table() -> DataTable:
    """The limits as data.

    >>> limit_table().rows[2]["end_connections"]
    0
    """
    ch = tier1_channel()
    rows: list[Row] = []
    for slug, name, text in METHODS:
        a, b = (testing.loss_limit(ch, nm, method=slug) for nm in (1310, 1550))
        rows.append({"id": slug, "method": name, "end_connections": a.end_connections,
                     "limit_1310_db": round(a.limit_db, 3), "limit_1550_db": round(b.limit_db, 3),
                     "what": text,
                     "source": "optical.testing.loss_limit, ANSI/TIA-568.3-D maxima"})  # fmt: skip
    return DataTable("limits", "Tier 1 limits by reference method", "method",
                     (Field("method", "Reference"), Field("end_connections", "End connections in"),
                      Field("limit_1310_db", "Limit at 1310 nm", "dB"),
                      Field("limit_1550_db", "Limit at 1550 nm", "dB"),
                      Field("what", "What the reading holds")), tuple(rows))  # fmt: skip


CORDS = {"one-cord": 1, "two-cord": 2, "three-cord": 3}


def _setup(x: float, y: float, cords: int, w: float) -> list:
    """A source, its reference cords and the meter, as they are when the meter is zeroed."""
    out: list = []
    bw, bh = 22.0, 10.0
    out.append(Rect(x, y, bw, bh, fill="#dbe9f6", stroke=INK, width=0.25, layer="data"))
    out.append(Text(x + bw / 2, y + bh / 2, "Source", FONT_MM * 0.85, color=INK, layer="labels"))
    mx = x + w - bw
    out.append(Rect(mx, y, bw, bh, fill="#dbe9f6", stroke=INK, width=0.25, layer="data"))
    out.append(Text(mx + bw / 2, y + bh / 2, "Meter", FONT_MM * 0.85, color=INK, layer="labels"))
    span = mx - (x + bw)
    names = {1: ("launch",), 2: ("launch", "receive"), 3: ("launch", "reference", "receive")}[cords]
    seg = span / len(names)
    for k, n in enumerate(names):
        x0 = x + bw + k * seg
        out.append(Line(x0, y + bh / 2, x0 + seg, y + bh / 2, stroke="#e6a100", width=1.2,
                        layer="data"))  # fmt: skip
        out.append(Text(x0 + seg / 2, y - 2.5, f"{n} cord", FONT_MM * 0.75, color=MUTED,
                        layer="labels"))  # fmt: skip
        if k:
            out.append(Rect(x0 - 1.5, y + bh / 2 - 2, 3, 4, fill=INK, layer="data"))
    return out


def methods_drawing() -> Drawing:
    """The three ways to zero the meter, with what each leaves in the reading."""
    w = 120.0
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, title="Reference methods")
    y = 0.0
    for slug, name, text in METHODS:
        d.add(Text(0, y, f"{name} reference ({slug})", FONT_MM, color=INK, anchor="start",
                   valign="top", layer="notes"))  # fmt: skip
        d.add(*_setup(0, y + 9, CORDS[slug], w))
        p = caption(text, w)
        d.add(*p.draw(0, y + 22))
        y += 22 + p.height + GAP_MM
    d.view = (0, -3, w, y - GAP_MM + 3)
    return d


def tier1_drawing() -> Drawing:
    """The methods beside the worked limits."""
    limits = Table("Limits for a 500 m OS2 link, 2 splices",
                   [Column("Reference", 26), Column("End conns", 22, "end"),
                    Column("1310 nm", 24, "end"), Column("1550 nm", 24, "end")],
                   limit_rows(), size=FONT_MM)  # fmt: skip
    ch = tier1_channel()
    one = testing.loss_limit(ch, 1310)
    worked = paragraph(
        f"{one.line}. The channel's own loss is its fiber and splices; each end connection to "
        f"a test cord adds {one.end_connection_db:g} dB at the TIA maximum.", limits.width,
        FONT_MM * 0.9, heading="Worked at 1310 nm, one cord")  # fmt: skip
    return compose([[drawing(methods_drawing()), column([table(limits), worked], GAP_MM)]],
                   "Tier 1 loss testing")  # fmt: skip


def tier1_testing() -> ReferenceSheet:
    """Tier 1 loss testing and its reference methods.

    >>> s = tier1_testing()
    >>> s.slug, s.category
    ('tier1-testing', 'Testing and OTDR')
    """
    alt = (
        "Three diagrams of a light source and power meter zeroed through one, two or three "
        "cords: "
        + "; ".join(f"{n}: {t}" for _, n, t in METHODS)
        + ". A table of the limits for a 500 m OS2 link with two splices: "
        + "; ".join(f"{r[0]}, {r[1]} end connections, {r[2]} at 1310 nm, {r[3]} at 1550 nm"
                    for r in limit_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="tier1-testing",
        title="Tier 1 loss testing: one-, two- and three-cord references",
        lede=(
            "A light source and power meter read a link's loss against the meter's zero. How "
            "the meter was zeroed decides how many end connections are in the reading, so the "
            "limit changes with the method."
        ),
        body=tier1_drawing(),
        alt=alt,
        notes=("Test both wavelengths of the fiber's use; record the method with the result.",),
        sources=(
            "optical.testing.loss_limit: channel loss from cabling.channels, ANSI/TIA-568.3-D "
            "maxima per mated pair and splice",
        ),  # fmt: skip
        verify=("ANSI/TIA-568.3-E Annex E and ANSI/TIA-526-7-A / -14-C reference methods (#77)",),
        formats=("wide", "letter", "a4"),
        data=(limit_table(),),
        category="Testing and OTDR",
    )


# --- End faces -----------------------------------------------------------------------------

ZONE_COLORS = {"A": "#fdd0a2", "B": "#d1e5f0", "C": "#e5f5e0", "D": "#f0f0f0"}


def endface_drawing(c: testing.Criteria, scale: float = 0.45) -> Drawing:
    """An end face's zones to scale (``scale`` mm on paper per µm), from the outside in."""
    r_max = max(z.outer_um for z in c.zones) / 2 * scale
    d = Drawing(view=(-r_max - 2, -r_max - 8, 2 * r_max + 4, 2 * r_max + 10), units="mm",
                stroke=0.25, font=FONT_MM, title=c.name)  # fmt: skip
    d.add(Text(0, -r_max - 6, _short(c), FONT_MM * 0.9, color=INK, layer="notes"))
    for z in sorted(c.zones, key=lambda z: -z.outer_um):
        d.add(Circle(0, 0, z.outer_um / 2 * scale, fill=ZONE_COLORS.get(z.zone, "#eeeeee"),
                     stroke=INK, width=0.25, layer="data"))  # fmt: skip
    for z in c.zones:
        y = -(z.inner_um + z.outer_um) / 4 * scale if z.inner_um else 0.0
        d.add(Text(0, y, f"{z.zone} {z.name}", FONT_MM * 0.75, color=INK, layer="labels",
                   halo="#ffffff"))  # fmt: skip
    return d


def _all_criteria() -> tuple[testing.Criteria, ...]:
    """Every set of inspection criteria in the data file."""
    found = testing.criteria()
    return found if isinstance(found, tuple) else (found,)


def _short(c: testing.Criteria) -> str:
    """The criteria's name, short: ``Single-mode PC, 35 dB``."""
    return c.name.split(" (")[0].replace("return loss ", "").replace(" or more", "")


def zone_rows() -> list[tuple[str, ...]]:
    """For each criteria and zone: its diameters and the defects and scratches allowed.

    >>> zone_rows()[2][:3]
    ('Single-mode PC, 26 dB', 'A core', '0–25 µm')
    """
    out: list[tuple[str, ...]] = []
    for c in _all_criteria():
        short = _short(c)
        for z in c.zones:
            out.append((short, f"{z.zone} {z.name}", f"{z.inner_um:g}–{z.outer_um:g} µm",
                        "; ".join(f"{b.label}: {'any' if b.max is None else b.max}"
                                  for b in z.defects),
                        "; ".join(f"{b.label}: {'any' if b.max is None else b.max}"
                                  for b in z.scratches)))  # fmt: skip
    return out


def zone_table() -> DataTable:
    """The zones as data.

    >>> zone_table().rows[0]["outer_um"]
    65
    """
    rows: list[Row] = []
    for c in _all_criteria():
        for z in c.zones:
            rows.append({"id": f"{c.slug}-{z.zone.lower()}", "criteria": c.name,
                         "zone": f"{z.zone} {z.name}", "inner_um": z.inner_um,
                         "outer_um": z.outer_um,
                         "defects": "; ".join(f"{b.label}: {'any' if b.max is None else b.max}"
                                              for b in z.defects),
                         "scratches": "; ".join(f"{b.label}: {'any' if b.max is None else b.max}"
                                                for b in z.scratches),
                         "source": c.source})  # fmt: skip
    return DataTable("zones", "End-face inspection zones", "zone",
                     (Field("criteria", "Criteria"), Field("zone", "Zone"),
                      Field("inner_um", "From", "µm"), Field("outer_um", "To", "µm"),
                      Field("defects", "Defects allowed"), Field("scratches", "Scratches allowed")),
                     tuple(rows))  # fmt: skip


def endfaces_drawing() -> Drawing:
    """The zones of each criteria to scale, over the table of what each allows."""
    faces = [drawing(endface_drawing(c)) for c in _all_criteria()]
    zones = Table("What each zone allows (count of a size; any = no limit)",
                  [Column("Criteria", 46), Column("Zone", 26), Column("Diameter", 24),
                   Column("Defects", 70), Column("Scratches", 70)],
                  zone_rows(), size=FONT_MM * 0.9)  # fmt: skip
    how = paragraph(
        "Inspect before every mating: clean, inspect, and clean again until it passes. A "
        "defect is a pit or a particle; a scratch is a line. Anything in the core fails a "
        "single-mode face at a smaller size than it would a multimode one.",
        100.0,
        FONT_MM,
    )
    return compose([[*faces, how], [table(zones)]], "End-face inspection zones")


def end_face_zones() -> ReferenceSheet:
    """End-face inspection zones and what each allows.

    >>> s = end_face_zones()
    >>> s.slug, s.category
    ('end-face-zones', 'Testing and OTDR')
    """
    alt = (
        "Three end faces drawn to scale with their zones, core and cladding, for "
        + ", ".join(c.name for c in _all_criteria())
        + ". A table of what each zone allows: "
        + "; ".join(f"{r[0]}, zone {r[1]} {r[2]}: defects {r[3]}; scratches {r[4]}"
                    for r in zone_rows())
        + "."
    )  # fmt: skip
    return ReferenceSheet(
        slug="end-face-zones",
        title="End-face inspection zones: what may be on a connector",
        lede=(
            "A connector's end face is read in zones from the core out. The core may hold "
            "almost nothing; the cladding tolerates small defects. A dirty end face is the most "
            "common cause of a failed link."
        ),
        body=endfaces_drawing(),
        alt=alt,
        notes=(
            "Zone diameters are drawn to scale against each other. Use the inspection "
            "criteria for the connector's polish and return loss.",
        ),  # fmt: skip
        sources=tuple(dict.fromkeys(c.source for c in _all_criteria())),
        verify=("IEC 61300-3-35 inspection criteria",),
        formats=("wide", "letter", "a4"),
        data=(zone_table(),),
        category="Testing and OTDR",
    )
