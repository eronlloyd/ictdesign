"""Lighting for video: whether the light where a camera looks is enough for it to serve its
task, in color, in monochrome, or by its own infrared, and whether its infrared reaches as far
as the task's band on the floor.

A camera's ``Sensitivity`` comes from its data sheet: the least scene illuminance, in lux, it
gives a usable color image at and, for a day/night camera, a monochrome one, and the range of
its built-in infrared. Data sheets rate these at their own lens aperture, shutter and signal
level, so ``margin`` multiplies the rated minimum before the scene is compared with it: set it
for the project (1 takes the data sheet at its word).

>>> from ictdesign.security.coverage import Placement
>>> from ictdesign.security.video import Camera, Mount
>>> cam = Camera("C1", h_px=2560, v_px=1440, hfov_deg=90)
>>> c1 = Placement(cam, Mount(height_m=3.0, tilt_deg=15), (0, 0))
>>> s = Sensitivity(color_lux=0.5, mono_lux=0.05, ir_range_m=30)
>>> mode(s, lux=200), mode(s, lux=0.1), mode(s, lux=0.0)
('color', 'monochrome', 'infrared')
>>> check(c1, s, lux=0.0, task="recognize")
[]
>>> short = Sensitivity(color_lux=0.5, ir_range_m=8)
>>> [p.kind for p in check(c1, short, lux=0.0, task="recognize")]
['ir-range']
>>> [p.kind for p in check(c1, Sensitivity(color_lux=0.5), lux=0.1)]
['dark']

Every value here is the user's, from the camera's data sheet and the lighting design: nothing
is assumed about either.
"""

from dataclasses import KW_ONLY, dataclass

from ..errors import ICTDesignError
from ..precision import fmt
from ..problems import Problem as BaseProblem
from .coverage import Placement, bands, tasks_at_least

__all__ = ["LightingError", "Problem", "Sensitivity", "check", "mode"]


class LightingError(ICTDesignError):
    """A sensitivity or a scene the lighting checks can't use."""


class Problem(BaseProblem):
    """A lighting problem: ``refs`` name the camera and the task."""


@dataclass(frozen=True, slots=True)
class Sensitivity:
    """A camera's rated minimum scene illuminance for a usable image, in lux: ``color_lux``,
    and ``mono_lux`` if it switches to monochrome at night (None if it doesn't), and the range
    of its built-in infrared, ``ir_range_m`` (0 for none)."""

    _: KW_ONLY
    color_lux: float
    mono_lux: float | None = None
    ir_range_m: float = 0.0

    def __post_init__(self):
        if self.color_lux <= 0:
            raise LightingError("Give a color minimum illuminance above zero lux.")
        if self.mono_lux is not None and not 0 < self.mono_lux <= self.color_lux:
            raise LightingError("A monochrome minimum must be above zero and at most the color.")
        if self.ir_range_m < 0:
            raise LightingError("Give an infrared range of zero or more meters.")


def mode(sensitivity: Sensitivity, *, lux: float, margin: float = 1.0) -> str:
    """How the camera sees a scene lit to ``lux``: ``"color"``, ``"monochrome"``,
    ``"infrared"`` (by its own light) or ``"dark"``."""
    if lux < 0 or margin <= 0:
        raise LightingError("Give a scene illuminance of zero or more and a margin above zero.")
    s = sensitivity
    if lux >= s.color_lux * margin:
        return "color"
    if s.mono_lux is not None and lux >= s.mono_lux * margin:
        return "monochrome"
    return "infrared" if s.ir_range_m > 0 else "dark"


def check(
    placement: Placement,
    sensitivity: Sensitivity,
    *,
    lux: float,
    task: str = "identify",
    margin: float = 1.0,
    color: bool = False,
) -> list[Problem]:
    """What keeps the camera at ``placement`` from serving ``task`` in a scene lit to ``lux``:
    too dark for it (``dark``), its infrared short of the far end of the task's band on the
    floor (``ir-range``), or, where ``color`` is needed, a monochrome or infrared image
    (``color``, a warning)."""
    name = placement.name
    m = mode(sensitivity, lux=lux, margin=margin)
    found: list[Problem] = []
    if m == "dark":
        found.append(Problem(
            "dark",
            f"{name}: the scene at {lux:g} lx is below what the camera needs for an image "
            f"({sensitivity.color_lux * margin:g} lx in color"
            + (f", {sensitivity.mono_lux * margin:g} lx monochrome" if sensitivity.mono_lux
               else "")
            + "); add light or infrared.",
            (name, task),
        ))  # fmt: skip
        return found
    if m == "infrared":
        served = bands(placement, tasks_at_least(task))
        far_m = max((b[2] for b in served), default=0.0) / 1000
        if far_m > sensitivity.ir_range_m:
            found.append(Problem(
                "ir-range",
                f"{name}: at {lux:g} lx it sees by its own infrared, which reaches "
                f"{sensitivity.ir_range_m:g} m; its {task} band runs to {fmt(far_m, 'm')}. Add "
                "infrared or visible light, or move the camera nearer.",
                (name, task),
            ))  # fmt: skip
    if color and m != "color":
        found.append(Problem(
            "color",
            f"{name}: at {lux:g} lx the image is {m}, and color was asked for; light the scene "
            f"to {sensitivity.color_lux * margin:g} lx.",
            (name, task),
            severity="warning",
        ))  # fmt: skip
    return found
