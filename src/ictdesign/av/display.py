"""Displays for A/V rooms: image size by the AVIXA DISCAS methods (V202.01), viewing angles,
mounting height, projector throw and image contrast (ANSI/AVIXA V201.01).

DISCAS sizes an image from its farthest viewer. For basic decision making (BDM: reading a
slide, following a presentation) the farthest viewer may sit 200 element heights away, where
the element height is the smallest detail to read as a percentage of the image height. For
analytical decision making (ADM: inspecting every detail of the image) one pixel must subtend
no less than one arcminute at the farthest viewer, 3438 pixels to the radian:

>>> farthest_viewer_mm(1245, element_height_pct=3)  # a 100 in 16:9 image, 3 % text
7470.0
>>> image_height_mm(7470, element_height_pct=3)
1245.0
>>> farthest_viewer_mm(1245, method="adm", vertical_px=2160)  # 4K rows
1981.6

An ``Image`` is sized by its height, width or diagonal and its aspect ratio, and ``panel``
finds the smallest generic flat panel at least that tall:

>>> img = Image.from_diagonal(diagonal_in=86)
>>> img.width_mm, img.height_mm
(1903.9, 1070.9)
>>> panel(1000).diagonal_in, panel(1400)
(86.0, None)

A ``Display`` sits on a wall of a room (the front wall unless it says otherwise), centered or
at an offset along it, with the bottom of its image ``bottom_mm`` above the floor. ``check``
measures it against a seating plan: the farthest seat beyond the DISCAS distance, seats
outside the horizontal viewing area (60 degrees from the perpendicular at each image edge),
and seats that look up more than 30 degrees to the top of the image:

>>> from ictdesign.av.rooms import Room
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> room = Room("Conference 2.104", rect(0, 0, 6000, 8000), type="conference", seats=14)
>>> plan = arrange(room)
>>> tv = Display("TV", Image.from_diagonal(diagonal_in=65))
>>> [str(p) for p in check(plan, tv)]  # doctest: +NORMALIZE_WHITESPACE
['error (image-size): Conference 2.104: seat E1 is 6.88 m from TV; an image 809.4 mm high
 at 3 % element height reaches 4.86 m (basic decision making). Use an image at least
 1147 mm high.']
>>> check(plan, Display("TV", Image.from_diagonal(diagonal_in=98)))
[]

A projected image needs a throw (the throw ratio times the image width) and enough light over
the room's ambient light for its category's contrast:

>>> throw_distance_mm(2214, throw_ratio=1.5)
3321.0
>>> round(projected_contrast(6000, Image.from_diagonal(diagonal_in=100), gain=1.0,
...                          ambient_lux=150, native_contrast=2000), 1)
15.4
>>> check_contrast("Projector 1", 15.4, "adm")[0].message
'Projector 1: 15.4:1 contrast, below the 50:1 analytical decision making needs.'

Every value from a standard is pending validation (#411).
"""

from __future__ import annotations

from dataclasses import dataclass, fields
from functools import cache
from math import atan, degrees, hypot, pi, sqrt
from typing import Literal

from .. import data
from ..errors import ICTDesignError
from ..geometry.plan import Point
from ..precision import COINCIDENT_MM, at_least, fmt, within
from ..units import MM_PER_IN
from .problems import Problem
from .seating import SeatingPlan, _Frame

__all__ = [
    "ADM_PIXELS_PER_RADIAN",
    "BDM_ACUITY",
    "Aspect",
    "Category",
    "Display",
    "DisplayError",
    "Image",
    "Viewing",
    "aspect",
    "aspects",
    "categories",
    "category",
    "center",
    "check",
    "check_contrast",
    "contrast_ratio",
    "farthest_viewer_mm",
    "image_height_mm",
    "luminance_nits",
    "panel",
    "panels",
    "projected_contrast",
    "throw_distance_mm",
    "throw_ratio",
    "viewing",
]

BDM_ACUITY = 200  # element heights to the farthest viewer (V202.01, BDM)
ADM_PIXELS_PER_RADIAN = 3438  # one arcminute per pixel (V202.01, ADM): 180 * 60 / pi
_DISPLAY_KINDS = ("flat-panel", "projection", "led-wall")


class DisplayError(ICTDesignError):
    """A display, image or category the library cannot make sense of."""


# --- data ------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Aspect:
    """An image aspect ratio, ``width`` to ``height``."""

    slug: str
    width: float
    height: float
    source: str

    @property
    def ratio(self) -> float:
        return self.width / self.height


@dataclass(frozen=True, slots=True)
class Category:
    """A viewing category: how it is ``sizing`` (``bdm``, ``adm`` or ``none``) and the least
    image system contrast ratio for it (``min_contrast``, n:1)."""

    slug: str
    name: str
    sizing: str
    min_contrast: float
    source: str


@dataclass(frozen=True, slots=True)
class Viewing:
    """The viewing geometry the checks use (see ``data/av_displays.toml``)."""

    slug: str
    max_horizontal_deg: float
    max_vertical_deg: float
    seated_eye_mm: float
    standing_eye_mm: float
    source: str


def _load(table: str, cls) -> dict:
    names = [f.name for f in fields(cls)]
    return {r["slug"]: cls(**{n: r[n] for n in names}) for r in data.rows("av_displays", table)}


@cache
def _aspects() -> dict[str, Aspect]:
    return _load("aspect", Aspect)


@cache
def _categories() -> dict[str, Category]:
    return _load("category", Category)


def aspects() -> list[Aspect]:
    """Every aspect ratio in ``data/av_displays.toml``."""
    return list(_aspects().values())


def aspect(slug: str) -> Aspect:
    """An aspect ratio by its slug, such as ``"16:9"``."""
    try:
        return _aspects()[slug]
    except KeyError:
        raise DisplayError(
            f"Unknown aspect ratio “{slug}”; one of {', '.join(_aspects())}."
        ) from None


def categories() -> list[Category]:
    """Every viewing category in ``data/av_displays.toml``."""
    return list(_categories().values())


def category(slug: str) -> Category:
    """A viewing category by its slug: ``passive``, ``bdm``, ``adm`` or ``video``."""
    try:
        return _categories()[slug]
    except KeyError:
        known = ", ".join(_categories())
        raise DisplayError(f"Unknown viewing category “{slug}”; one of {known}.") from None


@cache
def viewing(slug: str = "default") -> Viewing:
    """The viewing geometry by its slug."""
    found = _load("viewing", Viewing)
    if slug not in found:
        raise DisplayError(f"Unknown viewing geometry “{slug}”.")
    return found[slug]


# --- images and sizing -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Image:
    """An image's ``width_mm`` and ``height_mm``, and its nominal ``diagonal_in`` when it is
    sold by one."""

    width_mm: float
    height_mm: float
    nominal_in: float | None = None

    def __post_init__(self):
        if self.width_mm <= 0 or self.height_mm <= 0:
            raise DisplayError("An image needs a width and height above zero.")

    @classmethod
    def from_diagonal(
        cls,
        diagonal_mm: float | None = None,
        *,
        diagonal_in: float | None = None,
        ratio: str = "16:9",
    ) -> Image:
        """An image by its diagonal, in mm or in inches, and its aspect ratio."""
        if (diagonal_mm is None) == (diagonal_in is None):
            raise DisplayError("Give the diagonal in mm or in inches.")
        diag = diagonal_mm if diagonal_mm is not None else diagonal_in * MM_PER_IN  # type: ignore[operator]
        a = aspect(ratio)
        k = diag / hypot(a.width, a.height)
        return cls(round(a.width * k, 1), round(a.height * k, 1), diagonal_in)

    @classmethod
    def from_height(cls, height_mm: float, ratio: str = "16:9") -> Image:
        """An image by its height and aspect ratio."""
        return cls(round(height_mm * aspect(ratio).ratio, 1), height_mm)

    @property
    def diagonal_mm(self) -> float:
        return round(hypot(self.width_mm, self.height_mm), 1)

    @property
    def diagonal_in(self) -> float:
        return round(self.diagonal_mm / MM_PER_IN, 1)

    @property
    def area_m2(self) -> float:
        return round(self.width_mm * self.height_mm / 1e6, 4)


def panels(ratio: str = "16:9") -> list[Image]:
    """The generic flat panel sizes of an aspect ratio, smallest first."""
    rows = [r for r in data.rows("av_displays", "panel") if r["aspect"] == ratio]
    return sorted(
        (Image.from_diagonal(diagonal_in=float(r["diagonal_in"]), ratio=ratio) for r in rows),
        key=lambda i: i.height_mm,
    )


def panel(height_mm: float, ratio: str = "16:9") -> Image | None:
    """The smallest generic flat panel whose image is at least ``height_mm`` high (None when
    none is: use a projected image or an LED wall)."""
    return next((p for p in panels(ratio) if p.height_mm >= height_mm), None)


def _method(method: str, element_height_pct: float | None, vertical_px: int | None) -> None:
    if method == "bdm":
        if not element_height_pct or element_height_pct <= 0:
            raise DisplayError("BDM sizing needs element_height_pct above zero.")
    elif method == "adm":
        if not vertical_px or vertical_px <= 0:
            raise DisplayError("ADM sizing needs vertical_px, the image's rows of pixels.")
    else:
        raise DisplayError(f"Sizing method is 'bdm' or 'adm', not {method!r}.")


def farthest_viewer_mm(
    image_height_mm: float,
    method: Literal["bdm", "adm"] = "bdm",
    *,
    element_height_pct: float | None = None,
    vertical_px: int | None = None,
) -> float:
    """The farthest a viewer may sit from an image ``image_height_mm`` high (DISCAS, V202.01):
    for BDM, 200 element heights; for ADM, one arcminute per pixel row."""
    _method(method, element_height_pct, vertical_px)
    if method == "bdm":
        return round(image_height_mm * element_height_pct / 100 * BDM_ACUITY, 1)  # type: ignore[operator]
    return round(image_height_mm / vertical_px * ADM_PIXELS_PER_RADIAN, 1)  # type: ignore[operator]


def image_height_mm(
    farthest_mm: float,
    method: Literal["bdm", "adm"] = "bdm",
    *,
    element_height_pct: float | None = None,
    vertical_px: int | None = None,
) -> float:
    """The least image height for a farthest viewer ``farthest_mm`` away (DISCAS, V202.01)."""
    _method(method, element_height_pct, vertical_px)
    if method == "bdm":
        return round(farthest_mm / (element_height_pct / 100 * BDM_ACUITY), 1)  # type: ignore[operator]
    return round(farthest_mm * vertical_px / ADM_PIXELS_PER_RADIAN, 1)  # type: ignore[operator]


# --- displays in a room ----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Display:
    """A display on a wall: its ``name``, ``image``, the ``wall`` number it is on (None: the
    room's front wall), the ``offset_mm`` of its center along the wall from the wall's start
    (None: centered), and ``bottom_mm``, the bottom of its image above the floor. It is sized
    for a viewing ``category`` with ``element_height_pct`` (BDM) or ``vertical_px`` (ADM)."""

    name: str
    image: Image
    wall: int | None = None
    offset_mm: float | None = None
    bottom_mm: float = 1220.0
    kind: str = "flat-panel"
    category: str = "bdm"
    element_height_pct: float = 3.0
    vertical_px: int = 1080

    def __post_init__(self):
        if self.kind not in _DISPLAY_KINDS:
            raise DisplayError(
                f"Unknown display kind “{self.kind}”; one of {', '.join(_DISPLAY_KINDS)}."
            )
        category(self.category)
        if self.bottom_mm < 0:
            raise DisplayError(f"{self.name}: the bottom of the image cannot be below the floor.")

    @property
    def top_mm(self) -> float:
        return self.bottom_mm + self.image.height_mm

    def farthest_viewer_mm(self) -> float | None:
        """How far its category lets a viewer sit (None for a category DISCAS doesn't size)."""
        method = category(self.category).sizing
        if method == "none":
            return None
        return farthest_viewer_mm(
            self.image.height_mm,
            method,  # type: ignore[arg-type]
            element_height_pct=self.element_height_pct,
            vertical_px=self.vertical_px,
        )


def _place(frame: _Frame, d: Display) -> tuple[float, float]:
    """The image's edges along the wall (s from the wall's start)."""
    center = frame.length_mm / 2 if d.offset_mm is None else d.offset_mm
    return center - d.image.width_mm / 2, center + d.image.width_mm / 2


def center(plan: SeatingPlan, d: Display) -> Point:
    """The center of the image in plan, on its wall."""
    f = _Frame(plan.room, d.wall)
    left, right = _place(f, d)
    return f.plan((left + right) / 2, 0.0)


def _angles(f: _Frame, d: Display, p: Point, eye_mm: float) -> tuple[float, float, float]:
    """A viewer's distance to the image center (mm), horizontal angle outside the image edges
    from their perpendiculars (0 between them) and vertical angle up to the image's top."""
    s, depth = f.local(p)
    left, right = _place(f, d)
    mid = (left + right) / 2
    dist = sqrt((s - mid) ** 2 + depth**2 + (eye_mm - (d.bottom_mm + d.top_mm) / 2) ** 2)
    if depth <= 0:
        return dist, 90.0, 90.0
    outside = max(left - s, s - right, 0.0)
    horizontal = degrees(atan(outside / depth))
    vertical = degrees(atan(max(d.top_mm - eye_mm, 0.0) / depth))
    return dist, horizontal, vertical


def check(plan: SeatingPlan, display: Display, *, standing: bool = False) -> list[Problem]:
    """What is wrong with a display for a seating plan: an image wider than its wall or taller
    than the ceiling, the farthest seat beyond the DISCAS distance, seats outside the
    horizontal viewing area and seats that look up too steeply to the image's top."""
    room, d = plan.room, display
    v = viewing()
    eye = v.standing_eye_mm if standing else v.seated_eye_mm
    f = _Frame(room, d.wall)
    out: list[Problem] = []
    left, right = _place(f, d)
    if not at_least(left, 0.0, COINCIDENT_MM) or not within(right, f.length_mm, COINCIDENT_MM):
        out.append(Problem(
            "mounting",
            f"{room.name}: {d.name} ({d.image.width_mm:g} mm wide) runs off its wall "
            f"({f.length_mm:g} mm long).",
            refs=(room.name, d.name),
        ))  # fmt: skip
    if d.top_mm > room.ceiling_mm:
        out.append(Problem(
            "mounting",
            f"{room.name}: the top of {d.name} is {d.top_mm:g} mm above the floor, over the "
            f"{room.ceiling_mm:g} mm ceiling.",
            refs=(room.name, d.name),
        ))  # fmt: skip
    seen = [(s, *_angles(f, d, s.position, eye)) for s in plan.seats]
    cat = category(d.category)
    reach = d.farthest_viewer_mm()
    if reach is not None and seen:
        far = max(seen, key=lambda x: x[1])
        if not within(far[1], reach, COINCIDENT_MM):
            need = image_height_mm(
                far[1],
                cat.sizing,  # type: ignore[arg-type]
                element_height_pct=d.element_height_pct,
                vertical_px=d.vertical_px,
            )
            basis = (
                f"{d.element_height_pct:g} % element height"
                if cat.sizing == "bdm"
                else f"{d.vertical_px} rows"
            )
            out.append(Problem(
                "image-size",
                f"{room.name}: seat {far[0].label} is {fmt(far[1] / 1000, 'm')} from {d.name}; an "
                f"image {fmt(d.image.height_mm, 'mm')} high at {basis} reaches "
                f"{fmt(reach / 1000, 'm')} ({cat.name.lower()}). "
                f"Use an image at least {_ceil_mm(need)} mm high.",
                refs=(room.name, d.name, far[0].label),
                source=cat.source,
            ))  # fmt: skip
    wide = [s.label for s, _, h, _ in seen if not within(h, v.max_horizontal_deg, COINCIDENT_MM)]
    if wide:
        out.append(Problem(
            "viewing-angle",
            f"{room.name}: {_list(wide)} outside {d.name}'s viewing area "
            f"({v.max_horizontal_deg:g} degrees from each image edge).",
            refs=(room.name, d.name, *wide),
            source=v.source,
        ))  # fmt: skip
    steep = [s.label for s, _, _, up in seen if not within(up, v.max_vertical_deg, COINCIDENT_MM)]
    if steep:
        out.append(Problem(
            "vertical-angle",
            f"{room.name}: {_list(steep, ('looks', 'look'))} up more than "
            f"{v.max_vertical_deg:g} degrees to the top of {d.name}.",
            refs=(room.name, d.name, *steep),
            severity="warning",
            source=v.source,
        ))  # fmt: skip
    return out


def _ceil_mm(value: float) -> int:
    """A length rounded up to the next whole millimeter."""
    return int(-(-round(value, 6) // 1))


def _list(labels: list[str], verb: tuple[str, str] = ("is", "are")) -> str:
    """The seats ``labels`` named as a subject, with ``verb`` in the singular or plural."""
    if len(labels) == 1:
        return f"seat {labels[0]} {verb[0]}"
    if len(labels) <= 6:
        return f"seats {', '.join(labels)} {verb[1]}"
    return f"{len(labels)} seats ({', '.join(labels[:3])}...) {verb[1]}"


# --- projection and contrast -----------------------------------------------------------------


def throw_distance_mm(image_width_mm: float, throw_ratio: float) -> float:
    """How far from the screen a projector with ``throw_ratio`` (throw distance over image
    width) sits to fill an image ``image_width_mm`` wide."""
    if throw_ratio <= 0:
        raise DisplayError("A throw ratio is above zero.")
    return round(image_width_mm * throw_ratio, 1)


def throw_ratio(distance_mm: float, image_width_mm: float) -> float:
    """The throw ratio a projector ``distance_mm`` from the screen needs for the image."""
    return round(distance_mm / image_width_mm, 3)


def luminance_nits(lumens: float, image: Image, gain: float = 1.0) -> float:
    """The luminance of a projected image (cd/m²): the light on the screen over its area,
    times the screen's gain, over pi."""
    return lumens * gain / (pi * image.area_m2)


def contrast_ratio(white_nits: float, black_nits: float, ambient_nits: float) -> float:
    """Image system contrast: white over black, each with the ambient light the screen
    reflects added (V201.01 measures it in the room)."""
    return (white_nits + ambient_nits) / (black_nits + ambient_nits)


def projected_contrast(
    lumens: float,
    image: Image,
    *,
    gain: float = 1.0,
    ambient_lux: float = 0.0,
    native_contrast: float = 2000.0,
) -> float:
    """The contrast of a projected image in a room with ``ambient_lux`` on the screen: the
    projector's white and black (white over its ``native_contrast``) plus the ambient light the
    screen reflects (lux times gain over pi)."""
    white = luminance_nits(lumens, image, gain)
    return contrast_ratio(white, white / native_contrast, ambient_lux * gain / pi)


def check_contrast(name: str, ratio: float, category_slug: str = "bdm") -> list[Problem]:
    """A contrast ratio below its viewing category's minimum (V201.01)."""
    cat = category(category_slug)
    if ratio >= cat.min_contrast:
        return []
    return [Problem(
        "contrast",
        f"{name}: {ratio:.1f}:1 contrast, below the {cat.min_contrast:g}:1 "
        f"{cat.name.lower()} needs.",
        refs=(name,),
        source=cat.source,
    )]  # fmt: skip
