"""The one isometric projection of the library's drawings, so that what two of them draw can stand
in one picture: a cabinet (``spaces.rack_equipment.equipment_isometric``) under the trays and
routes over it (``routing.views.iso``).

The view is from the southeast and above, over a plan as ``spaces.floor`` lays it out: x to the
east, y to the south, z up, in mm. East runs down to the right, south down to the left and up
straight up, and a length along any of the three is drawn as long as it is. Lengths along no axis
are not, so a scale bar doesn't belong on such a view.

>>> isometric(0, 0, 2000)  # two meters up
(0.0, -2000.0)
>>> [round(v) for v in isometric(1000, 0, 0)], [round(v) for v in isometric(0, 1000, 0)]
([866, 500], [-866, 500])
"""

from __future__ import annotations

import math

__all__ = ["isometric"]

_COS, _SIN = math.cos(math.radians(30)), math.sin(math.radians(30))


def isometric(x_mm: float, y_mm: float, z_mm: float = 0.0) -> tuple[float, float]:
    """Where a point of a plan is in the isometric view.

    Parameters
    ----------
    x_mm, y_mm
        Its place on the plan, to the east and to the south.
    z_mm
        Its height.

    Returns
    -------
    tuple[float, float]
        Its place in the drawing, x to the right and y down.
    """
    return (x_mm - y_mm) * _COS, (x_mm + y_mm) * _SIN - z_mm
