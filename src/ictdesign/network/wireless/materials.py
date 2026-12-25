"""Building materials and walls for radio: a material's complex permittivity at a frequency, the
loss through a slab of it, and walls on a floor that a path between two points crosses.

The properties come from Recommendation ITU-R P.2040-4, section 3 (``data/rf_materials.toml``):
the real part of the relative permittivity is ``a·f^b`` and the conductivity ``c·f^d`` (f in
GHz), and the loss through a slab of thickness ``d`` is the single-layer method of section
2.2.2.2, which counts the reflections inside the slab as well as its absorption:

>>> m = material("concrete")
>>> m.permittivity(1000)
(5.24-0.8307j)
>>> m.slab_loss_db(1000, thickness_m=0.2), m.slab_loss_db(2000, thickness_m=0.2)
(7.79, 12.73)
>>> material("plasterboard").slab_loss_db(2400, thickness_m=0.0127)
1.09

Most rows start at 1 GHz, so P.2040 says nothing about concrete at 700 or 800 MHz. The library
won't extrapolate: a wall there needs a measured loss.

>>> material("concrete").slab_loss_db(770, thickness_m=0.2)
Traceback (most recent call last):
    ...
ictdesign.network.wireless.materials.MaterialError: ITU-R P.2040 gives Concrete from 1 to \
100 GHz, not at 770 MHz. Give the wall a measured loss_db instead.

An ``Element`` is a common building element at a typical US thickness, so an estimate can
name a 5/8 in gypsum board rather than a slab of plasterboard:

>>> element("gypsum-board-5-8").loss_db(2442), element("concrete-8").loss_db(2442)
(1.3, 14.95)

A ``Wall`` is a segment of a floor plan (in the plan's millimeters, as ``spaces.floor`` draws
it) of a material and thickness, or a measured loss. ``crossed()`` finds the walls between two
points and the angle each is crossed at:

>>> walls = [Wall((5000, 0), (5000, 10000), "plasterboard", 0.0254),
...          Wall((10000, 0), (10000, 10000), loss_db=12.0, name="core")]
>>> [(w.name or w.material, round(angle, 1))
...  for w, angle in crossed(walls, (0, 5000), (12000, 8000))]
[('plasterboard', 14.0), ('core', 14.0)]
>>> walls[1].loss_db_at(770)
12.0
"""

from __future__ import annotations

import cmath
import math
from collections.abc import Iterable
from dataclasses import dataclass
from functools import cache

from ...data import rows
from ...errors import ICTDesignError

__all__ = [
    "Element",
    "Material",
    "Wall",
    "element",
    "elements",
    "material",
    "materials",
    "crossed",
    "MaterialError",
]

Point = tuple[float, float]
_SPEED_OF_LIGHT_M_S = 299_792_458.0


class MaterialError(ICTDesignError):
    """A material that isn't known, or used where its values don't reach."""


def _round(x: float) -> float:
    return round(x, 2) + 0.0


@dataclass(frozen=True, slots=True)
class Material:
    """A material class of ITU-R P.2040 table 3."""

    slug: str
    name: str
    a: float
    b: float
    c: float
    d: float
    ghz: tuple[float, float]
    source: str

    def covers(self, mhz: float) -> bool:
        lo, hi = self.ghz
        return lo <= mhz / 1000 <= hi

    def _check(self, mhz: float) -> None:
        if not self.covers(mhz):
            lo, hi = self.ghz
            raise MaterialError(
                f"ITU-R P.2040 gives {self.name} from {lo:g} to {hi:g} GHz, not at {mhz:g} MHz. "
                "Give the wall a measured loss_db instead."
            )

    def permittivity(self, mhz: float) -> complex:
        """The complex relative permittivity ε' − jε'' at ``mhz``, with ε'' = 17.98·σ/f
        (P.2040 equations (57) to (59)); rounded to four places."""
        self._check(mhz)
        e = self._permittivity(mhz)
        return complex(round(e.real, 4), round(e.imag, 4))

    def _permittivity(self, mhz: float) -> complex:
        f = mhz / 1000
        real = self.a * f**self.b
        sigma = self.c * f**self.d
        return complex(real, -17.98 * sigma / f)

    def slab_loss_db(self, mhz: float, *, thickness_m: float, angle_deg: float = 0.0,
                     polarization: str = "te") -> float:  # fmt: skip
        """The loss through a slab ``thickness_m`` thick at ``mhz``, for a plane wave arriving
        ``angle_deg`` from the slab's normal (P.2040 equations (37) and (43b) to (44))."""
        self._check(mhz)
        if thickness_m <= 0:
            raise MaterialError("A slab's thickness must be positive.")
        if not 0 <= angle_deg < 90:
            raise MaterialError("The angle of incidence is from 0 (normal) to under 90 degrees.")
        if polarization not in ("te", "tm"):
            raise MaterialError("Polarization is 'te' or 'tm'.")
        return _round(_slab_loss_db(self._permittivity(mhz), mhz, thickness_m, angle_deg,
                                    polarization))  # fmt: skip


def _slab_loss_db(eps: complex, mhz: float, thickness_m: float, angle_deg: float,
                  polarization: str) -> float:  # fmt: skip
    theta = math.radians(angle_deg)
    cos, sin2 = math.cos(theta), math.sin(theta) ** 2
    root = cmath.sqrt(eps - sin2)
    if root.imag > 0:  # the decaying root
        root = -root
    if polarization == "te":
        r = (cos - root) / (cos + root)
    else:
        r = (eps * cos - root) / (eps * cos + root)
    wavelength_m = _SPEED_OF_LIGHT_M_S / (mhz * 1e6)
    q = 2 * math.pi * thickness_m / wavelength_m * root
    # |T| = |1 − R²| · |exp(−jq)| / |1 − R² exp(−j2q)|, in decibels without underflow
    decay_db = -20 * math.log10(math.e) * q.imag  # −20·log10|exp(−jq)|, q.imag < 0
    return (
        -20 * math.log10(abs(1 - r * r))
        + decay_db
        + 20 * math.log10(abs(1 - r * r * cmath.exp(-2j * q)))
    )


@cache
def _materials() -> dict[str, Material]:
    found = {}
    for row in rows("rf_materials", "material"):
        lo, hi = row["ghz"]
        found[row["slug"]] = Material(row["slug"], row["name"], float(row["a"]), float(row["b"]),
                                      float(row["c"]), float(row["d"]), (float(lo), float(hi)),
                                      row["source"])  # fmt: skip
    return found


def material(slug: str) -> Material:
    """A material of ``data/rf_materials.toml`` by slug.

    Parameters
    ----------
    slug
        The material's slug.

    Returns
    -------
    Material
        The material.
    """
    try:
        return _materials()[slug]
    except KeyError:
        known = ", ".join(_materials())
        raise MaterialError(f"No material {slug!r}; the library has {known}.") from None


def materials() -> list[Material]:
    """Every material, in the order of the data file."""
    return list(_materials().values())


@dataclass(frozen=True, slots=True)
class Element:
    """A common building element, one ``material`` at a typical nominal thickness
    (``data/rf_materials.toml`` ``[[element]]``): a 5/8 in gypsum board, an 8 in concrete wall.
    The thickness is a typical US size, not a P.2040 value; use a project's own, or a measured
    loss, in a design."""

    slug: str
    name: str
    material: str
    thickness_mm: float
    source: str

    @property
    def thickness_m(self) -> float:
        return self.thickness_mm / 1000

    def loss_db(self, mhz: float, *, angle_deg: float = 0.0) -> float:
        """The element's loss at ``mhz``, through its material's slab model.

        Parameters
        ----------
        mhz
            The frequency, MHz.
        angle_deg
            The angle of incidence from the element's normal.

        Returns
        -------
        float
            The loss, dB.

        Examples
        --------
        >>> element("gypsum-board-5-8").loss_db(2442)
        1.3
        """
        return material(self.material).slab_loss_db(mhz, thickness_m=self.thickness_m,
                                                    angle_deg=angle_deg)  # fmt: skip

    def wall(self, start: Point, end: Point, *, name: str = "") -> Wall:
        """A ``Wall`` of this element from ``start`` to ``end`` on the plan."""
        return Wall(start, end, self.material, self.thickness_m, name=name or self.name)


@cache
def _elements() -> dict[str, Element]:
    found = {}
    for row in rows("rf_materials", "element"):
        material(row["material"])
        found[row["slug"]] = Element(row["slug"], row["name"], row["material"],
                                     float(row["thickness_mm"]), row["source"])  # fmt: skip
    return found


def element(slug: str) -> Element:
    """A building element of ``data/rf_materials.toml`` by slug.

    Parameters
    ----------
    slug
        The element's slug.

    Returns
    -------
    Element
        The element.

    Examples
    --------
    >>> e = element("concrete-8")
    >>> e.material, e.thickness_mm, e.loss_db(5500)
    ('concrete', 203.0, 26.85)
    """
    try:
        return _elements()[slug]
    except KeyError:
        known = ", ".join(_elements())
        raise MaterialError(f"No element {slug!r}; the library has {known}.") from None


def elements() -> list[Element]:
    """Every building element, in the order of the data file."""
    return list(_elements().values())


@dataclass(frozen=True, slots=True)
class Wall:
    """A wall on a floor plan, from ``start`` to ``end`` (plan millimeters): a ``material`` (a
    slug) and ``thickness_m``, or a measured ``loss_db``, which wins over the material where
    both are given. A measured loss is the only way to give a wall's loss where P.2040 has no
    values."""

    start: Point
    end: Point
    material: str | None = None
    thickness_m: float | None = None
    loss_db: float | None = None
    name: str = ""

    def __post_init__(self):
        if self.start == self.end:
            raise MaterialError("A wall's ends must differ.")
        if self.loss_db is None:
            if self.material is None or self.thickness_m is None:
                raise MaterialError("A wall gives a material and thickness_m, or a loss_db.")
            material(self.material)
            if self.thickness_m <= 0:
                raise MaterialError("A wall's thickness must be positive.")
        elif self.loss_db < 0:
            raise MaterialError("A wall's loss cannot be negative.")

    def loss_db_at(self, mhz: float, angle_deg: float = 0.0) -> float:
        """The wall's loss at ``mhz``: its measured loss, or its material's slab loss, at
        normal incidence unless ``angle_deg`` is given."""
        if self.loss_db is not None:
            return self.loss_db
        assert self.material is not None and self.thickness_m is not None
        return material(self.material).slab_loss_db(mhz, thickness_m=self.thickness_m,
                                                    angle_deg=angle_deg)  # fmt: skip


def _cross(o: Point, a: Point, b: Point) -> float:
    return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])


def crossed(walls: Iterable[Wall], start: Point, end: Point) -> list[tuple[Wall, float]]:
    """The walls the straight path from ``start`` to ``end`` crosses, nearest first, each with
    the angle (degrees from the wall's normal) the path crosses it at. A path that only touches
    a wall's end, or runs along it, doesn't cross it.

    Parameters
    ----------
    walls
        The ``Wall`` objects on the plan.
    start
        The path's start, in plan mm.
    end
        The path's end, in plan mm.

    Returns
    -------
    list[tuple[Wall, float]]
        Each wall crossed and its angle, nearest first.
    """
    found = []
    dx, dy = end[0] - start[0], end[1] - start[1]
    for w in walls:
        d1, d2 = _cross(start, end, w.start), _cross(start, end, w.end)
        d3, d4 = _cross(w.start, w.end, start), _cross(w.start, w.end, end)
        if d1 * d2 < 0 and d3 * d4 < 0:
            t = d3 / (d3 - d4)  # along the path
            wx, wy = w.end[0] - w.start[0], w.end[1] - w.start[1]
            along = abs(dx * wx + dy * wy) / (math.hypot(dx, dy) * math.hypot(wx, wy))
            angle = 90 - math.degrees(math.acos(min(1.0, along)))
            found.append((t, w, angle))
    found.sort(key=lambda x: x[0])
    return [(w, angle) for _, w, angle in found]
