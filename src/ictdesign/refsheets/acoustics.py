"""Reference sheet: room acoustics at a glance, the reverberation and background noise each
A/V room type aims for, the absorption of common finishes by octave band, the speech
transmission index a reverberation time and signal-to-noise ratio give, and a worked
conference room, from ``av.acoustics`` and ``data/av_acoustics.toml``."""

from .. import data
from ..av.acoustics import (
    BANDS_HZ,
    absorption_m2,
    materials,
    mid_rt60_s,
    sti,
    sti_band,
    target,
)
from ..av.rooms import Room, room_types
from ..draw import Drawing, Line, Rect, Text
from ..draw.drawing import INK
from ..draw.sheets import Column, Table
from ..spaces.floor import rect
from .data import DataTable, Field, Row
from .layout import ReferenceSheet

FONT_MM = 4.0
_FLAT_RT60_S = (0.3, 0.5, 0.8, 1.2, 2.0)  # reverberation times for the STI table, every band
_SNRS_DB = (3, 15, 30)  # speech over background noise, for the STI table
EXAMPLE = (6000, 4500, 2700)  # the worked conference room, mm
_EXAMPLE_PEOPLE = 12
# The worked room's finishes, from bare to treated: (label, ceiling, walls, people).
_EXAMPLE_CASES = (
    ("Gypsum ceiling, empty", "gypsum-ceiling", "gypsum-board", 0),
    ("Acoustic tile ceiling, empty", "acoustic-tile", "gypsum-board", 0),
    (f"Acoustic tile, {_EXAMPLE_PEOPLE} people", "acoustic-tile", "gypsum-board", _EXAMPLE_PEOPLE),
    ("Tile, panels on every wall", "acoustic-tile", "acoustic-panel", 0),
)
_BAR_MM_PER_S = 60.0  # the bar chart, on paper
SOURCE = (
    "ictdesign.dev generic planning values and design targets (data/av_acoustics.toml); "
    "ANSI/ASA S12.60 and S12.2, IEC 60268-16, by reference"
)


def target_rows() -> list[tuple[str, str, str]]:
    """Each A/V room type, the mid-frequency reverberation time it aims for and its most
    background noise.

    >>> target_rows()[1]
    ('Conference room', '0.3 to 0.6', 'NC 30')
    """
    rows = []
    for rt in room_types():
        t = target(rt.slug)
        rows.append((rt.name, f"{t.min_rt60_s:.1f} to {t.max_rt60_s:.1f}", f"NC {t.nc_limit:g}"))
    return rows


def _person_alpha() -> tuple[float, ...]:
    row = data.rows("av_acoustics", "person")[0]
    return tuple(float(row[f"alpha_{b}"]) for b in BANDS_HZ)


def material_rows() -> list[tuple[str, ...]]:
    """Each finish and its absorption coefficient in each octave band, then the absorption
    one seated person adds, in m².

    >>> material_rows()[0]
    ('Concrete block, painted', '0.10', '0.05', '0.06', '0.07', '0.09', '0.08')
    """
    rows = [(m.name, *(f"{a:.2f}" for a in m.alpha)) for m in materials()]
    rows.append(("Seated person (m² each)", *(f"{a:.2f}" for a in _person_alpha())))
    return rows


def sti_rows() -> list[tuple[str, ...]]:
    """For each reverberation time, the same in every band, the estimated speech transmission
    index at each signal-to-noise ratio, with its band.

    >>> sti_rows()[0]
    ('0.3', '0.54 fair', '0.79 excellent', '0.83 excellent')
    """
    return [
        (f"{t:g}", *(f"{v:.2f} {sti_band(v)}"
                     for v in (sti([t] * len(BANDS_HZ), snr_db=s) for s in _SNRS_DB)))
        for t in _FLAT_RT60_S
    ]  # fmt: skip


def band_rows() -> list[tuple[str, str]]:
    """Each speech transmission index band and where it starts.

    >>> band_rows()[0]
    ('Bad', 'under 0.30')
    """
    bands = data.rows("av_acoustics", "sti_band")
    rows = [("Bad", f"under {bands[0]['min_sti']:.2f}")]
    rows += [(b["name"].capitalize(), f"{b['min_sti']:.2f} and up") for b in bands]
    return rows


def example_room(ceiling: str, walls: str) -> Room:
    """The worked conference room with the given ceiling and wall finishes on a carpet floor."""
    w, d, h = EXAMPLE
    return Room("Conference", rect(0, 0, w, d), ceiling_mm=h, type="conference", seats=12,
                finishes={"floor": "carpet", "ceiling": ceiling, "walls": walls})  # fmt: skip


def example_rows() -> list[tuple[str, float]]:
    """Each case of the worked room and its mid-frequency reverberation time (Sabine).

    >>> example_rows()[0]
    ('Gypsum ceiling, empty', 1.18)
    """
    return [(label, mid_rt60_s(example_room(c, w), people=n)) for label, c, w, n in _EXAMPLE_CASES]


def material_table() -> DataTable:
    """The finishes' absorption coefficients as data, one item per finish.

    >>> material_table().rows[0]["alpha_500"]
    0.06
    """
    rows: tuple[Row, ...] = tuple(
        {"id": m.slug, "material": m.name,
         **{f"alpha_{b}": a for b, a in zip(BANDS_HZ, m.alpha, strict=True)},
         "source": m.source}
        for m in materials()
    )  # fmt: skip
    return DataTable(
        "materials",
        "Sound absorption coefficient by octave band",
        "material",
        (Field("material", "Material"), *(Field(f"alpha_{b}", f"{b} Hz") for b in BANDS_HZ)),
        rows,
    )


def target_table() -> DataTable:
    """The room type targets as data, one item per room type.

    >>> target_table().rows[1]["max_rt60_s"]
    0.6
    """
    rows: tuple[Row, ...] = tuple(
        {"id": rt.slug, "room_type": rt.name, "min_rt60_s": target(rt.slug).min_rt60_s,
         "max_rt60_s": target(rt.slug).max_rt60_s, "nc_limit": target(rt.slug).nc_limit,
         "source": target(rt.slug).source}
        for rt in room_types()
    )  # fmt: skip
    return DataTable(
        "targets",
        "Reverberation and noise targets by room type",
        "room_type",
        (Field("room_type", "Room type"), Field("min_rt60_s", "Least RT60", "s"),
         Field("max_rt60_s", "Most RT60", "s"), Field("nc_limit", "Most noise", "NC")),
        rows,
    )  # fmt: skip


def _example_bars(x: float, y: float) -> tuple[list, float, float]:
    """The worked room's mid-frequency reverberation time for each case, as bars over the
    conference room's target band. Returns the shapes, their width and height."""
    goal = target("conference")
    w, d, h = (v / 1000 for v in EXAMPLE)
    cases = example_rows()
    label_w, bar_h, pitch = 58.0, 6.0, 9.0
    longest = max(t for _, t in cases)
    span_s = int(longest) + 1
    left, top = x + label_w, y + 12
    bottom = top + pitch * len(cases)
    out: list = [Text(x, y + 4, f"A {w:g} × {d:g} × {h:g} m conference room, carpet floor: "
                      "mid-frequency RT60 (s), Sabine", FONT_MM, color=INK, anchor="start",
                      layer="notes")]  # fmt: skip
    # The target band, then each case's bar, then the seconds along the bottom.
    out.append(Rect(left + goal.min_rt60_s * _BAR_MM_PER_S, top - 2,
                    (goal.max_rt60_s - goal.min_rt60_s) * _BAR_MM_PER_S, bottom - top + 2,
                    fill="#d9f0d3", stroke="none", width=0, layer="notes"))  # fmt: skip
    out.append(Text(left + goal.max_rt60_s * _BAR_MM_PER_S + 1, top - 3,
                    f"Target {goal.min_rt60_s:g} to {goal.max_rt60_s:g} s", FONT_MM * 0.7,
                    color=INK, anchor="start", layer="notes"))  # fmt: skip
    for k, (label, t) in enumerate(cases):
        by = top + k * pitch
        fill = "#b2182b" if t > goal.max_rt60_s else "#ef8a62" if t < goal.min_rt60_s else "#2166ac"
        out.append(Text(left - 2, by + bar_h - 1.5, label, FONT_MM * 0.75, color=INK,
                        anchor="end", layer="notes"))  # fmt: skip
        out.append(Rect(left, by, t * _BAR_MM_PER_S, bar_h, fill=fill,
                        stroke=INK, width=0.2, layer="notes"))  # fmt: skip
        out.append(Text(left + t * _BAR_MM_PER_S + 1.5, by + bar_h - 1.5, f"{t:.2f} s",
                        FONT_MM * 0.75, color=INK, anchor="start", layer="notes"))  # fmt: skip
    end = left + span_s * _BAR_MM_PER_S
    out.append(Line(left, bottom, end, bottom, stroke=INK, width=0.3, layer="notes"))
    for s in range(span_s + 1):
        sx = left + s * _BAR_MM_PER_S
        out.append(Line(sx, bottom, sx, bottom + 2, stroke=INK, width=0.2, layer="notes"))
        out.append(Text(sx, bottom + 6, f"{s} s", FONT_MM * 0.7, color=INK, layer="notes"))
    return out, end + 22 - x, bottom + 8 - y


def _acoustics_drawing() -> Drawing:
    """The target, material, STI and band tables and the worked room's bars."""
    targets = Table(
        "Targets by room type",
        [Column("Room type", 48), Column("RT60", 24, "end", unit="s"),
         Column("Noise", 18, "end")],
        target_rows(),
        size=3.6,
    )  # fmt: skip
    mats = Table(
        "Sound absorption coefficient by octave band (Hz)",
        [Column("Material", 62), *(Column(f"{b:g}", 15, "end") for b in BANDS_HZ)],
        material_rows(),
        size=3.6,
    )
    stis = Table(
        "Speech transmission index (STI)",
        [Column("RT60", 22, "end", unit="s"),
         *(Column(f"S/N {s} dB", 30, "end") for s in _SNRS_DB)],
        sti_rows(),
        size=3.6,
    )  # fmt: skip
    bands = Table("STI bands", [Column("Band", 24), Column("STI", 26, "end")], band_rows(),
                  size=3.6)  # fmt: skip
    gap = 12.0
    top = max(targets.height(), mats.height()) + gap
    bars, bars_w, bars_h = _example_bars(stis.width + gap + bands.width + gap, top)
    width = max(targets.width + gap + mats.width, stis.width + gap + bands.width + gap + bars_w)
    height = top + max(stis.height(), bands.height(), bars_h)
    d = Drawing(view=(0, 0, width, height), units="mm", stroke=0.25, font=FONT_MM,
                title="Room acoustics at a glance")  # fmt: skip
    d.add(*targets.draw(0, 0))
    d.add(*mats.draw(targets.width + gap, 0))
    d.add(*stis.draw(0, top))
    d.add(*bands.draw(stis.width + gap, top))
    d.add(*bars)
    return d


def room_acoustics() -> ReferenceSheet:
    """The reverberation time and background noise each A/V room type aims for, the
    absorption of common finishes, how reverberation and noise set speech intelligibility,
    and a worked conference room.

    >>> s = room_acoustics()
    >>> s.slug, s.category
    ('room-acoustics', 'Physical security and A/V')
    """
    w, d, h = (v / 1000 for v in EXAMPLE)
    plain = example_room("gypsum-ceiling", "gypsum-board")
    mid = sum(absorption_m2(plain)[k] for k in (2, 3)) / 2
    alt = (
        "Table of A/V room types with the mid-frequency reverberation time each aims for, in "
        "seconds, and its most background noise: "
        + "; ".join(f"{r[0]}: {r[1]} s, {r[2]}" for r in target_rows())
        + ". Table of sound absorption coefficients at "
        + ", ".join(f"{b} Hz" for b in BANDS_HZ)
        + ": "
        + "; ".join(f"{r[0]}: {', '.join(r[1:])}" for r in material_rows())
        + ". Table of the estimated speech transmission index for a reverberation time the "
        "same in every band, at a speech-to-noise ratio of "
        + ", ".join(f"{s} dB" for s in _SNRS_DB)
        + ": "
        + "; ".join(f"{r[0]} s: {', '.join(r[1:])}" for r in sti_rows())
        + ". STI bands: "
        + "; ".join(f"{n} {v}" for n, v in band_rows())
        + f". Bars of the mid-frequency reverberation time of a {w:g} by {d:g} by {h:g} m "
        "conference room against its target: "
        + "; ".join(f"{label}: {t:.2f} s" for label, t in example_rows())
        + "."
    )
    return ReferenceSheet(
        slug="room-acoustics",
        title="Room acoustics at a glance",
        lede=(
            "Reverberation time is how long sound takes to fall 60 dB. Sabine's formula gives "
            "it from the room's volume and its absorption, each surface's area times its "
            "finish's coefficient: RT60 = 0.161 V / A, in seconds, cubic meters and square "
            "meters. Too much reverberation, or too much noise, and speech blurs."
        ),
        body=_acoustics_drawing(),
        alt=alt,
        notes=(
            "Mid-frequency RT60 is the mean of 500 and 1000 Hz. Eyring's formula, "
            "0.161 V / (−S ln(1 − ᾱ)), reads a little lower in rooms with much absorption. "
            f"The bare example room has {mid:.1f} m² of absorption at mid frequencies; "
            "av.acoustics.check says how much more brings it to target.",
            "The STI table takes the same RT60 in every band. It is a planning estimate from "
            "the modulation transfer of an exponential decay with noise, averaged equally over "
            "the bands, without the band weights or masking of IEC 60268-16. Measure a "
            "finished room.",
            "Coefficients are generic planning values for each kind of finish; a design takes "
            "the maker's tested values (ASTM C423 or ISO 354).",
        ),
        sources=(SOURCE,),
        verify=("the absorption coefficients, room targets and STI bands in av_acoustics (#411)",),
        formats=("wide", "letter", "a4"),
        data=(target_table(), material_table()),
        category="Physical security and A/V",
        revision=3,  # r3: IBM Plex and the new logo
    )
