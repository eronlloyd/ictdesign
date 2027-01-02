"""Clear distance in front of and behind each rack of a layout, measured, and held against a
clearance such as TIA-569's (#717, the first drawing test).

``Layout.check`` says whether a clearance is blocked. ``clear`` says how much clear distance
there is and what ends it, so a value read from a drawing can be compared with the requirement
and with the drawing's own error: a distance within ``uncertainty_mm`` of the limit is
``unknown``, not met or missed. It takes any ``Layout``, designed or recreated from a sheet, so
the same test runs on both.

>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> layout = Layout(Floor("TR", rect(0, 0, 3000, 2520)))
>>> _ = layout.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 900, 750)
>>> for c in clear(layout):
...     print(c.rack, c.side, c.clear_mm, c.against, c.required_mm, c.outcome)
A01 front 700.0 the wall 900.0 missed
A01 rear 750 the wall 600.0 met
>>> [p.message for p in problems(clear(layout))]
['A01 has 700 mm clear in front of it, up to the wall; 900 mm needed.']
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass

from ..geometry.plan import bounding_box
from ..problems import Problem
from ..spaces.clearances import Clearance, clearance
from ..spaces.floor import Layout

__all__ = ["Clear", "clear", "problems"]

DEFAULT = "tia-569-equipment-room"
_OPPOSITE = {"south": "north", "north": "south", "east": "west", "west": "east"}
_AWAY = {"south": (1, 1), "north": (1, -1), "east": (0, 1), "west": (0, -1)}  # axis, sign


@dataclass(frozen=True, slots=True)
class Clear:
    """The clear distance on one ``side`` (``front`` or ``rear``) of a rack: how much there is,
    what it ends ``against`` (a rack, an object or the wall), what is required, how far off the
    measurement may be, the ``outcome`` (``met``, ``missed`` or ``unknown``), the confidence
    of the objects it rests on and the source of the requirement."""

    rack: str
    side: str
    clear_mm: float
    against: str
    required_mm: float
    outcome: str
    uncertainty_mm: float = 0.0
    confidence: float = 1.0
    source: str = ""


def clear(layout: Layout, required: Clearance | str = DEFAULT, *, uncertainty_mm: float = 0.0,
          confidence: Mapping[str, float] | None = None) -> list[Clear]:  # fmt: skip
    """The clear distance in front of and behind every rack, across its whole width.

    Parameters
    ----------
    layout
        The layout. Its floor's outline is the room's inside face of wall.
    required
        The clearance to hold it against, or its slug in ``data/clearances.toml``. A code's own
        limit comes from ``spaces.clearances.provision_clearance``. A side it gives no distance
        for isn't measured.
    uncertainty_mm
        How far off a measured distance may be, for a layout read from a drawing.
    confidence
        How sure each object is, by name, for a layout read from a drawing.

    Returns
    -------
    list[Clear]
        Front then rear, rack by rack.
    """
    need = clearance(required) if isinstance(required, str) else required
    sure = confidence or {}
    solids = [(layout.label(r), r.box_mm) for r in layout.racks]
    solids += [(k.name, bounding_box(k.outline)) for k in layout.floor.keepouts if k.on_floor]
    outline = list(layout.floor.outline)
    edges = list(zip(outline, outline[1:] + outline[:1], strict=True))
    out = []
    for i, rack in enumerate(layout.racks):
        name, box = layout.label(rack), rack.box_mm
        for side in ("front", "rear"):
            least = need.side(side)
            if not least:
                continue
            axis, sign = _AWAY[rack.facing if side == "front" else _OPPOSITE[rack.facing]]
            across = 1 - axis
            face = box[axis + 2] if sign > 0 else box[axis]
            # What overlaps the rack's width by no more than the measurement's error is beside it.
            slack = max(1.0, uncertainty_mm)
            lo, hi = box[across] + slack, box[across + 2] - slack
            best, against = float("inf"), ""
            for a, b in edges:
                if abs(a[axis] - b[axis]) > 1 or min(a[across], b[across]) >= hi or (
                        max(a[across], b[across]) <= lo):  # fmt: skip
                    continue
                gap = (a[axis] - face) * sign
                if -1 <= gap < best:
                    best, against = gap, "the wall"
            for j, (other, o) in enumerate(solids):
                if j == i or o[across] >= hi or o[across + 2] <= lo:
                    continue
                gap = ((o[axis] if sign > 0 else o[axis + 2]) - face) * sign
                if -1 <= gap < best:
                    best, against = gap, other
            if best == float("inf"):
                outcome = "unknown"
                best = 0.0
            elif abs(best - least) < uncertainty_mm:
                outcome = "unknown"
            else:
                outcome = "met" if best >= least else "missed"
            out.append(Clear(name, side, round(max(best, 0.0), 1), against, least, outcome,
                             round(uncertainty_mm, 1),
                             min(sure.get(name, 1.0), sure.get(against, 1.0)),
                             need.source))  # fmt: skip
    return out


def problems(found: Iterable[Clear], *, detected: bool = False) -> list[Problem]:
    """The clear distances that miss, or are too close to call, as problems.

    Parameters
    ----------
    found
        What ``clear`` measured.
    detected
        Whether the layout was read from a drawing. Its findings are warnings, however sure,
        until a person confirms the objects.

    Returns
    -------
    list[Problem]
        One a rack and side.
    """
    out = []
    for c in found:
        if c.outcome == "met":
            continue
        where = "in front of" if c.side == "front" else "behind"
        if not c.against:
            message = f"{c.rack}: nothing found {where} it to measure to."
        else:
            blind = c.outcome == "unknown" and c.clear_mm >= c.required_mm + c.uncertainty_mm
            if blind:
                out.append(Problem("clearance", f"{c.rack}: can't tell whether the "
                                   f"{c.required_mm:.0f} mm {where} it is clear, because of "
                                   f"{c.against}.", (c.rack, c.side), "warning",
                                   c.source))  # fmt: skip
                continue
            message = (f"{c.rack} has {c.clear_mm:.0f} mm clear {where} it, up to {c.against}; "
                       f"{c.required_mm:.0f} mm needed")  # fmt: skip
            message += (f", too close to call within {c.uncertainty_mm:.0f} mm."
                        if c.outcome == "unknown" else ".")  # fmt: skip
        sure = c.outcome == "missed" and not detected
        out.append(Problem("clearance", message, (c.rack, c.side),
                           "error" if sure else "warning", c.source))  # fmt: skip
    return out
