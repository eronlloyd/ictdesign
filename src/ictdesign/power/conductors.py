"""Conductors: sizes, materials and DC resistance, and the voltage a run drops. The one place
the library keeps conductor data (``data/conductors.toml``): PoE, bonding and hybrid cable
assemblies read it too (#324).

**Sizes.** A size is AWG (``"24 AWG"``, ``"4/0 AWG"``), kcmil (``"250 kcmil"``) or metric
(``"1.5 mm²"``), with its area in mm² and kcmil. ``size()`` reads any of the ways drawings
write one:

>>> size("#4/0").text, size("0000").text, size("250 MCM").text, size(1.5).text
('4/0 AWG', '4/0 AWG', '250 kcmil', '1.5 mm²')
>>> round(size("6 AWG").area_kcmil, 2), round(size("2.5 mm2").area_mm2, 2)
(26.25, 2.5)

**Conductors.** A conductor is a size in a material (copper, tinned copper, aluminum,
copper-clad aluminum or copper-clad steel), solid, stranded or flexible. Its text names the
stranding only when it isn't the size's usual one, and its slug is stable, for records that
store it:

>>> c = conductor("16 AWG Cu")
>>> c.text, c.slug, c.material_code, c.stranding
('16 AWG Cu', '16awg-cu-solid', 'CU', 'solid')
>>> conductor("16awg-cu-stranded").text, conductor("2.5 mm² TC flexible").slug
('16 AWG Cu stranded', '2-5mm2-tc-flexible')

**Resistance.** An AWG or kcmil conductor's resistance is worked out from its area and its
material's resistivity, plus 2 % for concentric stranding; a metric one's is IEC 60228's
maximum for its class. Both rise with temperature by the material's coefficient:

>>> c.ohm_per_km_20c, round(resistance_ohm(c, 100, temperature_c=60), 4)
(13.174, 1.5245)
>>> conductor("6 mm² Cu").ohm_per_km_20c, conductor("6 mm² Cu").basis
(3.08, 'maximum')

**Voltage drop.** A run's loop is out and back. ``voltage_drop_v`` gives what it drops at a
current, and ``size_for_drop`` the smallest conductor that holds a drop:

>>> feed = conductor("6 AWG Cu")
>>> round(loop_ohm(feed, 30), 4), voltage_drop_v(feed, 25, 30)
(0.0793, 1.98)
>>> size_for_drop(25, 30, max_drop_v=1.0).text, size_for_drop(25, 30, 1.0, system="metric").text
('3 AWG Cu', '35 mm² Cu')

Copper's resistivity is the International Annealed Copper Standard's, as NBS Handbook 100 uses
it, so the AWG resistances agree with that handbook's tables to their four figures. The tinned
copper, aluminum, clad and metric values come from published summaries of their ASTM and IEC
standards, and are marked to be checked against the standards (needs validation).
"""

import math
import re
from dataclasses import dataclass
from functools import cache

from .._compat import keywords
from ..data import rows
from ..errors import ICTDesignError
from ..precision import within

__all__ = ["ConductorError", "COPPER_ALPHA_PER_C", "STRANDINGS", "Material", "Size",
           "Conductor", "materials", "material", "sizes", "size", "conductor", "parse",
           "resistance_ohm", "loop_ohm", "voltage_drop_v", "size_for_drop"]  # fmt: skip

COPPER_ALPHA_PER_C = 0.00393  # resistance temperature coefficient of annealed copper at 20 °C
STRANDINGS = ("solid", "stranded", "flexible")
_STRANDING_INCREMENT = 1.02  # concentric stranding: reproduces ASTM B8's Table 3 (10 AWG, 1.02)
SYSTEMS = ("awg", "kcmil", "metric")


class ConductorError(ICTDesignError):
    """An unknown size, material or stranding, or a value a conductor can't take."""


@dataclass(frozen=True, slots=True)
class Material:
    """A conductor material: its codes, its resistivity at 20 °C and its temperature
    coefficient (``None`` where no coefficient is published)."""

    slug: str
    name: str
    code: str  # for part numbers: CU, TC, AL, CCA, CCS
    symbol: str  # for text: Cu, TC, Al, CCA, CCS
    resistivity_ohm_mm2_per_m: float | None
    alpha_per_c: float | None
    density_g_per_cm3: float | None
    band_mm: tuple[float, ...]
    mass_resistivity_ohm_g_per_m2: tuple[float, ...]
    source: str

    def resistivity_at(self, diameter_mm: float) -> float:
        """The resistivity of a wire of ``diameter_mm``, in ohm mm²/m at 20 °C: one value, or
        for tinned copper the band the diameter falls in."""
        if self.resistivity_ohm_mm2_per_m is not None:
            return self.resistivity_ohm_mm2_per_m
        assert self.density_g_per_cm3 is not None  # a banded row has a density (the data test)
        for lowest, mass in zip(self.band_mm, self.mass_resistivity_ohm_g_per_m2, strict=True):
            if diameter_mm >= lowest:
                return mass / self.density_g_per_cm3
        raise ConductorError(f"No {self.name} resistivity for a {diameter_mm:g} mm wire.")


@dataclass(frozen=True, slots=True)
class Size:
    """A conductor size as drawings write it, with its area and its usual stranding."""

    slug: str
    text: str
    system: str  # awg, kcmil or metric
    area_mm2: float
    area_kcmil: float
    stranding: str  # the usual stranding of the size
    gauge: str | None  # "24", "4/0" for an AWG size
    diameter_mm: float | None  # solid, for an AWG size
    max_ohm_per_km: dict[str, float]  # IEC 60228 maxima for a metric size, by material-stranding
    source: str


@dataclass(frozen=True, slots=True)
class Conductor:
    """A conductor: a size in a material, solid, stranded or flexible."""

    size: Size
    material: Material
    stranding: str

    @property
    def slug(self) -> str:
        """``"16awg-cu-stranded"``: stable, for records that store a conductor."""
        return f"{self.size.slug}-{self.material.slug}-{self.stranding}"

    @property
    def text(self) -> str:
        """``"16 AWG Cu"``, naming the stranding only when it isn't the size's usual one."""
        out = f"{self.size.text} {self.material.symbol}"
        return out if self.stranding == self.size.stranding else f"{out} {self.stranding}"

    @property
    def material_code(self) -> str:
        return self.material.code

    @property
    def area_mm2(self) -> float:
        return self.size.area_mm2

    @property
    def basis(self) -> str:
        """``"maximum"`` when the resistance is a standard's maximum, else ``"computed"``."""
        return "maximum" if self._table_key() in self.size.max_ohm_per_km else "computed"

    def _table_key(self) -> str:
        return f"{self.material.slug}-{self.stranding}"

    @property
    def ohm_per_km_20c(self) -> float:
        """DC resistance of one conductor at 20 °C, in ohms per km."""
        table = self.size.max_ohm_per_km.get(self._table_key())
        if table is not None:
            return table
        if self.stranding == "flexible":
            raise ConductorError(f"No flexible resistance for {self.size.text} {self.material.name}"
                                 " yet (only metric copper sizes have one).")  # fmt: skip
        m = self.material
        if m.resistivity_ohm_mm2_per_m is None and self.stranding != "solid":
            raise ConductorError(
                f"{m.name.capitalize()}'s resistivity depends on the strand diameter; give "
                f"{self.size.text} solid or the maker's value."
            )
        diameter = self.size.diameter_mm or math.sqrt(4 * self.size.area_mm2 / math.pi)
        r = m.resistivity_at(diameter) / self.size.area_mm2 * 1000
        if self.stranding == "stranded":
            r *= _STRANDING_INCREMENT
        return round(r, 4 - math.floor(math.log10(r)))

    @property
    def source(self) -> str:
        return f"{self.size.source}. {self.material.source}"


@cache
def _materials() -> dict[str, Material]:
    out = {}
    for r in rows("conductors", "material"):
        out[r["slug"]] = Material(
            r["slug"], r["name"], r["code"], r["symbol"], r.get("resistivity_ohm_mm2_per_m"),
            r.get("alpha_per_c"), r.get("density_g_per_cm3"), tuple(r.get("band_mm", ())),
            tuple(r.get("mass_resistivity_ohm_g_per_m2", ())), r["source"],
        )  # fmt: skip
    return out


@cache
def _sizes() -> dict[str, Size]:
    out = {}
    for r in rows("conductors", "size"):
        out[r["slug"]] = Size(
            r["slug"], r["text"], r["system"], r["area_mm2"], r["area_kcmil"], r["stranding"],
            r.get("gauge"), r.get("diameter_mm"), dict(r.get("max_ohm_per_km", {})),
            r["source"],
        )  # fmt: skip
    return out


def materials() -> list[Material]:
    """Every material in the data."""
    return list(_materials().values())


def material(name: str | Material) -> Material:
    """A material by slug, code, symbol or name: ``"cu"``, ``"CU"``, ``"Cu"``, ``"copper"``.

    Parameters
    ----------
    name
        The material's slug, code, symbol or name, or a material.

    Returns
    -------
    Material
        The material.

    Raises
    ------
    ConductorError
        No material has that name.
    """
    if isinstance(name, Material):
        return name
    key = name.strip().lower()
    for m in _materials().values():
        if key in (m.slug, m.code.lower(), m.symbol.lower(), m.name):
            return m
    codes = ", ".join(m.code for m in _materials().values())
    raise ConductorError(f"“{name}” is not a conductor material (use {codes}).")


def sizes(system: str | None = None) -> list[Size]:
    """Every size, thinnest first, or only those of ``system`` (awg, kcmil or metric).

    Parameters
    ----------
    system
        ``awg``, ``kcmil`` or ``metric``; every one by default.

    Returns
    -------
    list[Size]
        The sizes, thinnest first.

    Raises
    ------
    ConductorError
        The system is not one of those.
    """
    if system is not None and system not in SYSTEMS:
        raise ConductorError(f"“{system}” is not a size system (use {', '.join(SYSTEMS)}).")
    found = [s for s in _sizes().values() if system is None or s.system == system]
    return sorted(found, key=lambda s: s.area_mm2)


_AUGHT = {"0": "1/0", "00": "2/0", "000": "3/0", "0000": "4/0"}


def _size_key(text: str) -> str | None:
    """The slug a size's text names, or None."""
    t = text.strip().lower().replace("²", "2").replace(" ", "").lstrip("#")
    if t in _sizes():
        return t
    if m := re.fullmatch(r"(\d+(?:[.,]\d+)?)mm2?", t):
        return f"{float(m[1].replace(',', '.')):g}".replace(".", "-") + "mm2"
    if m := re.fullmatch(r"(\d+)(?:kcmil|mcm)", t):
        return f"{m[1]}kcmil"
    if m := re.fullmatch(r"(\d+(?:/0)?)(?:awg|ga)?", t):
        g = _AUGHT.get(m[1], m[1])
        return g.replace("/", "-") + "awg"
    return None


def size(spec: str | float | Size) -> Size:
    """A size from how drawings write it: ``"24 AWG"``, ``"#4/0"``, ``"0000"``, ``"250 kcmil"``,
    ``"250 MCM"``, ``"1.5 mm²"``, ``"1,5 mm2"``, a slug, or a number of mm².

    Parameters
    ----------
    spec
        The size as text, a slug, an area in mm², or a size.

    Returns
    -------
    Size
        The size.

    Raises
    ------
    ConductorError
        The text is not a size.
    """
    if isinstance(spec, Size):
        return spec
    if isinstance(spec, int | float) and not isinstance(spec, bool):
        spec = f"{spec:g} mm2"
    key = _size_key(str(spec))
    if key is None or key not in _sizes():
        raise ConductorError(f"“{spec}” is not a conductor size (AWG 40 to 4/0, 250 to 1000 "
                             "kcmil, or 0.5 to 300 mm²).")  # fmt: skip
    return _sizes()[key]


@keywords("stranding")
def conductor(spec: str | Size | float, material_name: str | Material | None = None,
              *, stranding: str | None = None) -> Conductor:  # fmt: skip
    """A conductor from a slug (``"16awg-cu-stranded"``), its text (``"16 AWG Cu"``,
    ``"2.5 mm² TC flexible"``) or a size, with the material (copper by default) and stranding
    (the size's usual one by default) given in the text or as arguments.

    Parameters
    ----------
    spec
        A slug, the conductor's text, or a size.
    material_name
        The material; from the text, else copper.
    stranding
        The stranding; from the text, else the size's usual one.

    Returns
    -------
    Conductor
        The conductor.
    """
    if isinstance(spec, str):
        key = spec.strip().lower()
        m = re.fullmatch(r"(.+)-([a-z]+)-(solid|stranded|flexible)", key)
        if m and m[1] in _sizes() and m[2] in _materials():
            return conductor(_sizes()[m[1]], m[2], stranding=m[3])
        words = spec.split()
        if words and words[-1].lower() in STRANDINGS:
            stranding = stranding or words.pop().lower()
        if len(words) > 1:
            try:
                found = material(words[-1])
            except ConductorError:
                found = None
            if found is not None:
                words.pop()
                material_name = material_name or found
        spec = " ".join(words)
    s = size(spec)
    if stranding is not None and stranding not in STRANDINGS:
        raise ConductorError(f"“{stranding}” is not a stranding (use {', '.join(STRANDINGS)}).")
    return Conductor(s, material(material_name or "cu"), stranding or s.stranding)


def parse(text: str) -> Conductor:
    """A conductor from its text, as ``Conductor.text`` writes it: ``conductor(text)``.

    Parameters
    ----------
    text
        The conductor's text.

    Returns
    -------
    Conductor
        The conductor.
    """
    return conductor(text)


@keywords("temperature_c")
def resistance_ohm(c: Conductor, length_m: float, *, temperature_c: float = 20.0) -> float:
    """The DC resistance of one conductor ``length_m`` long at ``temperature_c``.

    Parameters
    ----------
    c
        The conductor.
    length_m
        Its length.
    temperature_c
        Its temperature.

    Returns
    -------
    float
        The resistance, in ohms.
    """
    if length_m < 0:
        raise ConductorError("A length cannot be negative.")
    r = c.ohm_per_km_20c * length_m / 1000
    if temperature_c == 20:
        return r
    alpha = c.material.alpha_per_c
    if alpha is None:
        raise ConductorError(f"No temperature coefficient for {c.material.name}: work it out "
                             "at 20 °C, or use the maker's figure.")  # fmt: skip
    return r * (1 + alpha * (temperature_c - 20))


@keywords("temperature_c", "sets")
def loop_ohm(c: Conductor, length_m: float, *, temperature_c: float = 20.0, sets: int = 1) -> float:
    """The loop resistance of a run ``length_m`` long, out and back, with ``sets`` conductors
    in parallel each way.

    Parameters
    ----------
    c
        The conductor.
    length_m
        The run's length, one way.
    temperature_c
        The conductors' temperature.
    sets
        The conductors in parallel each way.

    Returns
    -------
    float
        The loop resistance, in ohms.
    """
    if sets < 1:
        raise ConductorError("A run has at least one conductor each way.")
    return 2 * resistance_ohm(c, length_m, temperature_c=temperature_c) / sets


@keywords("temperature_c", "sets")
def voltage_drop_v(c: Conductor, current_a: float, length_m: float,
                   *, temperature_c: float = 20.0, sets: int = 1) -> float:  # fmt: skip
    """The voltage a DC run drops carrying ``current_a``, out and back.

    Parameters
    ----------
    c
        The conductor.
    current_a
        The current.
    length_m
        The run's length, one way.
    temperature_c
        The conductors' temperature.
    sets
        The conductors in parallel each way.

    Returns
    -------
    float
        The drop, in volts.
    """
    if current_a < 0:
        raise ConductorError("A current cannot be negative.")
    return round(current_a * loop_ohm(c, length_m, temperature_c=temperature_c, sets=sets), 2)


@keywords("material_name", "stranding", "temperature_c", "system")
def size_for_drop(current_a: float, length_m: float, max_drop_v: float,
                  *, material_name: str | Material = "cu", stranding: str | None = None,
                  temperature_c: float = 20.0, system: str = "awg") -> Conductor:  # fmt: skip
    """The thinnest conductor of ``system`` (awg, kcmil or metric) whose run drops no more than
    ``max_drop_v`` at ``current_a``.

    Parameters
    ----------
    current_a
        The current.
    length_m
        The run's length, one way.
    max_drop_v
        The most it may drop.
    material_name
        The material.
    stranding
        The stranding; each size's usual one by default.
    temperature_c
        The conductors' temperature.
    system
        ``awg``, ``kcmil`` or ``metric``.

    Returns
    -------
    Conductor
        The conductor.

    Raises
    ------
    ConductorError
        No size of the system is thick enough.
    """
    if max_drop_v <= 0:
        raise ConductorError("A drop limit must be more than 0 V.")
    for s in sizes(system):
        c = conductor(s, material_name, stranding=stranding)
        try:
            drop = current_a * loop_ohm(c, length_m, temperature_c=temperature_c)
        except ConductorError:
            continue  # no resistance for this size in this material and stranding
        if within(drop, max_drop_v):
            return c
    raise ConductorError(
        f"No {system} conductor holds {current_a:g} A over {length_m:g} m within "
        f"{max_drop_v:g} V; use parallel sets or a higher voltage."
    )
