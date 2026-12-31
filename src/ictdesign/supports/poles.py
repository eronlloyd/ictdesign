"""Poles that hold a security camera from a ceiling: how long, and what each carries (#1155).

A camera's picture shakes when what holds it sways, so it goes on one rigid pole and not on the
threaded rods and strut of a trapeze. ``choose`` finds the pole for a length and a weight:

>>> pole = choose(1250, 2.0)
>>> pole.name, pole.load_kg
('Telescopic ceiling pole', 10.0)
>>> choose(2000, 15.0).name
'Fixed ceiling pole'

``why_none`` says why no pole will do:

>>> why_none(1250, 12.0)
('pole-load', 'no pole 1250 mm long holds 12 kg')

The poles are in ``data/device_poles.toml``, facts from their makers' public documents that need
validation.
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import cache

from .. import data
from ..precision import EPS, fmt
from ..units import in_to_mm, lb_to_kg

__all__ = ["Pole", "choose", "poles", "why_none"]


@dataclass(frozen=True, slots=True)
class Pole:
    """A ceiling pole: set to any length from ``least_mm`` to ``extended_mm`` (the last part, past
    ``most_mm``, with extension pipes) or made in ``lengths_mm``; the ``pipe_in`` trade size it ends
    in and its outside diameter ``od_mm``; the ``load_kg`` it holds below it; and its own
    ``weight_kg`` at its shortest, None when its maker doesn't say."""

    slug: str
    name: str
    pipe_in: str
    od_mm: float
    load_kg: float
    source: str
    least_mm: float = 0.0
    most_mm: float = 0.0
    extended_mm: float = 0.0
    lengths_mm: tuple[float, ...] = ()
    weight_kg: float | None = None

    def reaches(self, length_mm: float) -> bool:
        """Whether it can be this long.

        Parameters
        ----------
        length_mm
            From the ceiling to the top of the device.
        """
        if self.lengths_mm:
            return any(abs(n - length_mm) <= EPS for n in self.lengths_mm)
        return self.least_mm - EPS <= length_mm <= self.extended_mm + EPS


@cache
def poles() -> tuple[Pole, ...]:
    """Every pole in ``data/device_poles.toml``."""
    return tuple(Pole(r["slug"], r["name"], r["pipe_in"], in_to_mm(r["od_in"]),
                      round(lb_to_kg(r["load_lb"]), 1), r["source"],
                      r.get("least_mm", 0.0), r.get("most_mm", 0.0),
                      r.get("extended_mm", 0.0), tuple(r.get("lengths_mm", ())),
                      round(lb_to_kg(r["weight_lb"]), 1) if "weight_lb" in r else None)
                 for r in data.load("device_poles")["pole"])  # fmt: skip


def choose(length_mm: float, weight_kg: float) -> Pole | None:
    """The first pole that reaches a device and holds it.

    Parameters
    ----------
    length_mm
        From the ceiling to the top of the device.
    weight_kg
        The device's weight, with its bracket.

    Returns
    -------
    Pole | None
        The pole, or None when none will do (``why_none`` says why).
    """
    return next((p for p in poles() if p.reaches(length_mm) and weight_kg <= p.load_kg + EPS), None)


def why_none(length_mm: float, weight_kg: float) -> tuple[str, str] | None:
    """Why no pole holds a device.

    Parameters
    ----------
    length_mm
        From the ceiling to the top of the device.
    weight_kg
        The device's weight, with its bracket.

    Returns
    -------
    tuple[str, str] | None
        The kind of problem, ``pole-length`` or ``pole-load``, and what it is; None when a pole
        does.
    """
    if choose(length_mm, weight_kg):
        return None
    long = fmt(length_mm, "mm", places=0)
    if not any(p.reaches(length_mm) for p in poles()):
        return "pole-length", f"no pole is made {long} long"
    return "pole-load", f"no pole {long} long holds {fmt(weight_kg, 'kg', places=0)}"
