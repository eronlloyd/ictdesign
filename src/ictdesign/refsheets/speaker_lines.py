"""Reference sheet: 70 V and 100 V speaker lines, the impedance each transformer tap puts on
its line, how far a zone can run on each cable before it loses too much, and how many taps an
amplifier channel takes with headroom, from ``av.loads`` and ``data/av_amplifiers.toml``."""

from .. import data
from ..av.loads import Load, Zone, line, line_loss_db, zone_impedance_ohm
from ..draw import Drawing, Line, Rect, Text
from ..draw.drawing import INK
from ..draw.sheets import Column, Table
from ..power.conductors import conductor, loop_ohm
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 4.0
_TAPS_W = (0.5, 1, 2, 4, 8, 16, 32)  # common transformer taps
LINES = ("25v", "70v", "100v")
CABLES = ("18 AWG Cu", "16 AWG Cu", "14 AWG Cu", "12 AWG Cu")
_ZONE_LOADS_W = (30, 60, 120, 240)  # zone loads, for the longest runs
_AMPLIFIERS_W = (60, 120, 250, 500)  # channel ratings, for the loading table
_SPEAKER_TAPS_W = (2, 4, 8)  # taps counted in the loading table
SOURCE = (
    "ictdesign.dev design rules (data/av_amplifiers.toml); conductor resistance from "
    "data/conductors.toml"
)


def _rule() -> dict:
    return data.rows("av_amplifiers", "rule")[0]


def tap_rows() -> list[tuple[str, ...]]:
    """For each common tap, the impedance (ohms) one loudspeaker on it puts on a 25, 70.7 and
    100 V line.

    >>> tap_rows()[3]
    ('4', '156', '1,250', '2,500')
    """
    rows = []
    for tap in _TAPS_W:
        ohms = [zone_impedance_ohm(Zone("tap", (Load("S", tap_w=tap),), line=s)) for s in LINES]
        rows.append((f"{tap:g}", *(f"{z:,.0f}" for z in ohms)))
    return rows


def longest_run_m(load_w: float, cable: str, line_slug: str = "70v") -> float:
    """The longest run, amplifier to the farthest loudspeaker, at which a zone of ``load_w``
    on ``line_slug`` loses ``max_line_loss_db``: the loop resistance R that makes
    20 log((Z + R) / Z) equal the limit, over the cable's resistance per meter.

    >>> round(longest_run_m(60, "16 AWG Cu"))
    187
    """
    z = line(line_slug).voltage_v ** 2 / load_w
    r = z * (10 ** (_rule()["max_line_loss_db"] / 20) - 1)
    return r / loop_ohm(conductor(cable), 1.0)


def run_rows(line_slug: str) -> list[tuple[str, ...]]:
    """For each cable, the longest run (m) of each zone load on the line.

    >>> run_rows("70v")[1]
    ('16 AWG Cu', '375', '187', '94', '47')
    """
    return [(c, *(f"{longest_run_m(w, c, line_slug):,.0f}" for w in _ZONE_LOADS_W))
            for c in CABLES]  # fmt: skip


def loading_rows() -> list[tuple[str, ...]]:
    """For each channel rating, the most taps it takes with headroom and how many loudspeakers
    on each tap that is.

    >>> loading_rows()[0]
    ('60', '48', '24', '12', '6')
    """
    share = _rule()["max_load_fraction"]
    return [(f"{p:g}", f"{p * share:g}", *(f"{int(p * share // t)}" for t in _SPEAKER_TAPS_W))
            for p in _AMPLIFIERS_W]  # fmt: skip


def run_table() -> DataTable:
    """The longest runs as data, one item per cable and line.

    >>> run_table().rows[0]["load_60w_m"]
    118.0
    """
    rows: tuple[Row, ...] = tuple(
        {"id": f"{s}-{c.split()[0]}-awg", "line": line(s).name, "cable": c,
         **{f"load_{w}w_m": round(longest_run_m(w, c, s)) * 1.0 for w in _ZONE_LOADS_W},
         "source": SOURCE}
        for s in ("70v", "100v") for c in CABLES
    )  # fmt: skip
    return DataTable(
        "runs",
        "Longest run for the line loss limit",
        "cable",
        (Field("line", "Line"), Field("cable", "Cable"),
         *(Field(f"load_{w}w_m", f"{w} W zone", "m") for w in _ZONE_LOADS_W)),
        rows,
    )  # fmt: skip


def _line_sketch(x: float, y: float) -> tuple[list, float, float]:
    """A constant-voltage zone: the amplifier, the line and four loudspeakers, each on its
    transformer tap. Returns the shapes, their width and height."""
    out: list = [Text(x, y + 4, "A 70.7 V zone: every loudspeaker on its own tap", FONT_MM,
                      color=INK, anchor="start", layer="notes")]  # fmt: skip
    top, low = y + 14, y + 30
    out.append(Rect(x, top - 4, 26, 24, fill="#d1e5f0", stroke=INK, width=0.3, layer="notes"))
    out.append(Text(x + 13, top + 7, "AMP", FONT_MM * 0.8, color=INK, layer="notes"))
    out.append(Text(x + 13, top + 13, "70.7 V", FONT_MM * 0.7, color=INK, layer="notes"))
    end = x + 26 + 4 * 32
    for wy in (top, low):
        out.append(Line(x + 26, wy, end, wy, stroke=INK, width=0.4, layer="notes"))
    for k, tap in enumerate((4, 4, 2, 8)):
        sx = x + 44 + k * 32
        out.append(Line(sx, top, sx, top + 4, stroke=INK, width=0.3, layer="notes"))
        out.append(Line(sx, low, sx, low - 4, stroke=INK, width=0.3, layer="notes"))
        out.append(Rect(sx - 4, top + 4, 8, 12, fill="#f4f8fb", stroke=INK, width=0.3,
                        layer="notes"))  # fmt: skip
        out.append(Text(sx, top + 12, f"{tap} W", FONT_MM * 0.65, color=INK, layer="notes"))
        out.append(Text(sx, low + 6, f"S{k + 1}", FONT_MM * 0.7, color=INK, layer="notes"))
    out.append(Text(x, low + 14, "Taps add: 4 + 4 + 2 + 8 = 18 W. The amplifier sees "
                    f"70.7² / 18 = {70.7**2 / 18:.0f} Ω.", FONT_MM * 0.75, color=INK,
                    anchor="start", layer="notes"))  # fmt: skip
    return out, end - x, low + 16 - y


def _speaker_drawing() -> Drawing:
    """The tap, run and loading tables and the zone sketch."""
    taps = Table(
        "Tap impedance (Ω)",
        [Column("Tap", 16, "end", unit="W"),
         *(Column(line(s).name, 26, "end") for s in LINES)],
        tap_rows(),
        size=3.6,
    )  # fmt: skip
    load_cols = [Column(f"{w} W", 16, "end") for w in _ZONE_LOADS_W]
    loss = _rule()["max_line_loss_db"]
    runs70 = Table(f"Longest run, 70.7 V, {loss:g} dB (m)",
                   [Column("Cable", 26), *load_cols], run_rows("70v"), size=3.6)  # fmt: skip
    runs100 = Table(f"Longest run, 100 V, {loss:g} dB (m)",
                    [Column("Cable", 26), *load_cols], run_rows("100v"), size=3.6)  # fmt: skip
    share = _rule()["max_load_fraction"]
    loading = Table(
        f"Channel loading at {share:.0%}",
        [Column("Channel", 20, "end", unit="W"), Column("Taps", 18, "end", unit="W"),
         *(Column(f"{t} W taps", 20, "end") for t in _SPEAKER_TAPS_W)],
        loading_rows(),
        size=3.6,
    )  # fmt: skip
    gap = 12.0
    sketch, sketch_w, sketch_h = _line_sketch(taps.width + gap, 0)
    top = max(taps.height(), sketch_h) + gap
    width = max(taps.width + gap + sketch_w,
                runs70.width + gap + runs100.width + gap + loading.width)  # fmt: skip
    height = top + max(runs70.height(), runs100.height(), loading.height())
    d = Drawing(view=(0, 0, width, height), units="mm", stroke=0.25, font=FONT_MM,
                title="70 V and 100 V speaker lines")  # fmt: skip
    d.add(*taps.draw(0, 0))
    d.add(*sketch)
    d.add(*runs70.draw(0, top))
    d.add(*runs100.draw(runs70.width + gap, top))
    d.add(*loading.draw(runs70.width + gap + runs100.width + gap, top))
    return d


def speaker_lines() -> ReferenceSheet:
    """The impedance of each tap on 25, 70.7 and 100 V lines, the longest run of a zone on
    each cable, and how many taps a channel takes with headroom.

    >>> s = speaker_lines()
    >>> s.slug, s.category
    ('speaker-lines', 'Physical security and A/V')
    """
    loss, share = _rule()["max_line_loss_db"], _rule()["max_load_fraction"]
    low = Zone("Low-Z", (Load("L", impedance_ohm=8),), line="low-z", cable="14 AWG Cu",
               length_m=30)  # fmt: skip
    alt = (
        "Table of the impedance in ohms one loudspeaker on each tap puts on a 25, 70.7 and "
        "100 V line: "
        + "; ".join(f"{r[0]} W: {', '.join(r[1:])}" for r in tap_rows())
        + f". Tables of the longest run in meters at {loss:g} dB loss for zone loads of "
        + ", ".join(f"{w} W" for w in _ZONE_LOADS_W)
        + ", on a 70.7 V line: "
        + "; ".join(f"{r[0]}: {', '.join(r[1:])}" for r in run_rows("70v"))
        + "; on a 100 V line: "
        + "; ".join(f"{r[0]}: {', '.join(r[1:])}" for r in run_rows("100v"))
        + f". Table of the taps a channel takes at {share:.0%} of its rating and the "
        "loudspeakers on 2, 4 and 8 W taps that is: "
        + "; ".join(f"{r[0]} W: {r[1]} W, {', '.join(r[2:])}" for r in loading_rows())
        + ". A sketch of a 70.7 V zone with four loudspeakers on 4, 4, 2 and 8 W taps."
    )
    return ReferenceSheet(
        slug="speaker-lines",
        title="70 V and 100 V speaker lines",
        lede=(
            "On a constant-voltage line every loudspeaker has a transformer tapped at the "
            "power it draws at the line's rated voltage. A zone's load is the sum of its taps, "
            "and the amplifier sees the line voltage squared over that load, so long runs of "
            "many loudspeakers stay on thin cable."
        ),
        body=_speaker_drawing(),
        alt=alt,
        notes=(
            f"Runs are to the farthest loudspeaker, worked as if the whole load sat there, so "
            f"the worst case. On low impedance an 8 Ω loudspeaker on 30 m of 14 AWG already "
            f"loses {line_loss_db(low):.2f} dB.",
            f"Keep a channel's taps to {share:.0%} of its rating for headroom; "
            "av.loads.check warns past that and errors past the rating. Each "
            "loudspeaker's tap sets its level.",
            "Use the maker's tap list and the amplifier's rated output at the line voltage. "
            "Plenum spaces need plenum-rated cable.",
        ),
        sources=(SOURCE,),
        verify=("the headroom and line loss rules in av_amplifiers (#411)",),
        formats=("wide", "letter", "a4"),
        data=(run_table(),),
        category="Physical security and A/V",
        revision=3,  # r3: IBM Plex and the new logo
    )
