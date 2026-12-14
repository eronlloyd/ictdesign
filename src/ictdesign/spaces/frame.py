"""One coordinate frame from plan to 3D.

Plans are drawn in millimeters with x east and y south, down the page, on a floor at 0. 3D
models (IFC, TopologicPy) put y north and z up from a project datum. ``world`` is the one
conversion between the two: it negates y and adds the floor's ``elevation_mm``; ``plan`` is its
inverse. Heights in a layout (a pathway's ``elevation_mm``, a keepout's ``z_min_mm``) are above
the finished floor, so they go in as ``z``.

>>> from ictdesign.spaces.floor import Floor, rect
>>> fl = Floor("Level 2 TR", rect(0, 0, 4000, 3000), elevation_mm=4500.0, level=2)
>>> world(fl, 1000, 500, 2700)
(1000.0, -500.0, 7200.0)
>>> plan(fl, *world(fl, 1000, 500, 2700))
(1000.0, 500.0, 2700.0)

A facing becomes an angle about z, counterclockwise from x (east), for a rack whose front
looks that way:

>>> [heading(f) for f in ("east", "north", "west", "south")]
[0.0, 90.0, 180.0, 270.0]
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .floor import Floor

__all__ = ["world", "plan", "heading", "HEADINGS"]

HEADINGS = {"east": 0.0, "north": 90.0, "west": 180.0, "south": 270.0}


def world(floor: Floor, x: float, y: float, z: float = 0.0) -> tuple[float, float, float]:
    """A plan point ``(x, y)`` at ``z`` above the finished floor, in the 3D frame.

    Parameters
    ----------
    floor
        The floor.
    x
        The plan x, in mm.
    y
        The plan y, in mm.
    z
        The height above the finished floor, in mm.

    Returns
    -------
    tuple[float, float, float]
        The 3D point.
    """
    return float(x), -float(y) + 0.0, float(z) + floor.elevation_mm


def plan(floor: Floor, x: float, y: float, z: float = 0.0) -> tuple[float, float, float]:
    """The inverse of ``world``: a 3D point as a plan point and a height above the floor.

    Parameters
    ----------
    floor
        The floor.
    x
        The 3D x.
    y
        The 3D y.
    z
        The 3D z.

    Returns
    -------
    tuple[float, float, float]
        (x, y, height above the floor).
    """
    return float(x), -float(y) + 0.0, float(z) - floor.elevation_mm


def heading(facing: str) -> float:
    """The direction a facing looks, in degrees counterclockwise from east, in the 3D frame.

    Parameters
    ----------
    facing
        ``north``, ``south``, ``east`` or ``west``.

    Returns
    -------
    float
        The heading, in degrees.
    """
    return HEADINGS[facing]
