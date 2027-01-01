"""Show on a web page where a thing being dragged would stop, without asking on every move (#1283).

``spaces.placing.targets`` gives every place an item in a room plan could stop at. A page asks for
them once, when the item is picked up. ``snapping_script`` is the small script that then picks one
for each move of the pointer, as ``spaces.placing.snap`` does, and ``held`` puts the places in the
form it reads. Whatever else gives ``Target`` places can use both.

>>> from ictdesign.spaces import placing
>>> plan = placing.from_text('''
... room TR-1, 12 ft x 10 ft
... box B1, 24 in x 24 in
...   rear 0 in from north wall
...   left 0 in from west wall
... ''')
>>> found = held(placing.targets(plan, "B1"), (609.6, 609.6), (plan.width_mm, plan.depth_mm))
>>> found["high"], found["along"], len(found["targets"])
((3657.6, 3048.0), [0, 1], 6)

Send that as JSON, and serve the script as a static file: it has one function,
``restingPlace(held, x, y, reach)``, and needs no inline code. The page shows the place at once.
What is wrong there, and where a drop ends, is still asked of the library.
"""

from __future__ import annotations

from collections.abc import Iterable
from importlib.resources import files
from typing import Any

from .placing import PlanError, Target

__all__ = ["held", "snapping_script"]


def held(targets: Iterable[Target], size_mm: tuple[float, float], high_mm: tuple[float, float], *,
         low_mm: tuple[float, float] = (0.0, 0.0), step_mm: float = 25.4,
         along: str = "xy") -> dict[str, Any]:  # fmt: skip
    """What the script needs to know of a thing that is picked up, ready for JSON.

    Parameters
    ----------
    targets
        The places it could stop at.
    size_mm
        Its size along x and y.
    high_mm
        The far corner of the space it can stand in: a room's width and depth.
    low_mm
        The near corner.
    step_mm
        The steps it goes by where no place is near, counted from the nearer end.
    along
        The axes it moves along: ``"x"``, ``"y"`` or ``"xy"``. A row of cabinets moves along one.

    Returns
    -------
    dict[str, Any]
        What ``restingPlace`` takes first.

    Raises
    ------
    PlanError
        ``along`` isn't one of those, or the steps aren't more than 0.
    """
    if along not in ("x", "y", "xy"):
        raise PlanError(f'along is {along!r}; it is "x", "y" or "xy".')
    if not step_mm > 0:
        raise PlanError(f"step_mm is {step_mm:g}; it must be more than 0.")
    return {
        "low": low_mm,
        "high": high_mm,
        "size": size_mm,
        "step": step_mm,
        "along": ["xy".index(a) for a in along],
        "targets": [("xy".index(t.axis), t.at_mm, t.rank, t.statement, t.why,
                     *(t.across_mm or (None, None))) for t in targets if t.axis in along],
    }  # fmt: skip


def snapping_script() -> str:
    """The JavaScript (no dependencies) that picks a place for each move of the pointer."""
    return files(__package__).joinpath("static/snapping.js").read_text(encoding="utf-8")
