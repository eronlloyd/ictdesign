"""What a catalog part must have before a design uses it (#1041).

A part needs a size and a source. Without its weight or its load it can still be placed, because
early designs start before makers publish every number, but ``check_parts`` lists it, so that no
total is short without saying so:

>>> from ictdesign.spaces.rack_equipment import equipment
>>> for p in check_parts([equipment("mgx-compute-tray"), equipment("uqd-04")]):
...     print(p)
warning (weight): Compute tray, 1 RU, liquid cooled has no weight: totals leave it out.
warning (power): Compute tray, 1 RU, liquid cooled has no load: totals leave it out.
error (size): Universal quick disconnect, size 04 has no size, so it can't be drawn or placed.
warning (weight): Universal quick disconnect, size 04 has no weight: totals leave it out.

``FittedRack.check`` holds the parts of a rack to the same rule. Use ``check_parts`` on a list of
your own, such as the parts that ``equipment_sheets.Comparison.decided`` gives.
"""

from __future__ import annotations

from collections.abc import Iterable

from ..problems import Problem
from .rack_equipment import Equipment
from .racks import DeviceType

__all__ = ["check_parts"]

_PASSIVE = ("blank", "cable-management", "patching", "shelf")  # the roles that draw no power
_POWER = {"load_w": "load", "supply_w": "output", "backup_w": "backup power"}

type Part = Equipment | DeviceType


def _name(part: Part) -> str:
    return part.model if isinstance(part, DeviceType) else part.name


def _draws(part: DeviceType) -> bool:
    """Whether a device type draws power itself: not a passive part, nor a power strip, which
    passes on what its outlets feed."""
    passive = part.role is not None and part.role.slug in _PASSIVE
    return not passive and not part.power_outlets


def _unknown(part: Part) -> tuple[bool, bool, list[str]]:
    """Whether its size and its weight are unknown, and which of its power values are."""
    if isinstance(part, DeviceType):  # always has a height, and a typical depth where none is given
        dark = part.maximum_draw is None and _draws(part)
        return False, part.weight_kg is None, ["load"] if dark else []
    gone = part.missing()
    sizes = ("width_mm", "height_mm", "depth_mm")
    return (any(n in gone for n in sizes), "weight_kg" in gone,
            [what for n, what in _POWER.items() if n in gone])  # fmt: skip


def check_parts(parts: Iterable[Part]) -> list[Problem]:
    """What keeps each part out of a design, as errors, and what its totals would leave out, as
    warnings.

    Parameters
    ----------
    parts
        The parts: rack ``Equipment`` or ``DeviceType``s, each once.

    Returns
    -------
    list[Problem]
        ``size`` and ``source`` errors, and ``weight`` and ``power`` warnings, part by part.

    Examples
    --------
    >>> from ictdesign.spaces.racks import DeviceType
    >>> own = DeviceType("Our server", 2, weight_kg=30, maximum_draw=800)
    >>> [str(p) for p in check_parts([own])]
    ['error (source): Our server has no source: say where its values come from.']
    """
    out = []
    for part in parts:
        name, ref = _name(part), (part.slug or _name(part),)
        size, weight, power = _unknown(part)
        if size:
            out.append(Problem("size", f"{name} has no size, so it can't be drawn or placed.", ref))
        if not part.source.strip():
            out.append(Problem("source", f"{name} has no source: say where its values come from.",
                               ref))  # fmt: skip
        if weight:
            out.append(Problem("weight", f"{name} has no weight: totals leave it out.", ref,
                               "warning"))  # fmt: skip
        out += [Problem("power", f"{name} has no {what}: totals leave it out.", ref, "warning")
                for what in power]  # fmt: skip
    return out
