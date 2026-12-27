"""Reference sheets on telco wiring, from ``copper.telco``.

* ``telco_console``: the 6-position jacks (RJ11, RJ14, RJ25) pin by pin, the RJ45 rollover
  console cable and its DE-9 adapter.
* ``pair_25_color_code``: the 25-pair color code, each pair's tip and ring colors and where it
  lands on an RJ21.
"""

from ..copper import telco
from ..draw import Drawing, Rect, Text
from ..draw.drawing import INK, MUTED
from ..draw.sheets import Column, Table
from .blocks import GAP_MM, column, compose, drawing, paragraph, table
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 3.6
LINE_COLORS = ("#2f6db5", "#e8792b", "#3c9a4b")


def jack_face(s: telco.Six) -> Drawing:
    """A 6-position jack seen from the front, latch slot down, each line's two pins in its
    color and numbered 1 to 6 from the left."""
    pitch, w, h = 5.0, 34.0, 20.0
    d = Drawing(view=(-2, -8, w + 4, h + 18), units="mm", stroke=0.25, font=FONT_MM,
                title=s.name)  # fmt: skip
    d.add(Text(w / 2, -5, s.name, FONT_MM, color=INK, layer="notes"))
    d.add(Rect(0, 0, w, h, rx=1.5, fill="#f3f2ee", stroke=INK, width=0.3, layer="data"))
    d.add(Rect(w / 2 - 5, h - 4, 10, 4, fill="#d0cec8", stroke=INK, width=0.2, layer="data"))
    x0 = w / 2 - 2.5 * pitch
    used = {pin: k for k, pair in enumerate(s.pairs) for pin in pair}
    for pin in range(1, 7):
        x = x0 + (pin - 1) * pitch
        k = used.get(pin)
        fill = LINE_COLORS[k] if k is not None else "#ffffff"
        d.add(Rect(x - 1.2, 2, 2.4, 9, fill=fill, stroke=INK, width=0.2, layer="data"))
        d.add(Text(x, h + 4, f"{pin}", FONT_MM * 0.8, color=MUTED, layer="labels"))
    d.add(Text(w / 2, h + 9.5, " · ".join(f"line {k + 1}: {a}-{b}" for k, (a, b) in
                                         enumerate(s.pairs)), FONT_MM * 0.75, color=INK,
               layer="labels"))  # fmt: skip
    return d


def six_rows() -> list[tuple[str, str, str]]:
    """Each 6-position jack: name, lines and pins.

    >>> six_rows()[1]
    ('RJ14 (6P4C)', '2', '3-4, 2-5')
    """
    return [(s.name, f"{len(s.pairs)}", ", ".join(f"{a}-{b}" for a, b in s.pairs))
            for s in telco.sixes()]  # fmt: skip


def console_rows() -> list[tuple[str, str, str, str]]:
    """Each RJ45 pin of a console cable: the far-end pin, the signal and the DE-9 pin.

    >>> console_rows()[2]
    ('3', '6', 'TxD', '2')
    """
    return [(f"{p}", f"{telco.rollover(p)}", sig, f"{de9}")
            for p, (sig, de9) in enumerate(telco.console(), 1)]  # fmt: skip


def console_table() -> DataTable:
    """The console pin map as data.

    >>> console_table().rows[0]["far_pin"]
    8
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"pin-{p}", "pin": p, "far_pin": telco.rollover(p), "signal": sig, "de9_pin": de9,
         "source": telco.source("console")}
        for p, (sig, de9) in enumerate(telco.console(), 1))  # fmt: skip
    return DataTable("console", "Rollover console cable", "pin",
                     (Field("pin", "RJ45 pin"), Field("far_pin", "Far-end pin"),
                      Field("signal", "Console port signal"), Field("de9_pin", "DE-9 pin")),
                     rows)  # fmt: skip


def telco_drawing() -> Drawing:
    """The three jacks, the console tables and a note."""
    faces = [drawing(jack_face(s)) for s in telco.sixes()]
    cons = Table("Rollover console cable and DE-9 adapter",
                 [Column("RJ45 pin", 22, "end"), Column("Far end", 20, "end"),
                  Column("Console signal", 30), Column("DE-9 pin", 22, "end")], console_rows(),
                 size=FONT_MM)  # fmt: skip
    jacks = Table("6-position jacks", [Column("Jack", 36), Column("Lines", 16, "end"),
                                       Column("Pins", 36)], six_rows(), size=FONT_MM)  # fmt: skip
    note = paragraph(
        "A rollover cable reverses the pins end to end (1 to 8, 2 to 7 ...), so a device's "
        "console port can talk to a terminal. Most modern consoles take USB or a USB-to-serial "
        "adapter with the same RJ45 pinout. An RJ11 plug fits an RJ45 jack but bends its "
        "outer contacts: never force one in.", cons.width, FONT_MM)  # fmt: skip
    return compose([faces, [table(jacks), column([table(cons), note], GAP_MM)]],
                   "Telco and console connectors")  # fmt: skip


def telco_console() -> ReferenceSheet:
    """6-position jacks and the console cable.

    >>> s = telco_console()
    >>> s.slug, s.category
    ('telco-console', 'Connectors and pluggables')
    """
    alt = (
        "Three 6-position jacks from the front, each line's pins colored: "
        + "; ".join(f"{a}, {b} lines on pins {c}" for a, b, c in six_rows())
        + ". A table of the rollover console cable: "
        + "; ".join(f"pin {a} to {b}, {c} on DE-9 pin {d}" for a, b, c, d in console_rows())
        + "."
    )
    return ReferenceSheet(
        slug="telco-console",
        title="Telco and console connectors: RJ11, RJ14, RJ25 and the rollover cable",
        lede=(
            "Telephone jacks use the center pins first: one line on 3 and 4, a second on 2 and "
            "5. A console cable rolls the eight pins over end to end."
        ),
        body=telco_drawing(),
        alt=alt,
        notes=(
            "RJ21 (50-position) pins for each of 25 pairs are on the 25-pair color code sheet.",
        ),  # fmt: skip
        sources=(*(s.source for s in telco.sixes()), telco.source("console")),
        verify=("FCC 47 CFR Part 68 Subpart F (USOC); TIA-574 (DE-9) (#417)",),
        formats=("wide", "letter", "a4"),
        data=(console_table(),),
        category="Connectors and pluggables",
        revision=2,  # the ictdesign.dev logo in the footer
    )


# --- 25 pair ---------------------------------------------------------------------------------


def pair_rows() -> list[tuple[str, str, str, str]]:
    """Each pair: its number, tip and ring colors, and its RJ21 tip and ring pins.

    >>> pair_rows()[0], pair_rows()[-1]
    (('1', 'white-blue', '26', '1'), ('25', 'violet-slate', '50', '25'))
    """
    out = []
    for n in range(1, telco.PAIRS + 1):
        tip, ring = telco.pair_colors(n)
        t, r = telco.rj21_pins(n)
        out.append((f"{n}", f"{tip}-{ring}", f"{t}", f"{r}"))
    return out


def pair_table() -> DataTable:
    """The pairs as data.

    >>> pair_table().rows[5]["tip"], pair_table().rows[5]["ring"]
    ('red', 'blue')
    """
    rows: list[Row] = []
    for n in range(1, telco.PAIRS + 1):
        tip, ring = telco.pair_colors(n)
        t, r = telco.rj21_pins(n)
        src = f"{telco.source()}; {telco.source('rj21')}"
        rows.append({"id": f"pair-{n}", "pair": n, "tip": tip, "ring": ring, "tip_pin": t,
                     "ring_pin": r, "source": src})  # fmt: skip
    return DataTable("pairs", "25-pair color code", "pair",
                     (Field("pair", "Pair"), Field("tip", "Tip"), Field("ring", "Ring"),
                      Field("tip_pin", "RJ21 tip pin"), Field("ring_pin", "RJ21 ring pin")),
                     tuple(rows))  # fmt: skip


def swatches() -> Drawing:
    """The 25 pairs as a 5 × 5 grid of tip-and-ring swatches: tip colors down, ring across."""
    cell_w, cell_h = 34.0, 20.0
    tips = [telco.pair_colors(1 + 5 * k)[0] for k in range(5)]
    rings = [telco.pair_colors(1 + k)[1] for k in range(5)]
    left, top = 26.0, 12.0
    d = Drawing(view=(0, 0, left + 5 * cell_w, top + 5 * cell_h), units="mm", stroke=0.25,
                font=FONT_MM, title="25 pairs")  # fmt: skip
    for j, ring in enumerate(rings):
        d.add(Text(left + (j + 0.5) * cell_w, top - 5, f"ring: {ring}", FONT_MM * 0.85,
                   color=INK, layer="labels"))  # fmt: skip
    for i, tip in enumerate(tips):
        d.add(Text(left - 3, top + (i + 0.5) * cell_h, f"tip: {tip}", FONT_MM * 0.85,
                   color=INK, anchor="end", layer="labels"))  # fmt: skip
        for j, ring in enumerate(rings):
            n = 5 * i + j + 1
            x, y = left + j * cell_w, top + i * cell_h
            d.add(Rect(x + 1, y + 1, cell_w - 2, (cell_h - 2) / 2, fill=telco.hex_of(tip),
                       stroke=INK, width=0.2, layer="data"))  # fmt: skip
            d.add(Rect(x + 1, y + cell_h / 2, cell_w - 2, (cell_h - 2) / 2,
                       fill=telco.hex_of(ring), stroke=INK, width=0.2, layer="data"))  # fmt: skip
            d.add(Rect(x + cell_w / 2 - 5, y + cell_h / 2 - 3, 10, 6, rx=1.5, fill="#ffffff",
                       stroke=INK, width=0.2, layer="labels"))  # fmt: skip
            d.add(Text(x + cell_w / 2, y + cell_h / 2, f"{n}", FONT_MM * 1.1, color=INK,
                       layer="labels"))  # fmt: skip
    return d


def pairs_drawing() -> Drawing:
    """The swatch grid beside the table of pairs and pins."""
    rows = pair_rows()
    cols = [
        Column("Pair", 12, "end"),
        Column("Colors", 30),
        Column("Tip pin", 18, "end"),
        Column("Ring pin", 18, "end"),
    ]
    left = Table("Pairs 1–13 and RJ21 pins", cols, rows[:13], size=FONT_MM * 0.9)
    right = Table("Pairs 14–25", cols, rows[13:], size=FONT_MM * 0.9)
    how = paragraph(
        "Tip colors change every five pairs, ring colors every pair, so pair n is tip "
        "(n − 1) ÷ 5 and ring (n − 1) mod 5. Larger cables group 25 pairs in binders, wrapped "
        "in the same colors.", 200.0, FONT_MM)  # fmt: skip
    return compose([[column([drawing(swatches()), how], GAP_MM), table(left), table(right)]],
                   "25-pair color code")  # fmt: skip


def pair_25_color_code() -> ReferenceSheet:
    """The 25-pair color code and RJ21 pins.

    >>> s = pair_25_color_code()
    >>> s.slug, len(s.table().rows)
    ('25-pair-color-code', 25)
    """
    alt = ("A 5 by 5 grid of the 25 pairs, tip colors white, red, black, yellow, violet down "
           "and ring colors blue, orange, green, brown, slate across. A table of each pair: "
           + "; ".join(f"pair {a} {b}, RJ21 tip pin {c}, ring pin {d}"
                       for a, b, c, d in pair_rows()) + ".")  # fmt: skip
    return ReferenceSheet(
        slug="25-pair-color-code",
        title="25-pair color code and RJ21 pins",
        lede=(
            "Five tip colors times five ring colors name 25 pairs: pair 1 is white-blue, "
            "pair 25 violet-slate."
        ),  # fmt: skip
        body=pairs_drawing(),
        alt=alt,
        notes=(
            "On an RJ21 (50-position) connector, pair n's ring is on pin n and its tip on "
            "pin 25 + n.",
        ),  # fmt: skip
        sources=(telco.source(), telco.source("rj21")),
        verify=("ANSI/ICEA S-80-576 color code; FCC 47 CFR Part 68 (RJ21X) (#417)",),
        formats=("wide", "letter", "a4"),
        data=(pair_table(),),
        category="Copper",
        revision=2,  # the ictdesign.dev logo in the footer
    )
