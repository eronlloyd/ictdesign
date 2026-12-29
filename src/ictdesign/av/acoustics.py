"""Room acoustics for A/V rooms: absorption from a room's finishes by octave band, reverberation
time (Sabine and Eyring), background noise and reverberation against the room type's targets,
and an estimate of the speech transmission index. These are planning estimates, not detailed
modeling.

A room's ``finishes`` name the material of each surface (``av.rooms.Room.surfaces``). The
materials, and the absorption a seated person adds, come from ``data/av_acoustics.toml``. Each
surface's area times its material's coefficient, summed, is the room's absorption in each
octave band, and Sabine's formula turns absorption and volume into a reverberation time:

>>> from ictdesign.av.rooms import Room
>>> from ictdesign.spaces.floor import rect
>>> finishes = {"floor": "carpet", "ceiling": "gypsum-ceiling", "walls": "gypsum-board"}
>>> room = Room("Conference 2.104", rect(0, 0, 6000, 4500), ceiling_mm=2700,
...             type="conference", seats=12, finishes=finishes)
>>> absorption_m2(room)
(24.81, 9.99, 7.97, 13.34, 22.06, 25.08)
>>> rt60_s(room)
(0.47, 1.17, 1.47, 0.88, 0.53, 0.47)
>>> mid_rt60_s(room)
1.18

That is nearly twice the 0.6 s a conference room aims for. ``check`` says so, and an acoustic tile
ceiling brings it into range:

>>> [str(p) for p in check(room)]  # doctest: +NORMALIZE_WHITESPACE
['error (reverberation): Conference 2.104: 1.18 s mid-frequency reverberation (Sabine), over
 the 0.6 s a conference room aims for. Add about 8.9 m² of absorption at 500 to 1000 Hz.']
>>> room.finishes["ceiling"] = "acoustic-tile"
>>> mid_rt60_s(room), check(room)
(0.42, [])

People absorb sound too: twelve seated people bring it down further, and Eyring's formula,
better for rooms with much absorption, gives a little less than Sabine's:

>>> mid_rt60_s(room, people=12), mid_rt60_s(room, people=12, method="eyring")
(0.35, 0.3)

``sti`` estimates the speech transmission index from the reverberation time in each band and
the speech level over the background noise. A quiet room with 15 dB of speech over the noise
scores well; at 3 dB the noise drags it down:

>>> estimate = sti(rt60_s(room, people=12), snr_db=15)
>>> estimate, sti_band(estimate)
(0.776, 'excellent')
>>> noisy = sti(rt60_s(room, people=12), snr_db=3)
>>> noisy, sti_band(noisy)
(0.536, 'fair')

Every value is pending validation (#411). Air absorption, room shape and where the absorption
is placed are not modeled; for halls and critical rooms, use a dedicated acoustic tool.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache
from math import log, log10, pi, sqrt
from typing import TYPE_CHECKING, Literal

from .. import data
from ..errors import ICTDesignError
from ..precision import EPS, fmt
from .problems import Problem
from .rooms import Room

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing
    from ..draw.sheets import Table


__all__ = [
    "BANDS_HZ",
    "AcousticsError",
    "Material",
    "Target",
    "absorption_m2",
    "check",
    "material",
    "materials",
    "mid_rt60_s",
    "rt60_s",
    "rt60_table",
    "sti",
    "sti_band",
    "summary_sheet",
    "target",
]

BANDS_HZ = (125, 250, 500, 1000, 2000, 4000)
_MID = (2, 3)  # 500 and 1000 Hz: the mid-frequency reverberation time
_SABINE_K = 0.161  # s/m: 24 ln 10 over the speed of sound, 343 m/s
_MODULATION_HZ = (0.63, 0.8, 1.0, 1.25, 1.6, 2.0, 2.5, 3.15, 4.0, 5.0, 6.3, 8.0, 10.0, 12.5)
Method = Literal["sabine", "eyring"]


class AcousticsError(ICTDesignError):
    """A material, room or estimate the library cannot work out."""


@dataclass(frozen=True, slots=True)
class Material:
    """A finish and its sound absorption coefficient in each band of ``BANDS_HZ``."""

    slug: str
    name: str
    alpha: tuple[float, ...]
    source: str


@dataclass(frozen=True, slots=True)
class Target:
    """What a room type aims for: mid-frequency reverberation time between ``min_rt60_s`` and
    ``max_rt60_s``, and background noise at most NC ``nc_limit``."""

    room_type: str
    min_rt60_s: float
    max_rt60_s: float
    nc_limit: float
    source: str


def _alpha(row: dict) -> tuple[float, ...]:
    return tuple(float(row[f"alpha_{b}"]) for b in BANDS_HZ)


@cache
def _materials() -> dict[str, Material]:
    return {r["slug"]: Material(r["slug"], r["name"], _alpha(r), r["source"])
            for r in data.rows("av_acoustics", "material")}  # fmt: skip


@cache
def _person() -> tuple[float, ...]:
    return _alpha(data.rows("av_acoustics", "person")[0])


@cache
def _targets() -> dict[str, Target]:
    return {r["room_type"]: Target(r["room_type"], float(r["min_rt60_s"]),
                                   float(r["max_rt60_s"]), float(r["nc_limit"]), r["source"])
            for r in data.rows("av_acoustics", "target")}  # fmt: skip


def materials() -> list[Material]:
    """Every material in ``data/av_acoustics.toml``."""
    return list(_materials().values())


def material(name: str) -> Material:
    """A material by its slug or name, any case, spaces for hyphens (``"gypsum board"``)."""
    key = name.strip().lower().replace(" ", "-")
    found = _materials()
    if key in found:
        return found[key]
    for m in found.values():
        if m.name.lower() == name.strip().lower():
            return m
    raise AcousticsError(f"Unknown material “{name}”; one of {', '.join(found)}.")


def target(room_type: str) -> Target:
    """The reverberation and noise targets of a room type."""
    try:
        return _targets()[room_type]
    except KeyError:
        known = ", ".join(_targets())
        raise AcousticsError(
            f"No acoustic target for room type “{room_type}”; one of {known}."
        ) from None


def _unfinished(room: Room) -> list[str]:
    return [s.name for s in room.surfaces if not s.material]


def absorption_m2(room: Room, *, people: int = 0) -> tuple[float, ...]:
    """The room's absorption in each band of ``BANDS_HZ``, in m² (metric sabins): each
    surface's area times its material's coefficient, plus ``people`` seated people."""
    missing = _unfinished(room)
    if missing:
        raise AcousticsError(f"{room.name}: give a finish for {', '.join(missing)}.")
    total = [0.0] * len(BANDS_HZ)
    for s in room.surfaces:
        a = material(s.material).alpha
        for k in range(len(BANDS_HZ)):
            total[k] += s.area_m2 * a[k]
    for k, per in enumerate(_person()):
        total[k] += people * per
    return tuple(round(t, 2) for t in total)


def _area_m2(room: Room) -> float:
    return sum(s.area_m2 for s in room.surfaces)


def rt60_s(room: Room, *, people: int = 0, method: Method = "sabine") -> tuple[float, ...]:
    """The reverberation time in each band of ``BANDS_HZ``, in seconds, by Sabine's formula
    (0.161 V / A) or Eyring's (0.161 V / (−S ln(1 − ᾱ)))."""
    if method not in ("sabine", "eyring"):
        raise AcousticsError(f"Method is 'sabine' or 'eyring', not {method!r}.")
    v, s = room.volume_m3, _area_m2(room)
    out = []
    for a in absorption_m2(room, people=people):
        if a <= 0:
            raise AcousticsError(f"{room.name}: no absorption in a band; check the finishes.")
        if method == "sabine":
            out.append(_SABINE_K * v / a)
        else:
            mean = min(a / s, 0.99)
            out.append(_SABINE_K * v / (-s * log(1 - mean)))
    return tuple(round(t, 2) for t in out)


def mid_rt60_s(room: Room, *, people: int = 0, method: Method = "sabine") -> float:
    """The mid-frequency reverberation time: the mean of 500 and 1000 Hz."""
    t = rt60_s(room, people=people, method=method)
    return round(sum(t[k] for k in _MID) / len(_MID), 2)


def sti(rt60_by_band_s: Iterable[float], *, snr_db: float = 15.0) -> float:
    """An estimate of the speech transmission index from the reverberation time in each band
    and the speech level over the background noise (``snr_db``): the modulation transfer of an
    exponential decay with noise (Houtgast and Steeneken) at the 14 modulation frequencies,
    each turned into a transmission index and averaged equally over the bands. Without IEC
    60268-16's band weights or masking corrections, it is a planning estimate."""
    noise = 1 / (1 + 10 ** (-snr_db / 10))
    bands = []
    for t in rt60_by_band_s:
        if t <= 0:
            raise AcousticsError("Give reverberation times above zero.")
        ti = []
        for f in _MODULATION_HZ:
            m = noise / sqrt(1 + (2 * pi * f * t / 13.8) ** 2)
            m = min(max(m, EPS), 1 - EPS)
            snr = min(max(10 * log10(m / (1 - m)), -15.0), 15.0)
            ti.append((snr + 15) / 30)
        bands.append(sum(ti) / len(ti))
    return round(sum(bands) / len(bands), 3)


def sti_band(value: float) -> str:
    """The name of the band a speech transmission index falls in: bad, poor, fair, good or
    excellent."""
    name = "bad"
    for r in data.rows("av_acoustics", "sti_band"):
        if value >= r["min_sti"] - EPS:
            name = r["name"]
    return name


def check(
    room: Room,
    *,
    people: int = 0,
    method: Method = "sabine",
    nc_value: float | None = None,
) -> list[Problem]:
    """What is wrong with a room's acoustics for its type: surfaces without a finish, a
    mid-frequency reverberation time over or under its target (with the absorption to add to
    bring it down) and background noise (``nc_value``, an NC rating) over its target."""
    missing = _unfinished(room)
    if missing:
        return [Problem("finish", f"{room.name}: give a finish for {', '.join(missing)}.",
                        refs=(room.name, *missing))]  # fmt: skip
    goal = target(room.type)
    out: list[Problem] = []
    t = mid_rt60_s(room, people=people, method=method)
    name = room.room_type.name.lower()
    if t > goal.max_rt60_s + EPS:
        a = absorption_m2(room, people=people)
        have = sum(a[k] for k in _MID) / len(_MID)
        need = _SABINE_K * room.volume_m3 / goal.max_rt60_s
        out.append(Problem(
            "reverberation",
            f"{room.name}: {t:g} s mid-frequency reverberation ({method.capitalize()}), over the "
            f"{goal.max_rt60_s:g} s a {name} aims for. Add about {need - have:.1f} m² of "
            "absorption at 500 to 1000 Hz.",
            refs=(room.name,),
            source=goal.source,
        ))  # fmt: skip
    elif t < goal.min_rt60_s - EPS:
        out.append(Problem(
            "reverberation",
            f"{room.name}: {t:g} s mid-frequency reverberation ({method.capitalize()}), under the "
            f"{goal.min_rt60_s:g} s a {name} aims for; it will sound dead.",
            refs=(room.name,),
            severity="warning",
            source=goal.source,
        ))  # fmt: skip
    if nc_value is not None and nc_value > goal.nc_limit + EPS:
        out.append(Problem(
            "background-noise",
            f"{room.name}: background noise NC {nc_value:g}, over the NC {goal.nc_limit:g} a "
            f"{name} aims for.",
            refs=(room.name,),
            source=goal.source,
        ))  # fmt: skip
    return out


def rt60_table(room: Room, *, people: int = 0) -> "Table":
    """The room's acoustic summary as a ``draw.sheets.Table``: each surface with its material
    and area, its absorption in each band, the totals, and the reverberation time by Sabine
    and Eyring in each band."""
    from ..draw.sheets import Column, Table

    cols = [Column("Surface", 34), Column("Material", 52), Column("Area", 18, "end", unit="m²")]
    cols += [Column(f"{b:g}", 15, "end") for b in BANDS_HZ]
    rows: list[tuple[str, ...]] = []
    for s in room.surfaces:
        m = material(s.material)
        rows.append((s.name, m.name, f"{s.area_m2:.1f}",
                     *(f"{s.area_m2 * a:.2f}" for a in m.alpha)))  # fmt: skip
    if people:
        rows.append(("People", f"{people} seated", "", *(f"{people * a:.2f}" for a in _person())))
    rows.append(("Absorption", "m²", "", *(f"{a:.2f}" for a in absorption_m2(room, people=people))))
    for method in ("sabine", "eyring"):
        t = rt60_s(room, people=people, method=method)
        rows.append((f"RT60, {method.capitalize()}", "s", "", *(f"{x:.2f}" for x in t)))
    return Table(f"{room.name}: absorption (m²) and reverberation time by octave band (Hz)",
                 cols, rows, size=3.2)  # fmt: skip


def summary_sheet(
    room: Room,
    *,
    people: int = 0,
    method: Method = "sabine",
    nc_value: float | None = None,
    snr_db: float = 15.0,
    gain_db: tuple[float, float] | None = None,
) -> "Drawing":
    """The room's acoustic summary sheet, as a ``draw.Drawing`` in mm: the reverberation time
    by octave band (Sabine and Eyring) against the room type's target range, a results table
    (mid-frequency reverberation, background noise, speech transmission index and, with
    ``gain_db`` as ``(potential, needed)`` acoustic gain from ``av.microphones``, gain before
    feedback), and ``rt60_table`` below with the working out. Each result says whether it
    meets the target, so the sheet reads on its own."""
    from ..draw import Drawing, Text
    from ..draw.chart import Axis, LineChart, Series
    from ..draw.sheets import Column, Table

    goal = target(room.type)
    sabine = rt60_s(room, people=people)
    eyring = rt60_s(room, people=people, method="eyring")
    bands = tuple(f"{b:g} Hz" for b in BANDS_HZ)
    hi = max(max(sabine), goal.max_rt60_s)
    chart = LineChart(bands, (
        Series("RT60, Sabine", sabine),
        Series("RT60, Eyring", eyring),
        Series(f"Target, up to {goal.max_rt60_s:g} s", (goal.max_rt60_s,) * len(BANDS_HZ),
               color="#6b6b6b", dash=True),
        Series(f"Target, at least {goal.min_rt60_s:g} s", (goal.min_rt60_s,) * len(BANDS_HZ),
               color="#a8a8a8", dash=True),
    ), x_axis=Axis("Octave band"), y_axis=Axis("Reverberation time (s)", lo=0, hi=hi * 1.15),
        title="Reverberation time by octave band", width_mm=150, height_mm=80,
        notes=(f"Target range for a {room.room_type.name.lower()}, 500 to 1000 Hz average.",
               "Planning estimate, pending validation (#411)."))  # fmt: skip

    t = mid_rt60_s(room, people=people, method=method)
    if t > goal.max_rt60_s + EPS:
        verdict = f"Over by {t - goal.max_rt60_s:.2f} s"
    elif t < goal.min_rt60_s - EPS:
        verdict = f"Under by {goal.min_rt60_s - t:.2f} s"
    else:
        verdict = "Meets"
    rows = [("Reverberation, 500 to 1000 Hz", f"{t:g} s ({method.capitalize()})",
             f"{goal.min_rt60_s:g} to {goal.max_rt60_s:g} s", verdict)]  # fmt: skip
    if nc_value is None:
        rows.append(("Background noise", "not given", f"NC {goal.nc_limit:g} or less", "Check"))
    else:
        ok = nc_value <= goal.nc_limit + EPS
        rows.append(("Background noise", f"NC {nc_value:g}", f"NC {goal.nc_limit:g} or less",
                     "Meets" if ok else f"Over by {nc_value - goal.nc_limit:g}"))  # fmt: skip
    value = sti(sabine, snr_db=snr_db)
    rows.append(("Speech transmission index", f"{value:.2f}, {sti_band(value)}",
                 f"speech {snr_db:g} dB over noise", "Estimate"))  # fmt: skip
    if gain_db is not None:
        pag, nag = gain_db
        potential, needed, short = (
            fmt(round(v, 1), "gain_db") for v in (pag, nag, max(0.0, nag - pag))
        )
        verdict = "Meets" if pag >= nag - EPS else f"Short by {short}"
        rows.append(("Gain before feedback", f"{potential} potential", f"{needed} needed", verdict))
    occupied = f", {people} seated" if people else ""
    results = Table(f"{room.name}: results{occupied}", [
        Column("Check", 44), Column("Design", 36), Column("Target", 38), Column("Result", 28),
    ], rows, size=3.2)  # fmt: skip

    gap = 10.0
    top = 12.0
    d = Drawing(title=f"{room.name}: acoustic summary", layers=chart.layers())
    d.add(Text(0, 6, f"{room.name}: acoustic summary", 5, anchor="start", layer="labels"))
    d.add(chart.group(0, top))
    d.add(*results.draw(chart.width_mm + gap, top))
    work = rt60_table(room, people=people)
    d.add(*work.draw(0, top + max(chart.height_mm, results.height()) + gap))
    return d.fit(6)
