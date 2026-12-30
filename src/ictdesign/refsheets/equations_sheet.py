"""Reference sheet: common ICT equations, worked, set with ``draw.equations``: decibels and dBm
(``network.wireless.rf``), free-space path loss (``network.wireless.propagation``), DC voltage
drop (``power.conductors``), Ohm's law for PoE (``power.poe``), conduit fill
(``pathways.conduit``) and pulling tension (``pathways.pull``).

Every result is the library's own call; the equations only show how it was reached.
"""

import math
from typing import TYPE_CHECKING

from ..cabling.cables import CableLine
from ..draw import Text
from ..draw.drawing import INK, MUTED
from ..draw.equations import Aligned, Frac, Op, Row, Sqrt, Sub, Sup, Sym, Unit, worked
from ..draw.text import wrap
from ..network.wireless import rf
from ..network.wireless.propagation import free_space_db
from ..pathways import conduit
from ..pathways.pull import Section, tensions
from ..power import conductors, poe
from .blocks import GAP_MM, Block, column, compose
from .data import DataTable, Field
from .data import Row as DataRow
from .layout import ReferenceSheet

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing


FONT_MM = 3.6
EQ_MM = 4.2
_CARD_W_MM = 120.0
G = 9.80665  # standard gravity, m/s² (CGPM 1901)

POWER_MW = 200.0
FSPL = {"distance_m": 10.0, "mhz": 2442.0}
_DROP_SPEC, _DROP_A, DROP_M = "10 AWG", 10.0, 30.0
POE = {"pd_w": 25.5, "voltage_v": 50.0, "channel_ohm": 12.5}
_FILL_CONDUIT, _FILL_SIZE, _FILL_CABLE, FILL_COUNT = "emt", 27, "cat6a", 4
PULL = {"weight_kg_per_m": 1.0, "friction": 0.35, "straight_m": 30.0, "bend_deg": 90.0}


def _n(v: float, digits: int = 2) -> str:
    """A number as set: rounded, trailing zeros dropped, a true minus."""
    return f"{round(v, digits):g}".replace("-", "−")


def results() -> dict[str, float]:
    """Each worked result, from the library's own call.

    >>> r = results()
    >>> r["dbm"], r["fspl_db"], r["drop_v"], r["pse_w"]
    (23.01, 60.2, 1.97, 30.0)
    >>> round(r["fill_pct"], 1), round(r["straight_n"]), round(r["bend_n"])
    (32.7, 103, 178)
    """
    c = conductors.conductor(_DROP_SPEC)
    fill = conduit.calculate(_FILL_CONDUIT, _FILL_SIZE,
                             [CableLine.of(_FILL_CABLE, FILL_COUNT)])  # fmt: skip
    steps = tensions([Section("straight", PULL["straight_m"]),
                      Section("bend", angle_deg=PULL["bend_deg"], radius_m=0.3)],
                     PULL["weight_kg_per_m"], PULL["friction"], 1.0)  # fmt: skip
    return {
        "dbm": rf.mw_to_dbm(POWER_MW),
        "fspl_db": free_space_db(**FSPL),
        "drop_v": conductors.voltage_drop_v(c, _DROP_A, DROP_M),
        "loop_ohm": conductors.loop_ohm(c, DROP_M),
        "pse_w": round(poe.pse_power_w(**POE), 2),
        "conduit_mm2": fill.conduit_area_mm2,
        "cables_mm2": fill.total_area_mm2,
        "od_mm": fill.lines[0].od_mm,
        "fill_pct": fill.fill_pct,
        "limit_pct": fill.limit_pct,
        "straight_n": steps[0].tension_n,
        "bend_n": steps[1].tension_n,
    }


def equations() -> list[tuple[str, Aligned, str]]:
    """Each worked equation, with its heading and a line on what it shows.

    >>> [t for t, _, _ in equations()][:3]
    ['Power in dBm', 'Free-space path loss', 'DC voltage drop, out and back']
    >>> equations()[3][1].alt.split("; ")[-1]
    'equals 30 W'
    """
    r = results()
    plus, minus, times = Op("+"), Op("−"), Op("×")
    log = Sub("log", "10")  # set without parentheses: a sheet draws no curves
    dbm = worked(
        Sub("P", "dBm"), Row(Sym("10"), log, Frac(Sub("P", "mW"), Unit("1", "mW"))),
        Row(Sym("10"), log, Frac(Unit(_n(POWER_MW), "mW"), Unit("1", "mW"))),
        Unit(_n(r["dbm"]), "dBm"), size=EQ_MM)  # fmt: skip
    fspl = worked(
        Sub("L", "fs"),
        Row(Sym("20"), log, Sub("d", "m"), plus, Sym("20"), log, Sub("f", "MHz"), minus,
            Sym("27.55")),
        Row(Sym("20"), log, Sym(_n(FSPL["distance_m"])), plus, Sym("20"), log,
            Sym(_n(FSPL["mhz"])), minus, Sym("27.55")),
        Unit(_n(r["fspl_db"]), "dB"), size=EQ_MM)  # fmt: skip
    drop = worked(
        Sub("V", "drop"), Row(Sym("I"), times, Sym("2"), Sym("ℓ"), Sym("r")),
        Row(Unit(_n(_DROP_A), "A"), times, Unit(_n(r["loop_ohm"], 3), "Ω")),
        Unit(_n(r["drop_v"]), "V"), size=EQ_MM)  # fmt: skip
    v, rr, pd = POE["voltage_v"], POE["channel_ohm"], POE["pd_w"]
    pse = worked(
        Sub("P", "PSE"),
        Row(Sym("V"), Op("·"), Frac(Row(Sym("V"), minus, Sqrt(Row(Sup("V", "2"), minus, Sym("4"),
                                                                 Sym("R"), Sub("P", "PD")))),
                                    Row(Sym("2"), Sym("R")))),
        Row(Sym(_n(v)), Op("·"), Frac(Row(Sym(_n(v)), minus,
                                          Sqrt(Row(Sup(_n(v), "2"), minus, Sym("4"), times,
                                                   Sym(_n(rr)), times, Sym(_n(pd))))),
                                      Row(Sym("2"), times, Sym(_n(rr))))),
        Unit(_n(r["pse_w"]), "W"), size=EQ_MM)  # fmt: skip
    fill = worked(
        Sym("fill"), Frac(Row(Sym("n"), Op("·"), Frac(Row(Sym("π"), Sup("d", "2")), Sym("4"))),
                          Sub("A", "conduit")),
        Frac(Row(Sym(f"{FILL_COUNT}"), Op("·"),
                 Frac(Row(Sym("π"), Op("·"), Sup(_n(r["od_mm"]), "2")), Sym("4"))),
             Sym(_n(r["conduit_mm2"], 1))),
        Unit(_n(r["fill_pct"], 1), "%"), size=EQ_MM)  # fmt: skip
    w = PULL["weight_kg_per_m"]
    straight = worked(
        Sub("T", "straight"), Row(Sym("W"), Op("·"), Sym("g"), Op("·"), Sym("μ"), Op("·"),
                                  Sym("L")),
        Row(Unit(_n(w), "kg/m"), times, Sym(_n(G)), times, Sym(_n(PULL["friction"])), times,
            Unit(_n(PULL["straight_m"]), "m")),
        Unit(_n(r["straight_n"], 0), "N"), size=EQ_MM)  # fmt: skip
    theta = math.radians(PULL["bend_deg"])
    e = Sym("e", upright=True)  # the constant
    bend = worked(
        Sub("T", "out"), Row(Sub("T", "in"), Op("·"), Sup(e, Row(Sym("μ"), Sym("θ")))),
        Row(Unit(_n(r["straight_n"], 0), "N"), times,
            Sup(e, Row(Sym(_n(PULL["friction"])), Op("·"), Sym(_n(theta, 3))))),
        Unit(_n(r["bend_n"], 0), "N"), size=EQ_MM)  # fmt: skip
    return [
        ("Power in dBm", dbm, "Every 3 dB doubles the power and every 10 dB multiplies it by "
         "ten, so 200 mW is about 23 dBm and 1 W is 30 dBm."),
        ("Free-space path loss", fspl, "Distance in meters, frequency in MHz: a Wi-Fi radio "
         "10 m away at 2442 MHz, before any wall."),
        ("DC voltage drop, out and back", drop,
         f"r is the conductor's resistance per meter; {_DROP_SPEC} solid copper at 20 °C, "
         f"{_n(DROP_M)} m one way."),
        ("Ohm's law for PoE", pse, "The current that brings the device its power over a channel "
         "of loop resistance R; the PSE sends that current at V. Type 2: 25.5 W over 12.5 Ω "
         "needs 30 W."),
        ("Conduit fill", fill, f"Four Cat 6A cables, {_n(r['od_mm'])} mm across, in EMT "
         f"metric 27 (trade size 1, {_n(r['conduit_mm2'], 1)} mm² inside), against the "
         f"{_n(r['limit_pct'])} % limit for more than two cables."),
        ("Pulling tension, a straight", straight, "Weight per meter, gravity, the coefficient "
         "of friction and the length."),
        ("Pulling tension, a bend", bend, "A bend multiplies the tension coming into it by "
         "e^(μθ), θ in radians: here a 90° bend after the straight."),
    ]  # fmt: skip


def card(title: str, eq: Aligned, note: str) -> Block:
    """One equation: its heading, the worked lines and the note under them."""
    sz = FONT_MM
    lines = wrap(note, sz * 0.9, _CARD_W_MM)
    height = sz * 2.4 + eq.height + sz * 1.6 + len(lines) * sz * 0.9 * 1.35

    def parts(x: float, y: float) -> list:
        out: list = [Text(x, y + sz, title.upper(), sz, color=INK, anchor="start",
                          valign="baseline")]  # fmt: skip
        out += eq.draw(x, y + sz * 2.4)
        ly = y + sz * 2.4 + eq.height + sz * 1.6
        for i, line in enumerate(lines):
            out.append(Text(x, ly + i * sz * 0.9 * 1.35, line, sz * 0.9, color=MUTED,
                            anchor="start", valign="top", layer="notes"))  # fmt: skip
        return out

    return Block(max(_CARD_W_MM, eq.width), height, parts)


def _equations_drawing() -> "Drawing":
    """The cards in two columns."""
    cards = [card(*e) for e in equations()]
    half = (len(cards) + 1) // 2
    return compose([[column(cards[:half], GAP_MM), column(cards[half:], GAP_MM)]],
                   "Common ICT equations")  # fmt: skip


def _results_table() -> DataTable:
    """The worked results as data."""
    names = {"dbm": ("Power in dBm", "dBm"), "fspl_db": ("Free-space path loss", "dB"),
             "drop_v": ("DC voltage drop", "V"), "pse_w": ("PoE power at the PSE", "W"),
             "fill_pct": ("Conduit fill", "%"), "straight_n": ("Tension after a straight", "N"),
             "bend_n": ("Tension after a bend", "N")}  # fmt: skip
    r = results()
    rows: tuple[DataRow, ...] = tuple(
        {"id": k.replace("_", "-"), "quantity": n, "value": round(r[k], 2), "unit": u,
         "source": "the library call named in the sheet's notes"}
        for k, (n, u) in names.items())  # fmt: skip
    return DataTable("results", "Worked results", "quantity",
                     (Field("quantity", "Quantity"), Field("value", "Value"),
                      Field("unit", "Unit")), rows)  # fmt: skip


def common_equations() -> ReferenceSheet:
    """The equations an ICT designer works most, each worked once.

    >>> s = common_equations()
    >>> s.slug, s.category
    ('common-equations', 'Standards and units')
    """
    alt = "Worked equations: " + "; ".join(f"{t}: {e.alt}" for t, e, _ in equations()) + "."
    return ReferenceSheet(
        slug="common-equations",
        title="Common ICT equations, worked: dB, path loss, voltage drop, PoE, fill and pulls",
        lede=(
            "Seven equations a designer reaches for, each with its values put in and its "
            "result: power in dBm, free-space path loss, DC voltage drop, the power a PoE port "
            "sends, conduit fill and pulling tension."
        ),
        body=_equations_drawing(),
        alt=alt,
        notes=(
            "Results come from network.wireless.rf, network.wireless.propagation, "
            "power.conductors, power.poe, pathways.conduit and pathways.pull; the equations "
            "show how each was reached. Check a real pull against the cable maker's limits.",
        ),
        sources=(
            "ITU-R P.525 (free-space attenuation)",
            "IEEE 802.3, clauses 33 and 145 (PoE power and channel resistance)",
            "NEC Chapter 9, Table 1 (conduit fill)",
            "IEEE 1185 (cable pulling equations)",
            "NBS Handbook 100, Copper Wire Tables (1966)",
        ),
        verify=("NEC Chapter 9 fill limits and IEEE 1185 equations",),
        formats=("letter-portrait", "a4-portrait"),
        data=(_results_table(),),
        category="Standards and units",
        revision=3,  # r3: IBM Plex and the new logo
    )
