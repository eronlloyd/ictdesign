"""Reference sheet: an optical loss budget worked through, from ``optical.budget`` and set
with ``draw.equations``.

A 10GBASE-LR link over a campus single-mode run: the link attenuation the components add up
to, the attenuation the transceiver pair can take, and the power that reaches the receiver.
Every number is the library's (``calculate_loss``, ``calculate_power``); the equations only
show how it was reached.
"""

from ..draw import Drawing, Group, Line, Rect, Text, translate
from ..draw.drawing import INK, MUTED
from ..draw.equations import Aligned, Node, Op, Paren, Row, Sub, Sym, Unit, worked
from ..draw.sheets import Column, Table
from ..draw.text import text_width
from ..optical.budget import (
    POWER_PRESETS,
    LossInput,
    LossResult,
    PowerInput,
    PowerResult,
    calculate_loss,
    calculate_power,
    g,
)
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

LINK = LossInput(wavelength_nm=1310, length_km=2.5, connector_count=2, splice_count=4)
PRESET = "10gbase-lr"
FONT_MM = 4.0
EQ_MM = 4.6
GAP_MM = 12.0
_BAR_W_MM = 190.0
_BAR_H_MM = 12.0
COLORS = {"fiber": "#e6b800", "connectors": "#1f5fa8", "splices": "#6cbf3c",
          "splitter": "#9b4fc4", "other": "#7f7f7f", "margin": "#d2691e"}  # fmt: skip


def results() -> tuple[LossResult, PowerResult]:
    """The worked link's loss and the transceivers' power budget against it."""
    loss = calculate_loss(LINK)
    power = calculate_power(PowerInput.from_loss(PRESET, loss))
    return loss, power


def _n(v: float, places: int = 2) -> str:
    """A value as printed: rounded, with a true minus sign."""
    return g(round(v, places)).replace("-", "−")


def _sum(*parts: Node) -> Row:
    out: list[Node] = []
    for i, p in enumerate(parts):
        out += [Op("+"), p] if i else [p]
    return Row(*out)


def _diff(*parts: Node) -> Row:
    out: list[Node] = []
    for i, p in enumerate(parts):
        out += [Op("−"), p] if i else [p]
    return Row(*out)


def _dbm(v: float) -> Node:
    """A power in dBm, in parentheses when it is negative and follows a minus."""
    u = Unit(_n(v), "dBm")
    return Paren(u) if v < 0 else u


def equations() -> list[tuple[str, Aligned]]:
    """The four steps, each with its heading: the link's attenuation, the attenuation the
    transceivers allow, the power left at the receiver, and the spare.

    >>> [title for title, _ in equations()][1:]
    ['2. Attenuation the transceivers allow', '3. Power at the receiver', '4. What is left']
    >>> equations()[0][1].alt.split("; ")[-1]
    'equals 2.4 dB'
    """
    loss, power = results()
    i, p = LINK, power.inp
    each = {item.key: item for item in loss.items}
    a_c = each["connectors"].loss_db / i.connector_count
    a_s = each["splices"].loss_db / i.splice_count
    mul = Op("·")
    link = worked(
        Sym("A"),
        _sum(Row(Sym("α"), mul, Sym("L")), Row(Sub("n", "c"), mul, Sub("a", "c")),
             Row(Sub("n", "s"), mul, Sub("a", "s"))),
        _sum(Row(Unit(_n(loss.attenuation_db_per_km), "dB/km"), Op("×"),
                 Unit(_n(i.length_km), "km")),
             Row(Sym(str(i.connector_count)), Op("×"), Unit(_n(a_c), "dB")),
             Row(Sym(str(i.splice_count)), Op("×"), Unit(_n(a_s), "dB"))),
        Unit(_n(loss.nominal_db), "dB"),
        size=EQ_MM,
    )  # fmt: skip
    allow = worked(
        Sub("A", "max"),
        _diff(Sub("P", "min"), Sub("S", "rx"), Sub("P", "pen"), Sym("M")),
        _diff(Unit(_n(p.launch_power_min_dbm), "dBm"), _dbm(p.rx_sensitivity_dbm),
              Unit(_n(p.path_penalty_db), "dB"), Unit(_n(p.margin_db), "dB")),
        Unit(_n(power.max_attenuation_db), "dB"),
        size=EQ_MM,
    )  # fmt: skip
    rx = power.rx_power_min_dbm or 0.0
    spare = power.max_attenuation_db - loss.nominal_db
    eq = Op("=")
    received = Aligned(
        ((Sub("P", "R"), eq, _diff(Sub("P", "min"), Sym("A"))),
         (Sym(""), eq, _diff(Unit(_n(p.launch_power_min_dbm), "dBm"),
                             Unit(_n(loss.nominal_db), "dB"))),
         (Sym(""), eq, Row(Unit(_n(rx), "dBm"), Op("≥"),
                           Row(Sub("S", "rx"), Op("+"), Sub("P", "pen")), eq,
                           Unit(_n(p.rx_sensitivity_dbm + p.path_penalty_db), "dBm")))),
        size=EQ_MM,
    )  # fmt: skip
    left = Aligned(((Sym("spare"), eq, Row(_diff(Sub("A", "max"), Sym("A")), eq,
                                           Unit(_n(spare), "dB"))),), size=EQ_MM)  # fmt: skip
    return [("1. Link loss", link), ("2. Attenuation the transceivers allow", allow),
            ("3. Power at the receiver", received), ("4. What is left", left)]  # fmt: skip


def _bar_drawing() -> Drawing:
    """The link attenuation as one stacked bar, each component its share, against the
    attenuation the transceivers allow, with the spare between them."""
    loss, power = results()
    budget = power.max_attenuation_db
    span = max(budget, loss.total_db)
    k = _BAR_W_MM / span
    sz = FONT_MM
    parts = [(item.key, item.label.split(" (")[0], item.loss_db) for item in loss.items
             if item.loss_db] + [("margin", "Margin to keep", loss.margin_db)]  # fmt: skip
    title = "WHERE THE BUDGET GOES"
    out: list = [Text(0, sz, title, sz * 1.25, color=INK, anchor="start", valign="baseline")]
    top = sz * 3.4 + sz * 1.6  # room for the budget's label above the bar
    x = 0.0
    labels_y = top + _BAR_H_MM + sz * 1.6
    bottom = labels_y
    for n, (key, label, db) in enumerate(parts):
        w = db * k
        out.append(Rect(x, top, w, _BAR_H_MM, fill=COLORS[key], stroke=INK, width=0.2))
        # the label under its segment, on two lines, staggered when segments are narrow
        y = labels_y + (sz * 2.8 if n % 2 and w < 30 else 0)
        bottom = max(bottom, y + sz * 1.15)
        out.append(Text(x + w / 2, y, label, sz * 0.85, color=INK, valign="baseline"))
        out.append(Text(x + w / 2, y + sz * 1.15, f"{_n(db)} dB", sz * 0.85, color=MUTED,
                        valign="baseline"))  # fmt: skip
        x += w
    bx = budget * k
    if bx > x:
        out.append(Rect(x, top, bx - x, _BAR_H_MM, fill="#ffffff", stroke=MUTED, width=0.2,
                        dash=True))  # fmt: skip
        out.append(Text((x + bx) / 2, top + _BAR_H_MM / 2 + sz * 0.35,
                        f"{_n((bx - x) / k)} dB more", sz * 0.8, color=MUTED,
                        valign="baseline"))  # fmt: skip
    out.append(Line(bx, top - sz * 1.2, bx, top + _BAR_H_MM + sz * 0.4, stroke=INK, width=0.4))
    label = f"Allowed: {_n(budget)} dB"
    out.append(Text(bx, top - sz * 1.6, label, sz * 0.85, color=INK, anchor="end",
                    valign="baseline"))  # fmt: skip
    height = bottom + sz * 0.6
    width = max(span * k, text_width(title, sz * 1.25))
    d = Drawing(view=(0, 0, width, height), units="mm", stroke=0.25, font=sz,
                title="Where the budget goes")  # fmt: skip
    d.add(*out)
    return d


def item_rows() -> list[tuple[str, ...]]:
    """Each component of the link: what, how many, each, and its loss.

    >>> item_rows()[0]
    ('Fiber', '2.5 km', '0.4 dB/km', '1 dB')
    >>> item_rows()[-1]
    ('Link loss A', '', '', '2.4 dB')
    """
    loss, _ = results()
    rows: list[tuple[str, ...]] = [
        (i.label, i.quantity, i.unit, f"{_n(i.loss_db)} dB") for i in loss.items
    ]
    rows.append(("Link loss A", "", "", f"{_n(loss.nominal_db)} dB"))
    return rows


def budget_drawing() -> Drawing:
    """The three steps on the left, the stacked bar and the table of components on the right,
    each placed from its measured extents."""
    sz = FONT_MM
    steps = equations()
    left: list = []
    y = 0.0
    width_l = 0.0
    for title, eq in steps:
        left.append(Text(0, y + sz, title, sz * 1.1, color=INK, anchor="start",
                         valign="baseline"))  # fmt: skip
        y += sz * 2.4
        left += eq.draw(0, y)
        width_l = max(width_l, eq.width, text_width(title, sz * 1.1))
        y += eq.height + GAP_MM * 0.8
    height_l = y - GAP_MM * 0.8
    bar = _bar_drawing()
    table = Table("Components (planning values)",
                  [Column("Item", 62), Column("Quantity", 30, "end"), Column("Each", 34, "end"),
                   Column("Loss", 28, "end")], item_rows(), size=sz)  # fmt: skip
    x_r = width_l + GAP_MM * 1.5
    right_w = max(bar.view[2], table.width)
    height_r = bar.view[3] + GAP_MM + table.height()
    d = Drawing(view=(0, 0, x_r + right_w, max(height_l, height_r)), units="mm", stroke=0.25,
                font=sz, title="Optical loss budget, worked")  # fmt: skip
    d.add(*left)
    d.add(Group(tuple(bar.items), transform=translate(x_r, 0)))
    d.add(*table.draw(x_r, bar.view[3] + GAP_MM))
    return d


def link_table() -> DataTable:
    """The worked link's components and totals as data."""
    loss, power = results()
    rows: list[DataRow] = [
        {"id": i.key, "item": i.label, "quantity": i.quantity, "each": i.unit,
         "loss_db": round(i.loss_db, 2), "source": "optical.budget planning values"}
        for i in loss.items
    ]  # fmt: skip
    rows += [
        {"id": "total", "item": "Link loss", "quantity": "", "each": "",
         "loss_db": round(loss.nominal_db, 2), "source": "ITU-T G.Sup39, without its margin"},
        {"id": "allowed", "item": f"Allowed by {POWER_PRESETS[PRESET].label}", "quantity": "",
         "each": "", "loss_db": round(power.max_attenuation_db, 2),
         "source": "typical module datasheet values (optical.budget)"},
        {"id": "margin", "item": "Margin to keep", "quantity": "", "each": "",
         "loss_db": loss.margin_db, "source": "optical.budget planning values"},
    ]  # fmt: skip
    return DataTable("link", "Worked link", "item",
                     (Field("item", "Item"), Field("quantity", "Quantity"),
                      Field("each", "Each"), Field("loss_db", "Loss", "dB")),
                     tuple(rows))  # fmt: skip


def optical_loss_budget() -> ReferenceSheet:
    """An optical loss budget worked through for a 10GBASE-LR campus link.

    >>> s = optical_loss_budget()
    >>> s.title
    'Optical loss budget, worked: will the link close?'
    >>> s.item("total")[1]["loss_db"], s.item("allowed")[1]["loss_db"]
    (2.4, 6.2)
    """
    loss, power = results()
    preset = POWER_PRESETS[PRESET]
    rx = power.rx_power_min_dbm or 0.0
    spare = power.max_attenuation_db - loss.nominal_db
    steps = equations()
    alt = (
        "Four worked steps. "
        + " ".join(f"{t}: {eq.alt}." for t, eq in steps)
        + " A stacked bar shows the link loss by component, "
        + ", ".join(r[0].lower() + " " + r[3] for r in item_rows()[:-1])
        + f", against {_n(power.max_attenuation_db)} dB allowed, leaving {_n(spare)} dB spare, "
        f"of which {_n(loss.margin_db)} dB is the margin to keep."
    )
    return ReferenceSheet(
        slug="optical-loss-budget",
        title="Optical loss budget, worked: will the link close?",
        lede=(
            f"Add up what the link loses, subtract it from what the transceivers allow, and "
            f"check the power left at the receiver. This {_n(LINK.length_km)} km "
            f"{preset.label.split(',')[0]} link loses {_n(loss.nominal_db)} dB of the "
            f"{_n(power.max_attenuation_db)} dB its optics allow, so {_n(rx)} dBm reaches "
            f"the receiver with {_n(spare)} dB to spare. That covers the "
            f"{_n(loss.margin_db)} dB margin kept for repairs and aging."
        ),
        body=budget_drawing(),
        alt=alt,
        notes=(
            "Coefficients, connector, splice and margin values are planning values; the "
            "transceiver figures are typical datasheet values. Use the figures of your own "
            "fiber, components and optics, and the standard you design to.",
        ),
        sources=(
            "ITU-T G-series Supplement 39 (link attenuation)",
            "ITU-T G.957 and G.959.1 (reference points S and R, power budget terms)",
            "Typical 10GBASE-LR module datasheet values (IEEE Std 802.3, Clause 52)",
        ),
        verify=("IEEE 802.3 Clause 52, for the 10GBASE-LR figures (#82)",),
        formats=("wide", "letter", "a4"),
        data=(link_table(),),
        category="Fiber and optical",
        revision=4,  # r4: the optics are compared with the link's own loss
    )
