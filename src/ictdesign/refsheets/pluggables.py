"""Reference sheets on optical modules and plugs.

* ``transceiver_names``: an Ethernet PHY name read part by part (rate, BASE, the reach code,
  lanes, wavelengths), every code's medium and nominal reach, and each PMD in the library
  decoded, from ``optical.ethernet``.
* ``breakouts``: which parallel PMDs split into which on a breakout cable, the MPO lanes each
  uses, and the fibers each piece takes, from ``optical.ethernet.breakouts``.
* ``plug_id_card``: every plug the library draws, face on at one scale, on one portrait page,
  from ``parts.plugs``.
* ``rf_connectors``: the RF coaxial plugs, face and side at one scale, with their coupling and
  thread, from ``parts.plugs.rf_plugs``.
"""

from ..draw import Circle, Drawing, Line, Rect, Text, Use, translate
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from ..optical import ethernet
from ..parts.plugs import PART_STYLES, plug, plug_face, plug_side, plugs, rf_plugs
from .blocks import DATA_LAYERS, GAP_MM, column, compose, drawing, paragraph, table
from .connectors import LATCHES, _face, extent
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
EXAMPLE = "400GBASE-DR4"
_PART_COLORS = {"rate": "#2166ac", "base": "#636363", "code": "#d6604d", "lanes": "#1b7837",
               "reach": "#762a83"}  # fmt: skip


def code_rows() -> list[tuple[str, str, str, str]]:
    """Each reach code: its letters, meaning, medium and nominal reach.

    >>> code_rows()[3]
    ('SR', 'short reach, multimode', 'multimode fiber', '100 m')
    """
    out = []
    for c in ethernet.codes().values():
        r = f"{c.reach_m / 1000:g} km" if c.reach_m >= 1000 else f"{c.reach_m} m"
        out.append((c.code, c.meaning, c.medium, r))
    return out


def _ieee_pmds() -> list:
    """The PMDs named in the IEEE 802.3 notation: MSA PMDs such as 100G-CWDM4 have names of
    their own, which ``optical.ethernet.decode`` doesn't read."""
    return [p for p in ethernet.pmds() if "BASE-" in p.name]


def decoded_rows() -> list[tuple[str, ...]]:
    """Each IEEE 802.3 PMD in the library, decoded.

    >>> decoded_rows()[-1]
    ('800GBASE-DR8', '800G', 'DR', '8 × 100G', '16, MPO-16')
    """
    out: list[tuple[str, ...]] = []
    for p in _ieee_pmds():
        n = ethernet.decode(p.name)
        lanes = f"{n.lanes} × {n.lane_gbps:g}G" if n.lanes > 1 else "1"
        if n.wavelengths > 1:
            lanes += f", {n.wavelengths} λ a fiber"
        out.append((p.name, f"{n.gbps:g}G", n.code, lanes, f"{p.fibers}, {p.connector}"))
    return out


def decoded_table() -> DataTable:
    """The PMDs decoded, as data.

    >>> decoded_table().rows[0]["lanes"]
    1
    """
    rows: list[Row] = []
    for p in _ieee_pmds():
        n = ethernet.decode(p.name)
        rows.append({"id": p.slug, "name": p.name, "gbps": n.gbps, "code": n.code,
                     "meaning": n.meaning, "lanes": n.lanes, "wavelengths": n.wavelengths,
                     "fibers": p.fibers, "connector": p.connector,
                     "source": f"{n.source}; {p.source}"})  # fmt: skip
    return DataTable("pmds", "Ethernet PMDs decoded", "name",
                     (Field("name", "PMD"), Field("gbps", "Rate", "Gb/s"), Field("code", "Code"),
                      Field("meaning", "Meaning"), Field("lanes", "Lanes"),
                      Field("wavelengths", "Wavelengths a fiber"), Field("fibers", "Fibers"),
                      Field("connector", "Connector")), tuple(rows))  # fmt: skip


def anatomy() -> Drawing:
    """The example name, each part colored and called out."""
    n = ethernet.decode(EXAMPLE)
    parts = (("400G", "rate", "rate: 400 Gb/s"), ("BASE-", "base", "baseband signaling"),
             ("DR", "code", f"code: {n.meaning}"), ("4", "lanes", f"lanes: {n.lanes} × "
                                                              f"{n.lane_gbps:g}G"))  # fmt: skip
    size = 12.0
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, title="Anatomy of a name")
    x = 0.0
    right = 120.0
    from ..draw import text_width

    for k, (text, key, label) in enumerate(parts):
        w = text_width(text, size)
        d.add(Text(x, size, text, size, color=_PART_COLORS[key], anchor="start", layer="labels"))
        cx = x + w / 2
        y1 = size * 1.9 + k * 7
        d.add(Line(cx, size * 1.35, cx, y1, stroke=_PART_COLORS[key], width=0.3, layer="notes"))
        d.add(Text(cx + 1.5, y1, label, FONT_MM, color=INK, anchor="start", layer="notes"))
        x += w
        right = max(right, x, cx + 1.5 + text_width(label, FONT_MM))
    d.view = (0, 0, right, size * 1.9 + len(parts) * 7 + 2)
    return d


def _names_drawing() -> Drawing:
    """The anatomy, the codes and the PMDs decoded."""
    codes = Table("Reach codes after BASE-",
                  [Column("Code", 16), Column("Meaning", 70), Column("Medium", 36),
                   Column("Nominal", 20, "end")], code_rows(), size=FONT_MM)  # fmt: skip
    decoded = Table("Every IEEE 802.3 PMD in the library, decoded",
                    [Column("PMD", 38), Column("Rate", 16, "end"), Column("Code", 14),
                     Column("Lanes", 34), Column("Fibers, connector", 34)],
                    decoded_rows(), size=FONT_MM)  # fmt: skip
    more = paragraph(
        "A number after a dot is wavelengths a fiber (SR4.2: 4 fiber pairs, 2 wavelengths "
        "each). A number after a hyphen is a reach in km (LR4-6: 6 km). A trailing 4 on a "
        "single-fiber-pair module (LR4, FR4) is four wavelengths multiplexed, not four "
        "fibers.", codes.width, FONT_MM)  # fmt: skip
    return compose([[column([drawing(anatomy()), table(codes), more], GAP_MM), table(decoded)]],
                   "Transceiver names decoded")  # fmt: skip


def transceiver_names() -> ReferenceSheet:
    """Ethernet transceiver names, decoded.

    >>> s = transceiver_names()
    >>> s.slug, s.category
    ('transceiver-names', 'Connectors and pluggables')
    """
    alt = (
        f"The name {EXAMPLE} split into rate 400G, BASE-, code DR (data center reach, "
        "single-mode) and lanes 4. Table of codes: "
        + "; ".join(f"{a} {b}, {c}, nominal {d}" for a, b, c, d in code_rows())
        + ". Table of every IEEE 802.3 PMD decoded: "
        + "; ".join(f"{r[0]}: {r[1]}, {r[2]}, lanes {r[3]}, fibers {r[4]}" for r in decoded_rows())
        + "."
    )
    return ReferenceSheet(
        slug="transceiver-names",
        # r2: the PMDs added for transceivers; MSA names left out of the table
        revision=5,  # r5: IBM Plex and the new logo
        title="Transceiver names decoded: SR, DR, FR, LR, ER, ZR, T",
        lede=(
            "An Ethernet module's name says what it does: the rate, then BASE-, then a code "
            "for the medium and reach, then the number of lanes. 400GBASE-DR4 is 400 Gb/s over "
            "four lanes of single-mode fiber, 500 m."
        ),
        body=_names_drawing(),
        alt=alt,
        notes=(
            "A code's reach is nominal; the PMD's clause gives the true operating range "
            "(see the fiber reach sheet).",
        ),  # fmt: skip
        sources=tuple(
            dict.fromkeys(
                [
                    *(c.source for c in ethernet.codes().values()),
                    *(p.source for p in ethernet.pmds()),
                ]
            )
        ),  # fmt: skip
        verify=("IEEE 802.3 Clause 1.2.3 notation and each PMD clause (#82)",),
        formats=("wide", "letter", "a4"),
        data=(decoded_table(),),
        category="Connectors and pluggables",
    )


# --- breakouts -------------------------------------------------------------------------------

# Lane positions on the MPO of a parallel PMD's module: transmit and receive, by connector. An
# MPO-12 parallel module (SR4, DR4) transmits on positions 1-4 and receives on 9-12, leaving
# 5-8 dark; an MPO-16 one (SR8, DR8) transmits on 1-8 and receives on 9-16.
_LANES = {"MPO-12": ((1, 2, 3, 4), (9, 10, 11, 12)),
         "MPO-16": ((1, 2, 3, 4, 5, 6, 7, 8), (9, 10, 11, 12, 13, 14, 15, 16))}  # fmt: skip
_LANE_SOURCE = ("IEEE Std 802.3-2022 MDI optical lane assignments for 4- and 8-lane parallel "
               "PMDs (Clauses 86, 95, 124, 138, 167), by reference "
               "(needs validation, #82)")  # fmt: skip


def breakout_rows() -> list[tuple[str, str, str, str]]:
    """Each parallel PMD that breaks out, what into, and each piece's fibers.

    >>> breakout_rows()[0]
    ('40GBASE-SR4', '4 × 10GBASE-SR', 'MPO-12', '2 fibers each, LC duplex')
    """
    out = []
    for p in ethernet.pmds():
        for k, c in ethernet.breakouts(p.name):
            out.append((p.name, f"{k} × {c.name}", p.connector,
                        f"{c.fibers} fibers each, {c.connector}"))  # fmt: skip
    return out


def breakout_table() -> DataTable:
    """The breakouts as data.

    >>> breakout_table().rows[-1]["pieces"]
    2
    """
    rows: list[Row] = []
    for p in ethernet.pmds():
        for k, c in ethernet.breakouts(p.name):
            rows.append({"id": f"{p.slug}-to-{k}x-{c.slug}", "parent": p.name, "pieces": k,
                         "piece": c.name, "parent_connector": p.connector,
                         "piece_connector": c.connector, "source": _LANE_SOURCE})  # fmt: skip
    return DataTable("breakouts", "Ethernet breakouts", "parent",
                     (Field("parent", "Parallel PMD"), Field("pieces", "Pieces"),
                      Field("piece", "Each piece"), Field("parent_connector", "Trunk end"),
                      Field("piece_connector", "Piece end")), tuple(rows))  # fmt: skip


def lane_map(connector: str, pieces: int, title: str) -> Drawing:
    """An MPO's positions, transmit and receive colored, split into ``pieces`` groups, each
    group drawn to the duplex or MPO end it reaches."""
    tx, rx = _LANES[connector]
    n = int(connector.split("-")[1])
    pitch, r = 7.0, 2.4
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, title=title)
    d.add(Text(0, 0, title, FONT_MM, color=INK, anchor="start", valign="top", layer="notes"))
    y = 10.0
    d.add(Rect(-2, y - 5, n * pitch + 4, 10, rx=1.5, fill="#f3f2ee", stroke=INK, width=0.3,
               layer="data"))  # fmt: skip
    for i in range(1, n + 1):
        color = "#2166ac" if i in tx else ("#d6604d" if i in rx else "#ffffff")
        cx = (i - 0.5) * pitch
        d.add(Circle(cx, y, r, fill=color, stroke=INK, width=0.2, layer="data"))
        d.add(Text(cx, y + 8, f"{i}", FONT_MM * 0.75, color=MUTED, layer="labels"))
    per = len(tx) // pieces
    gy = y + 30
    gw = n * pitch / pieces
    for g in range(pieces):
        gx = g * gw + gw / 2
        t, rr = tx[g * per : (g + 1) * per], rx[::-1][g * per : (g + 1) * per]
        for i in (*t, *rr):
            d.add(Line((i - 0.5) * pitch, y + r, gx, gy - 4, stroke=MUTED, width=0.2,
                       layer="notes"))  # fmt: skip
        d.add(Rect(gx - gw / 2 + 2, gy - 4, gw - 4, 10, rx=1.5, fill="#dbe9f6", stroke=INK,
                   width=0.3, layer="data"))  # fmt: skip
        label = (f"{t[0]} + {rr[0]}" if per == 1 else
                 f"Tx {','.join(map(str, t))} / Rx {','.join(map(str, rr))}")  # fmt: skip
        d.add(Text(gx, gy + 1, label, FONT_MM * 0.7, color=INK, layer="labels"))
    d.view = (-3, -1, n * pitch + 6, gy + 8)
    return d


def _breakouts_drawing() -> Drawing:
    """The breakout table, the lane maps and the rules."""
    bt = Table("Parallel PMDs and what they split into",
               [Column("Parallel PMD", 36), Column("Splits into", 44), Column("Trunk end", 24),
                Column("Each piece", 52)], breakout_rows(), size=FONT_MM)  # fmt: skip
    maps = [
        drawing(lane_map("MPO-12", 4, "400GBASE-DR4 to 4 × 100GBASE-DR (MPO-12)")),
        drawing(lane_map("MPO-16", 8, "800GBASE-DR8 to 8 × 100GBASE-DR (MPO-16)")),
        drawing(lane_map("MPO-16", 2, "800GBASE-DR8 to 2 × 400GBASE-DR4 (MPO-16)")),
    ]
    key = paragraph(
        "Blue: transmit. Red: receive. White: dark. Each piece pairs a transmit position "
        "with its receive position counted from the other end (1 with 12 on an MPO-12), as a "
        "type B breakout delivers them. A breakout splits the lanes, never the "
        "rate of a lane: each piece runs at the parallel module's lane rate, so 400GBASE-DR4 "
        "breaks out to 100G, not 25G. Modules that multiplex wavelengths on one fiber pair "
        "(FR4, LR4, SR4.2) don't break out.", bt.width, FONT_MM)  # fmt: skip
    return compose([[column([table(bt), key], GAP_MM), column(maps[:2], GAP_MM)], [maps[2]]],
                   "Breakouts")  # fmt: skip


def breakouts() -> ReferenceSheet:
    """Breakouts from parallel modules.

    >>> s = breakouts()
    >>> s.slug, len(s.table().rows)
    ('breakouts', 5)
    """
    alt = (
        "Table of breakouts: "
        + "; ".join(f"{a} splits into {b} from an {c} trunk, {d}" for a, b, c, d in
                    breakout_rows())
        + ". Lane maps: an MPO-12 with transmit on positions 1 to 4 and receive on 9 to 12, "
        "split into four duplex pieces; an MPO-16 with transmit on 1 to 8 and receive on 9 to "
        "16, split into eight duplex pieces and into two MPO-12 pieces."
    )  # fmt: skip
    return ReferenceSheet(
        slug="breakouts",
        title="Breakouts: one parallel port as several",
        lede=(
            "A parallel module sends each lane on its own fiber pair, so a breakout cable can "
            "split one port into several: 400G into four 100G ports, 800G into eight 100G or "
            "two 400G."
        ),
        body=_breakouts_drawing(),
        alt=alt,
        notes=(
            "Both ends must be the same PMD family at the lane rate; the switch port must "
            "be configured for breakout.",
        ),  # fmt: skip
        sources=(_LANE_SOURCE, *(p.source for p in ethernet.pmds() if ethernet.breakouts(p.name))),
        verify=("IEEE 802.3 MDI lane assignments (#82); ANSI/TIA-568.3-E polarity (#77)",),
        formats=("wide", "letter", "a4"),
        data=(breakout_table(),),
        category="Connectors and pluggables",
        revision=3,  # r3: IBM Plex and the new logo
    )


# --- plug ID card ----------------------------------------------------------------------------

_CARD_COLS = 3
_CARD_W, _CARD_H = 60.0, 50.0


def id_rows() -> list[tuple[str, str, str]]:
    """Each plug: its name, how it latches, and what it carries.

    >>> id_rows()[0]
    ('LC', 'Push-down latch', '1 fiber, 1.25 mm ferrule')
    """
    out = []
    for p in plugs().values():
        if p.ferrule == "round":
            what = f"{p.ferrules} fiber{'s' if p.ferrules > 1 else ''}, {p.ferrule_mm:g} mm ferrule"
        elif p.ferrule == "mt":
            what = "12 to 24 fibers in rows (MT ferrule)"
        elif p.ferrule == "contacts":
            what = f"{p.contacts} contacts"
        else:
            what = "coax, center pin"
        out.append((p.name, LATCHES.get(p.latch, p.latch), what))
    return out


def _card_drawing() -> Drawing:
    """Every plug, face on at one scale, in a grid of cards."""
    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, styles=dict(PART_STYLES),
                layers=dict(DATA_LAYERS), title="Plug ID card")  # fmt: skip
    rows = id_rows()
    for k, p in enumerate(plugs().values()):
        x = (k % _CARD_COLS) * (_CARD_W + GAP_MM / 2)
        y = (k // _CARD_COLS) * (_CARD_H + GAP_MM / 2)
        d.add(Rect(x, y, _CARD_W, _CARD_H, rx=2.0, fill="#f3f2ee", stroke="#d8d6cf", width=0.3,
                   layer="data"))  # fmt: skip
        d.add(Text(x + 3, y + 3, p.name, FONT_MM * 1.3, color=INK, anchor="start",
                   valign="top", layer="labels"))  # fmt: skip
        face = _face(p)
        fx0, fy0, fx1, fy1 = extent(face)
        k_fit = min(1.0, (_CARD_W - 8) / (fx1 - fx0), 22.0 / (fy1 - fy0))
        from ..draw import scale

        t = translate(x + _CARD_W / 2 - (fx0 + fx1) / 2 * k_fit, y + 25 - (fy0 + fy1) / 2 * k_fit)
        d.add(Use(face.component, t @ scale(k_fit) @ face.transform, layer="data"))
        _, latch, what = rows[k]
        d.add(Text(x + 3, y + _CARD_H - 8, latch, FONT_MM * 0.8, color=MUTED, anchor="start",
                   layer="labels"))  # fmt: skip
        d.add(Text(x + 3, y + _CARD_H - 3.5, what, FONT_MM * 0.8, color=MUTED, anchor="start",
                   layer="labels"))  # fmt: skip
    n = len(rows)
    d.view = (0, 0, _CARD_COLS * (_CARD_W + GAP_MM / 2) - GAP_MM / 2,
              -(-n // _CARD_COLS) * (_CARD_H + GAP_MM / 2) - GAP_MM / 2)  # fmt: skip
    return d


def id_table() -> DataTable:
    """The plugs on the card, as data.

    >>> id_table().rows[0]["latch"]
    'Push-down latch'
    """
    rows: tuple[Row, ...] = tuple(
        {"id": p.slug, "name": name, "latch": latch, "carries": what, "source": p.source}
        for p, (name, latch, what) in zip(plugs().values(), id_rows(), strict=True))  # fmt: skip
    return DataTable("plugs", "Plugs", "name",
                     (Field("name", "Plug"), Field("latch", "Latch"),
                      Field("carries", "Carries")), rows)  # fmt: skip


def plug_id_card() -> ReferenceSheet:
    """Every plug the library draws, on one portrait page.

    >>> s = plug_id_card()
    >>> s.formats[0]
    'letter-portrait'
    """
    alt = ("A grid of cards, one for each plug, its face drawn: "
           + "; ".join(f"{a}, {b}, {c}" for a, b, c in id_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="plug-id-card",
        title="Plug ID card: what plug is that?",
        lede="Every plug the library draws, face on, with how it latches and what it carries.",
        body=_card_drawing(),
        alt=alt,
        notes=(
            "Faces are drawn at one scale except where a large plug is shrunk to fit its "
            "card. The connector field guide has each plug's side view and sizes.",
        ),  # fmt: skip
        sources=tuple(dict.fromkeys(p.source for p in plugs().values())),
        verify=("Each plug's interface standard (#340)",),
        formats=("letter-portrait", "a4-portrait"),
        data=(id_table(),),
        category="Connectors and pluggables",
        revision=3,  # r3: IBM Plex and the new logo
    )


# --- RF connectors ---------------------------------------------------------------------------

_RF_SCALE = 1.6
_RF_COUPLING = {"thread": "Threaded nut", "bayonet": "Bayonet, quarter turn", "snap": "Snap-on"}


def _rf_list() -> list:
    """The RF plugs, smallest thread first, with F among them."""
    return sorted([*rf_plugs().values(), plug("f")], key=lambda p: (p.thread_mm, p.name))


def rf_rows() -> list[tuple[str, str, str, str]]:
    """Each RF plug: its name, coupling, thread or sleeve and standard.

    >>> rf_rows()[0]
    ('QMA', 'Snap-on', '6.35 mm', 'IEC 61169-31')
    """
    out = []
    for p in _rf_list():
        center = ", socket center" if p.center == "socket" else ""
        out.append((p.name, _RF_COUPLING.get(p.latch, p.latch) + center, f"{p.thread_mm:g} mm",
                    p.standard))  # fmt: skip
    return out


def rf_table() -> DataTable:
    """The RF plugs as data.

    >>> rf_table().rows[-1]["thread_mm"]
    20.0
    """
    rows: tuple[Row, ...] = tuple(
        {"id": p.slug, "name": p.name, "coupling": _RF_COUPLING.get(p.latch, p.latch),
         "center": p.center, "thread_mm": p.thread_mm, "standard": p.standard,
         "source": p.source} for p in _rf_list())  # fmt: skip
    return DataTable("plugs", "RF coaxial plugs", "name",
                     (Field("name", "Plug"), Field("coupling", "Coupling"),
                      Field("center", "Center contact"), Field("thread_mm", "Thread", "mm"),
                      Field("standard", "Standard")), rows)  # fmt: skip


def rf_drawing() -> Drawing:
    """Each RF plug's face and side at one scale, in cards, beside the table."""
    from ..draw import scale

    d = Drawing(units="mm", stroke=0.25, font=FONT_MM, styles=dict(PART_STYLES),
                title="RF connectors")  # fmt: skip
    views = []
    for p in _rf_list():
        face = Use(plug_face(p.slug, tone="copper", numbers=False), scale(_RF_SCALE))
        side = Use(plug_side(p.slug, "copper"), scale(_RF_SCALE * 0.6))
        views.append((p, face, extent(face), side, extent(side)))
    inner_w = max(f[2] - f[0] + GAP_MM + s_[2] - s_[0] for _, _, f, _, s_ in views)
    inner_h = max(max(f[3] - f[1], s_[3] - s_[1]) for _, _, f, _, s_ in views)
    w, h = inner_w + 12, inner_h + 26
    for k, (p, face, (fx0, fy0, fx1, fy1), side, (sx0, sy0, _, sy1)) in enumerate(views):
        x, y = (k % 2) * (w + GAP_MM / 2), (k // 2) * (h + GAP_MM / 2)
        d.add(Rect(x, y, w, h, rx=2.0, fill="#f3f2ee", stroke="#d8d6cf", width=0.3,
                   layer="data"))  # fmt: skip
        d.add(Text(x + 3, y + 3, p.name, FONT_MM * 1.3, color=INK, anchor="start",
                   valign="top", layer="labels"))  # fmt: skip
        cy = y + 10 + inner_h / 2
        fx = x + 6 - fx0
        d.add(
            Use(face.component, translate(fx, cy - (fy0 + fy1) / 2) @ face.transform, layer="data")
        )
        sx = fx + fx1 + GAP_MM - sx0
        d.add(
            Use(side.component, translate(sx, cy - (sy0 + sy1) / 2) @ side.transform, layer="data")
        )
        _, coupling, thread, std = rf_rows()[k]
        d.add(Text(x + 3, y + h - 8, f"{coupling} · {thread}", FONT_MM * 0.8, color=MUTED,
                   anchor="start", layer="labels"))  # fmt: skip
        d.add(Text(x + 3, y + h - 3.5, std, FONT_MM * 0.8, color=MUTED, anchor="start",
                   layer="labels"))  # fmt: skip
    n = len(_rf_list())
    d.view = (0, 0, 2 * w + GAP_MM / 2, -(-n // 2) * (h + GAP_MM / 2) - GAP_MM / 2)
    return d


def rf_connectors() -> ReferenceSheet:
    """The RF coaxial plugs, face and side at one scale.

    >>> s = rf_connectors()
    >>> s.slug, len(s.table().rows)
    ('rf-connectors', 8)
    """
    tbl = Table("RF coaxial plugs",
                [Column("Plug", 22), Column("Coupling", 56), Column("Thread", 20, "end"),
                 Column("Standard", 60)], rf_rows(), size=FONT_MM)  # fmt: skip
    how = paragraph(
        "Tell them apart by the coupling first (thread, bayonet or snap), then the size of the "
        "thread. SMA and RP-SMA share a thread: look at the center, a pin on SMA, a socket on "
        "RP-SMA. N and 4.3-10 carry high power to antennas; SMA, QMA and TNC are radio and "
        "test ports; F and BNC are video and drop cable.", tbl.width, FONT_MM)  # fmt: skip
    body = compose([[drawing(rf_drawing()), column([table(tbl), how], GAP_MM)]],
                   "RF connectors")  # fmt: skip
    alt = ("Cards of RF coaxial plugs, each face on and from the side at one scale: "
           + "; ".join(f"{a}, {b}, {c}, {d}" for a, b, c, d in rf_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="rf-connectors",
        title="RF and coax connectors: N, SMA, RP-SMA, TNC, QMA, 4.3-10, BNC, F",
        lede=(
            "Coax plugs differ by how they couple and how big they are: the larger the "
            "connector, the more power it carries."
        ),  # fmt: skip
        body=body,
        alt=alt,
        notes=(
            "Thread sizes are from each interface standard; nut sizes, center contacts and "
            "bodies are drawn proportions.",
        ),  # fmt: skip
        sources=tuple(p.source for p in _rf_list()),
        verify=("IEC 61169 parts 8, 15, 16, 17, 31, 54 and MIL-STD-348 (#417)",),
        formats=("letter", "a4"),
        data=(rf_table(),),
        category="Connectors and pluggables",
        revision=3,  # r3: IBM Plex and the new logo
    )
