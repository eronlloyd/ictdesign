"""Access controlled doors and the controllers they land on: readers and their links, the
points each door takes on a controller, and whether a controller's ports hold its doors.

A controlled door is an opening with its hardware set and its readers. Its points follow from
the set, by ``[[point]]`` in ``data/security_access.toml``: a door position switch and a request
to exit are an input each, an electrified lock or strike an output, and every reader a reader
port:

>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> hs = HardwareSet("10", (
...     Hardware("hinge", quantity=3),
...     Hardware("power-transfer"),
...     Hardware("electrified-lock", function="electrified", fail="secure"),
...     Hardware("door-position-switch"),
...     Hardware("request-to-exit"),
...     Hardware("power-supply"),
... ))
>>> office = Door(Opening("120", width_mm=915, height_mm=2134, hardware_set="10"), hs,
...               readers=(Reader(length_m=45),))
>>> office.points
Points(readers=1, inputs=2, outputs=1)

A ``Controller`` has a number of reader ports, inputs and outputs, and often a licensed number
of doors. ``check`` adds its doors up against them and checks each reader's link: OSDP over
RS-485 runs far, Wiegand doesn't:

>>> panel = Controller("ACP-1", doors=2, readers=2, inputs=4, outputs=2)
>>> check(panel, [office])
[]
>>> far = Door(Opening("121", width_mm=915, height_mm=2134, hardware_set="10"), hs,
...            readers=(Reader("wiegand", length_m=200),))
>>> lobby = Door(Opening("122", width_mm=915, height_mm=2134, hardware_set="10"), hs)
>>> problems = check(panel, [office, far, lobby])
>>> for p in problems[:4]:
...     print(p.kind, p.message)
doors ACP-1 serves 3 doors; it is licensed for 2.
readers ACP-1 has 2 reader ports; its doors take 3.
inputs ACP-1 has 4 inputs; its doors take 6.
outputs ACP-1 has 2 outputs; its doors take 3.
>>> print(problems[4].message)  # doctest: +NORMALIZE_WHITESPACE
Door 121: a Wiegand reader runs 200 m to its controller; the link is good for 150 m.
Use OSDP or move the controller nearer.

A reader on a door with nothing for the controller to unlock is a warning, since the reader
can only report:

>>> plain = HardwareSet("12", (Hardware("hinge", quantity=3), Hardware("bored-lock",
...                                                                  function="storeroom")))
>>> [p.kind for p in check(panel, [Door(Opening("130", width_mm=915, height_mm=2134,
...                                                  hardware_set="12"), plain)])]
['no-lock-output']

Link lengths and points are planning values marked ``needs_validation``: take the maker's.
"""

from __future__ import annotations

from dataclasses import KW_ONLY, dataclass, field
from functools import cache

from ..data import rows
from ..problems import Problem as BaseProblem
from .doors import DoorError, HardwareSet, Opening

__all__ = ["Link", "Points", "Reader", "Door", "Controller", "Problem", "link", "points", "check"]


@dataclass(frozen=True, slots=True)
class Link:
    """A reader protocol: the longest run it is specified for, the conductors it takes and
    whether the controller supervises it."""

    slug: str
    name: str
    max_length_m: float
    conductors: int
    supervised: bool
    source: str
    needs_validation: bool = False


@cache
def _links() -> dict[str, Link]:
    keys = Link.__slots__
    return {r["slug"]: Link(**{k: v for k, v in r.items() if k in keys})
            for r in rows("security_access", "link")}  # fmt: skip


def link(slug: str) -> Link:
    """A reader link by slug: ``osdp`` or ``wiegand``."""
    try:
        return _links()[slug]
    except KeyError:
        raise DoorError(f"No reader link {slug!r}; choose from {', '.join(_links())}.") from None


@cache
def _points() -> dict[str, tuple[int, int]]:
    return {r["category"]: (r["inputs"], r["outputs"]) for r in rows("security_access", "point")}


@dataclass(frozen=True, slots=True)
class Points:
    """Controller points: reader ports, inputs and outputs."""

    readers: int = 0
    inputs: int = 0
    outputs: int = 0

    def __add__(self, other: Points) -> Points:
        return Points(self.readers + other.readers, self.inputs + other.inputs,
                      self.outputs + other.outputs)  # fmt: skip


def points(hardware: HardwareSet) -> Points:
    """The inputs and outputs a hardware set's items take (readers aside)."""
    inputs = outputs = 0
    for h in hardware.items:
        i, o = _points().get(h.category, (0, 0))
        inputs += i * h.quantity
        outputs += o * h.quantity
    return Points(0, inputs, outputs)


@dataclass(frozen=True, slots=True)
class Reader:
    """A card or credential reader on the ``side`` of a door (``outside``, the secure side, or
    ``inside`` for read-out), talking over a ``protocol`` link of ``length_m`` to its
    controller."""

    protocol: str = "osdp"
    _: KW_ONLY
    side: str = "outside"
    length_m: float = 0.0
    name: str = ""

    def __post_init__(self):
        link(self.protocol)
        if self.side not in ("outside", "inside"):
            raise DoorError(f"A reader's side is 'outside' or 'inside', not {self.side!r}.")
        if self.length_m < 0:
            raise DoorError("A reader's length_m can't be negative.")


@dataclass(frozen=True, slots=True)
class Door:
    """An access controlled door: an ``opening``, its ``hardware`` set and its ``readers``."""

    opening: Opening
    hardware: HardwareSet
    readers: tuple[Reader, ...] = field(default_factory=lambda: (Reader(),))

    def __post_init__(self):
        object.__setattr__(self, "readers", tuple(self.readers))
        if self.opening.hardware_set and self.opening.hardware_set != self.hardware.name:
            raise DoorError(f"Door {self.opening.tag} takes set {self.opening.hardware_set}, "
                            f"not {self.hardware.name}.")  # fmt: skip

    @property
    def tag(self) -> str:
        return self.opening.tag

    @property
    def points(self) -> Points:
        return points(self.hardware) + Points(readers=len(self.readers))


@dataclass(frozen=True, slots=True)
class Controller:
    """An access controller or door module: its ``readers`` ports, ``inputs`` and ``outputs``,
    and the ``doors`` it is licensed or rated for (0 for no limit)."""

    name: str
    _: KW_ONLY
    readers: int
    inputs: int
    outputs: int
    doors: int = 0

    def __post_init__(self):
        if min(self.readers, self.inputs, self.outputs, self.doors) < 0:
            raise DoorError(f"{self.name}: port counts can't be negative.")


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """A controller short of ports, or a door's reader link or lock output wrong; ``refs`` are
    the controller or door, and ``source`` the data row it rests on."""


def check(controller: Controller, doors: list[Door] | tuple[Door, ...]) -> list[Problem]:
    """What ``controller`` can't hold of ``doors``, and what is wrong with each door's readers."""
    found: list[Problem] = []
    total = sum((d.points for d in doors), Points())
    if controller.doors and len(doors) > controller.doors:
        found.append(Problem("doors", f"{controller.name} serves {len(doors)} doors; it is "
                             f"licensed for {controller.doors}.", (controller.name,)))  # fmt: skip
    for kind, have, need, what in (
        ("readers", controller.readers, total.readers, "reader ports"),
        ("inputs", controller.inputs, total.inputs, "inputs"),
        ("outputs", controller.outputs, total.outputs, "outputs"),
    ):
        if need > have:
            found.append(Problem(kind, f"{controller.name} has {have} {what}; its doors take "
                                 f"{need}.", (controller.name,)))  # fmt: skip
    for d in doors:
        for r in d.readers:
            lk = link(r.protocol)
            if r.length_m > lk.max_length_m:
                fix = " Use OSDP or move the controller nearer." if r.protocol != "osdp" else (
                    " Add a repeater or move the controller nearer.")  # fmt: skip
                found.append(Problem(
                    "link",
                    f"Door {d.tag}: a {lk.name} reader runs {r.length_m:g} m to its controller; "
                    f"the link is good for {lk.max_length_m:g} m.{fix}",
                    (d.tag, r.name or r.protocol), "error", lk.source,
                ))  # fmt: skip
        if d.readers and points(d.hardware).outputs == 0:
            found.append(Problem(
                "no-lock-output",
                f"Door {d.tag} has a reader but nothing electrified for the controller to "
                "unlock; the reader can only report.",
                (d.tag,), "warning",
            ))  # fmt: skip
    return found
