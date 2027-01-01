"""Antennas, from ``data/antennas.toml``, and their radiation patterns: a simple model for the
generic types, and a reader for a maker's pattern file in the MSI (Planet) format.

A pattern is two cuts, horizontal (azimuth) and vertical (elevation), each giving the
attenuation below the peak at every whole degree. The gain toward any direction adds the two
cuts, capped at the pattern's floor, and takes it from the peak gain, always in dBi:

>>> panel = antenna("wall-panel")
>>> panel.gain_dbi, panel.gain_toward_dbi(az_deg=0, el_deg=0)
(7.0, 7.0)
>>> panel.gain_toward_dbi(az_deg=35, el_deg=0), panel.gain_toward_dbi(az_deg=180, el_deg=0)
(4.0, -18.0)

A ceiling omni radiates the same all around, with its peak below the horizon:

>>> omni = antenna("ceiling-omni")
>>> omni.gain_toward_dbi(az_deg=0, el_deg=-40), omni.gain_toward_dbi(az_deg=123, el_deg=-40)
(3.0, 3.0)
>>> omni.gain_toward_dbi(az_deg=0, el_deg=0)
-0.92

A wideband antenna's gain can differ across its range. The public safety omni has less gain at
VHF than at 800 MHz:

>>> ps = antenna("ceiling-omni-ps")
>>> ps.peak_gain_dbi(155), ps.peak_gain_dbi(851)
(-4.0, 1.0)

For a point in a room, give its offset from the antenna and which way the antenna faces:

>>> round(panel.gain_at_dbi(dx_m=10, dy_m=0, dz_m=0, facing_deg=0), 2)
7.0
>>> round(panel.gain_at_dbi(dx_m=0, dy_m=10, dz_m=-2, facing_deg=90), 2)
6.58

A maker's pattern file gives the real cuts, sidelobes and nulls included. Its gain may be in dBd
(the MSI default) and is kept in dBi:

>>> text = write_msi(antenna("sector-panel"), frequency_mhz=850)
>>> read = read_msi(text)
>>> read.name, read.gain_dbi, read.pattern.attenuation_db(az_deg=30, el_deg=0)
('Sector panel, 65° (generic)', 15.0, 2.56)
"""

import math
import re
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

from ...data import rows
from ...errors import ICTDesignError
from .rf import DIPOLE_GAIN_DBI

__all__ = [
    "KINDS", "Pattern", "AntennaType", "antenna", "antennas", "parabolic_cut_db",
    "read_msi", "write_msi", "AntennaError",
]  # fmt: skip

KINDS = ("omni", "ceiling-omni", "panel", "sector", "yagi", "dipole", "user")
_OMNI_KINDS = ("omni", "ceiling-omni", "dipole")


class AntennaError(ICTDesignError):
    """An unknown antenna, a pattern that doesn't make sense, or a pattern file that doesn't
    parse."""


def _round(x: float) -> float:
    return round(x, 2) + 0.0


def parabolic_cut_db(angle_deg: float, *, beamwidth_deg: float, floor_db: float) -> float:
    """The attenuation of a parabolic main lobe ``angle_deg`` off its peak:
    min(12·(θ/θ3dB)², floor), 3 dB at half the beamwidth (3GPP TR 38.901 table 7.3-1).

    Parameters
    ----------
    angle_deg
        The angle off the peak.
    beamwidth_deg
        The 3 dB beamwidth.
    floor_db
        The most attenuation the lobe reaches.

    Returns
    -------
    float
        The attenuation, in dB.

    Raises
    ------
    AntennaError
        If the beamwidth or the floor is not above 0.

    Examples
    --------
    >>> parabolic_cut_db(32.5, beamwidth_deg=65, floor_db=30)
    3.0
    """
    if beamwidth_deg <= 0 or floor_db <= 0:
        raise AntennaError("A beamwidth and a pattern floor must be above 0.")
    a = (angle_deg + 180) % 360 - 180
    return min(12 * (a / beamwidth_deg) ** 2, floor_db)


def _interp(cut: tuple[float, ...], angle_deg: float) -> float:
    a = angle_deg % 360
    i = math.floor(a)
    t = a - i
    return cut[i % 360] * (1 - t) + cut[(i + 1) % 360] * t


@dataclass(frozen=True, slots=True)
class Pattern:
    """Two cuts of attenuation below the peak, in dB at 0° to 359°: ``horizontal`` clockwise
    from the boresight seen from above, ``vertical`` downward from the boresight on the
    horizon (90° is straight down), as MSI files give them. ``floor_db`` caps their sum."""

    horizontal: tuple[float, ...]
    vertical: tuple[float, ...]
    floor_db: float = 40.0

    def __post_init__(self):
        for name, cut in (("horizontal", self.horizontal), ("vertical", self.vertical)):
            if len(cut) != 360:
                raise AntennaError(f"A {name} cut gives 360 values, one per degree.")
            if min(cut) < 0:
                raise AntennaError(f"A {name} cut gives attenuation below the peak, 0 or more.")

    def attenuation_db(self, *, az_deg: float, el_deg: float) -> float:
        """The attenuation toward ``az_deg`` (clockwise from the boresight, seen from above)
        and ``el_deg`` (up from the horizon; negative is below it)."""
        total = _interp(self.horizontal, az_deg) + _interp(self.vertical, -el_deg)
        return _round(min(total, self.floor_db))


@dataclass(frozen=True, slots=True)
class AntennaType:
    """An antenna type: its peak gain in dBi, the band it covers and its pattern, either built
    from its beamwidths or read from a pattern file."""

    slug: str
    name: str
    kind: str
    gain_dbi: float
    mhz: tuple[float, float]
    source: str
    v_beamwidth_deg: float = 0.0
    h_beamwidth_deg: float | None = None
    downtilt_deg: float = 0.0
    front_to_back_db: float = 25.0
    band_gains: tuple[tuple[float, float, float], ...] = ()
    needs_validation: bool = False
    measured: Pattern | None = field(default=None, compare=False, repr=False)

    def __post_init__(self):
        if self.kind not in KINDS:
            raise AntennaError(f"{self.slug}: kind must be one of {', '.join(KINDS)}.")
        lo, hi = self.mhz
        if not 0 < lo < hi:
            raise AntennaError(f"{self.slug}: mhz must run from low to high, above 0.")
        for blo, bhi, gain in self.band_gains:
            if not lo <= blo < bhi <= hi or gain > self.gain_dbi:
                raise AntennaError(f"{self.slug}: band gains fall inside its mhz, none above "
                                   "gain_dbi (its peak).")  # fmt: skip
        if self.measured is None:
            if self.v_beamwidth_deg <= 0 or self.front_to_back_db <= 0:
                raise AntennaError(f"{self.slug}: give v_beamwidth_deg and front_to_back_db.")
            directional = self.kind not in _OMNI_KINDS
            if directional != (self.h_beamwidth_deg is not None):
                raise AntennaError(f"{self.slug}: a directional antenna gives h_beamwidth_deg "
                                   "and an omni doesn't.")  # fmt: skip

    def peak_gain_dbi(self, mhz: float | None = None) -> float:
        """The peak gain at ``mhz``: from ``band_gains`` where the type gives them, otherwise
        (or with no frequency) ``gain_dbi``. Outside every band gain's range it refuses."""
        if mhz is None or not self.band_gains:
            return self.gain_dbi
        for lo, hi, gain in self.band_gains:
            if lo <= mhz <= hi:
                return gain
        raise AntennaError(f"{self.name} has no gain at {mhz:g} MHz.")

    @property
    def gain_dbd(self) -> float:
        """The peak gain over a half-wave dipole."""
        return _round(self.gain_dbi - DIPOLE_GAIN_DBI)

    @property
    def is_omni(self) -> bool:
        return self.kind in _OMNI_KINDS

    @property
    def pattern(self) -> Pattern:
        """The measured pattern, or one built from the beamwidths."""
        if self.measured is not None:
            return self.measured
        return _model(self.h_beamwidth_deg, self.v_beamwidth_deg, self.downtilt_deg,
                      self.front_to_back_db)  # fmt: skip

    def gain_toward_dbi(self, *, az_deg: float, el_deg: float, mhz: float | None = None,
                        mechanical_tilt_deg: float = 0.0) -> float:  # fmt: skip
        """The gain toward ``az_deg`` off the boresight and ``el_deg`` above the horizon, at
        ``mhz`` where the type's gain varies with frequency. ``mechanical_tilt_deg`` tips the
        antenna down by that much; electrical tilt is already in the pattern (a pattern file
        includes it), so it is never added again."""
        att = self.pattern.attenuation_db(az_deg=az_deg, el_deg=el_deg + mechanical_tilt_deg)
        return _round(self.peak_gain_dbi(mhz) - att)

    def gain_at_dbi(self, *, dx_m: float, dy_m: float, dz_m: float, facing_deg: float = 0.0,
                    mhz: float | None = None,
                    mechanical_tilt_deg: float = 0.0) -> float:  # fmt: skip
        """The gain toward a point ``dx_m`` east, ``dy_m`` north and ``dz_m`` above the
        antenna, when it faces ``facing_deg`` (counterclockwise from east, as plan angles
        run)."""
        horizontal_m = math.hypot(dx_m, dy_m)
        if horizontal_m == 0 and dz_m == 0:
            raise AntennaError("The point is at the antenna.")
        el = math.degrees(math.atan2(dz_m, horizontal_m))
        bearing = math.degrees(math.atan2(dy_m, dx_m)) if horizontal_m else facing_deg
        az = facing_deg - bearing  # plan angles run counterclockwise; the pattern's clockwise
        return self.gain_toward_dbi(az_deg=az, el_deg=el, mhz=mhz,
                                    mechanical_tilt_deg=mechanical_tilt_deg)  # fmt: skip

    def covers(self, mhz: float) -> bool:
        lo, hi = self.mhz
        return lo <= mhz <= hi


@cache
def _model(h_bw: float | None, v_bw: float, tilt: float, floor: float) -> Pattern:
    h = tuple(
        0.0 if h_bw is None else _round(parabolic_cut_db(a, beamwidth_deg=h_bw, floor_db=floor))
        for a in range(360)
    )
    v = tuple(
        _round(parabolic_cut_db(a - tilt, beamwidth_deg=v_bw, floor_db=floor)) for a in range(360)
    )
    return Pattern(h, v, floor)


@cache
def _antennas() -> dict[str, AntennaType]:
    out = {}
    for row in rows("antennas", "antenna"):
        r = dict(row)
        r["mhz"] = tuple(float(x) for x in r["mhz"])
        r["band_gains"] = tuple((float(g["mhz"][0]), float(g["mhz"][1]), float(g["gain_dbi"]))
                                for g in r.get("band_gains", ()))  # fmt: skip
        a = AntennaType(**r)
        out[a.slug] = a
    return out


def antennas(kind: str | None = None) -> tuple[AntennaType, ...]:
    """Every generic antenna type, or those of one ``kind``.

    Parameters
    ----------
    kind
        An antenna kind; every kind by default.

    Returns
    -------
    tuple[AntennaType, ...]
        The antenna types.
    """
    if kind is not None and kind not in KINDS:
        raise AntennaError(f"No kind {kind!r}; use one of {', '.join(KINDS)}.")
    return tuple(a for a in _antennas().values() if kind in (None, a.kind))


def antenna(name: str) -> AntennaType:
    """A generic antenna type by slug or name.

    Parameters
    ----------
    name
        The type's slug or name.

    Returns
    -------
    AntennaType
        The antenna type.
    """
    key = name.strip().lower()
    for a in _antennas().values():
        if key in (a.slug, a.name.lower()):
            return a
    raise AntennaError(f"No antenna {name!r}. Known: {', '.join(_antennas())}.")


# --- MSI (Planet) pattern files ---------------------------------------------------------------


def _gain_dbi(value: str) -> float:
    m = re.fullmatch(r"\s*(-?[\d.]+)\s*(dBi|dBd)?\s*", value, re.I)
    if not m:
        raise AntennaError(f"An MSI GAIN line gives a number and dBi or dBd, not {value!r}.")
    gain = float(m.group(1))
    unit = (m.group(2) or "dBd").lower()  # Planet's default unit is dBd
    return _round(gain + DIPOLE_GAIN_DBI if unit == "dbd" else gain)


def _cut(lines: list[str], start: int, count: int, name: str) -> tuple[list[float], int]:
    values: dict[int, float] = {}
    for line in lines[start : start + count]:
        parts = line.split()
        if len(parts) < 2:
            raise AntennaError(f"An MSI {name} line gives an angle and a loss, not {line!r}.")
        values[round(float(parts[0])) % 360] = float(parts[1])
    if len(values) != count:
        raise AntennaError(f"The {name} cut repeats an angle.")
    if count == 360:
        return [values[a] for a in range(360)], start + count
    # Fewer points: interpolate between the angles given.
    known = sorted(values)
    out = []
    for a in range(360):
        lower = max((k for k in known if k <= a), default=known[-1])
        upper = min((k for k in known if k >= a), default=known[0])
        span = (upper - lower) % 360 or 360
        t = ((a - lower) % 360) / span if lower != upper else 0.0
        out.append(values[lower] * (1 - t) + values[upper] * t)
    return out, start + count


def read_msi(source: str | Path, *, mhz: tuple[float, float] | None = None,
             horizontal: str = "clockwise") -> AntennaType:  # fmt: skip
    """An antenna type from a pattern file in the MSI (Planet) format, as text or a path. Its
    ``GAIN`` is read as dBd unless the line says dBi, and kept in dBi. The band defaults to
    ±5 % around its ``FREQUENCY``; give ``mhz`` to set it. The file is yours: the library
    holds no maker's patterns.

    The vertical cut runs downward from the horizon (90° straight down). Tools and makers
    differ on which way the horizontal cut runs, ``clockwise`` (the default) or
    ``counterclockwise`` seen from above; a symmetric pattern hides the difference, so check
    the first file of a maker against a known asymmetric lobe. The file's electrical tilt is
    already in its vertical cut: only mechanical tilt is added when the antenna is placed.

    Parameters
    ----------
    source
        The pattern file's text, or its path.
    mhz
        The band, ``(low, high)`` in MHz; ±5 % around its frequency by default.
    horizontal
        The way the horizontal cut runs seen from above, ``clockwise`` or ``counterclockwise``.

    Returns
    -------
    AntennaType
        The antenna type.
    """
    if horizontal not in ("clockwise", "counterclockwise"):
        raise AntennaError("horizontal is clockwise or counterclockwise.")
    text = (
        source.read_text(encoding="utf-8", errors="replace") if isinstance(source, Path) else source
    )
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    header: dict[str, str] = {}
    cuts: dict[str, list[float]] = {}
    i = 0
    while i < len(lines):
        word, _, rest = lines[i].partition(" ")
        key = word.upper()
        if key in ("HORIZONTAL", "VERTICAL"):
            count = int(rest.split()[0]) if rest.strip() else 360
            cuts[key], i = _cut(lines, i + 1, count, key.lower())
            continue
        header.setdefault(key, rest.strip())
        i += 1
    if set(cuts) != {"HORIZONTAL", "VERTICAL"}:
        raise AntennaError("An MSI file gives a HORIZONTAL and a VERTICAL cut.")
    if "GAIN" not in header:
        raise AntennaError("An MSI file gives the antenna's GAIN.")
    freq = float(header.get("FREQUENCY", "0").split()[0] or 0)
    if mhz is None:
        if freq <= 0:
            raise AntennaError("The file gives no FREQUENCY; give mhz.")
        mhz = (round(freq * 0.95, 1), round(freq * 1.05, 1))
    name = header.get("NAME", "MSI antenna") or "MSI antenna"
    h = cuts["HORIZONTAL"]
    if horizontal == "counterclockwise":
        h = [h[-a % 360] for a in range(360)]
    pattern = Pattern(tuple(h), tuple(cuts["VERTICAL"]),
                      max(max(cuts["HORIZONTAL"]), max(cuts["VERTICAL"])))  # fmt: skip
    return AntennaType(
        slug=re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-") or "msi",
        name=name, kind="user", gain_dbi=_gain_dbi(header["GAIN"]), mhz=mhz,
        source=f"MSI pattern file ({header.get('MAKE', 'maker not given')})", measured=pattern,
    )  # fmt: skip


def write_msi(ant: AntennaType, *, frequency_mhz: float) -> str:
    """An antenna's pattern as an MSI (Planet) file, its gain in dBi.

    Parameters
    ----------
    ant
        The antenna type.
    frequency_mhz
        The frequency to write in the file.

    Returns
    -------
    str
        The file's text.
    """
    p = ant.pattern
    out = [f"NAME {ant.name}", "MAKE ictdesign.dev", f"FREQUENCY {frequency_mhz:g}",
           f"GAIN {ant.gain_dbi:g} dBi", "UPRIGHT ELECTRICAL", f"COMMENT {ant.source}",
           "HORIZONTAL 360"]  # fmt: skip
    out += [f"{a} {p.horizontal[a]:g}" for a in range(360)]
    out.append("VERTICAL 360")
    out += [f"{a} {p.vertical[a]:g}" for a in range(360)]
    return "\n".join(out) + "\n"
