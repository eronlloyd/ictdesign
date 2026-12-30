"""Door openings and their hardware, from ``data/security_hardware.toml``: the opening (its
size, leaves, materials, fire rating and handing), the hardware items it carries by BHMA
category, grade, lock function and finish, and the hardware set that groups them in schedule
order.

An opening's hand is named from its outside, the secure or keyed side: with the door swinging
away from you it is ``LH`` with the hinges on the left and ``RH`` with them on the right; swinging
toward you it is reverse bevel, ``LHR`` or ``RHR``. The same door seen from its other side has the
opposite hand, reversed:

>>> handing("left", "away"), handing("right", "toward")
('LH', 'RHR')
>>> other_side("LH"), other_side("RHR")
('RHR', 'LH')

An opening is measured in mm, as the door's nominal size (width × height × thickness):

>>> o = Opening("101A", width_mm=915, height_mm=2134, fire_rating_min=90, handing="RHR",
...             hardware_set="03")
>>> o.size, o.fire_rated, o.swings
('915 × 2134 × 44.5 mm', True, 'toward')

Hardware items name a category, and a lock its function. A hardware set lists them in the order
a hardware schedule does, hanging devices first, whatever order they were given in:

>>> s = HardwareSet("03", (
...     Hardware("closer", grade=1, finish="689"),
...     Hardware("mortise-lock", function="storeroom", grade=1, finish="626"),
...     Hardware("hinge", quantity=3, grade=1, finish="652"),
... ))
>>> [item.category for item in s.ordered]
['hinge', 'mortise-lock', 'closer']
>>> s.function.name, s.free_egress, s.electrified
('Storeroom', True, False)

Finishes are found by their BHMA code or the older US code, where it names one finish:

>>> finish("US32D").slug, finish("626").us
('630', 'US26D')

Every row is a planning value, still to be checked against the standard it cites:

>>> category("exit-device").standard, category("exit-device").needs_validation
('ANSI/BHMA A156.3', True)
"""

from dataclasses import KW_ONLY, dataclass, field
from functools import cache
from typing import Literal

from .._frozen import read_only
from ..data import rows
from ..errors import ICTDesignError

__all__ = [
    "HANDINGS",
    "GROUPS",
    "MATERIALS",
    "FIRE_RATINGS_MIN",
    "DoorError",
    "Category",
    "LockFunction",
    "Finish",
    "Opening",
    "Hardware",
    "HardwareSet",
    "handing",
    "other_side",
    "category",
    "categories",
    "lock_function",
    "lock_functions",
    "finish",
    "finishes",
]

Hand = Literal["LH", "RH", "LHR", "RHR"]
HANDINGS: tuple[str, ...] = ("LH", "RH", "LHR", "RHR")
GROUPS = (
    "hanging",
    "securing",
    "operating",
    "closing",
    "protecting",
    "stopping",
    "sealing",
    "electrical",
)  # the order a hardware schedule lists a set's items in
MATERIALS = ("hollow-metal", "wood", "aluminum", "glass", "fiberglass", "other")
FIRE_RATINGS_MIN = (0, 20, 30, 45, 60, 90, 180)  # 0: not rated; needs validation (IBC 716)
OUTSIDE = ("free", "key", "locked", "electric")

_OTHER_SIDE = {"LH": "RHR", "RHR": "LH", "RH": "LHR", "LHR": "RH"}


class DoorError(ICTDesignError):
    """An opening, hardware item or set the library can't make sense of."""


def handing(hinge: Literal["left", "right"], swing: Literal["away", "toward"]) -> str:
    """The hand of a door seen from its outside (the secure or keyed side): which side its
    hinges are on, and whether it swings away from or toward the viewer."""
    if hinge not in ("left", "right"):
        raise DoorError(f"hinge must be 'left' or 'right', not {hinge!r}.")
    if swing not in ("away", "toward"):
        raise DoorError(f"swing must be 'away' or 'toward', not {swing!r}.")
    return ("L" if hinge == "left" else "R") + "H" + ("R" if swing == "toward" else "")


def other_side(hand: str) -> str:
    """The hand of the same door seen from its other side."""
    _check_hand(hand)
    return _OTHER_SIDE[hand]


def _check_hand(hand: str) -> None:
    if hand not in HANDINGS:
        raise DoorError(f"handing must be one of {', '.join(HANDINGS)}, not {hand!r}.")


# --- reference rows ----------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Category:
    """A kind of hardware item: where it goes in a set (``group``, ``order``), the standard it is
    made and graded to, and whether it needs power or reports to a controller."""

    slug: str
    name: str
    group: str
    order: int
    source: str
    standard: str = ""
    graded: bool = False
    lock: bool = False
    electrified: bool = False
    needs_validation: bool = False


@dataclass(frozen=True, slots=True)
class LockFunction:
    """What a lock does from each side: ``outside`` is ``free``, ``key``, ``locked`` or
    ``electric``; ``inside_free`` says the inside always opens."""

    slug: str
    name: str
    outside: str
    inside_free: bool
    source: str
    needs_validation: bool = False


@dataclass(frozen=True, slots=True)
class Finish:
    """A finish by its BHMA A156.18 code (``slug``), with the US code it replaces."""

    slug: str
    us: str
    name: str
    source: str
    needs_validation: bool = False


def _fields(row: dict, cls) -> dict:
    return {k: v for k, v in row.items() if k in cls.__slots__}


@cache
@read_only
def categories() -> dict[str, Category]:
    """Every hardware category, by slug, in schedule order."""
    found = [Category(**_fields(r, Category)) for r in rows("security_hardware", "category")]
    for c in found:
        if c.group not in GROUPS:
            raise DoorError(f"{c.slug}: group must be one of {', '.join(GROUPS)}.")
    found.sort(key=lambda c: (GROUPS.index(c.group), c.order))
    return {c.slug: c for c in found}


def category(slug: str) -> Category:
    """A hardware category by slug."""
    try:
        return categories()[slug]
    except KeyError:
        raise DoorError(
            f"No hardware category {slug!r}; choose from {', '.join(categories())}."
        ) from None


@cache
@read_only
def lock_functions() -> dict[str, LockFunction]:
    """Every lock function, by slug."""
    found = {}
    for r in rows("security_hardware", "function"):
        f = LockFunction(**_fields(r, LockFunction))
        if f.outside not in OUTSIDE:
            raise DoorError(f"{f.slug}: outside must be one of {', '.join(OUTSIDE)}.")
        found[f.slug] = f
    return found


def lock_function(slug: str) -> LockFunction:
    """A lock function by slug."""
    try:
        return lock_functions()[slug]
    except KeyError:
        raise DoorError(
            f"No lock function {slug!r}; choose from {', '.join(lock_functions())}."
        ) from None


@cache
@read_only
def finishes() -> dict[str, Finish]:
    """Every finish, by BHMA code."""
    return {r["slug"]: Finish(**_fields(r, Finish)) for r in rows("security_hardware", "finish")}


def finish(code: str) -> Finish:
    """A finish by its BHMA code (``626``) or its US code (``US26D``), where that names one."""
    code = str(code).strip().upper()
    if code in finishes():
        return finishes()[code]
    matches = [f for f in finishes().values() if f.us == code]
    if len(matches) == 1:
        return matches[0]
    if matches:
        raise DoorError(
            f"{code} is more than one BHMA finish ({', '.join(f.slug for f in matches)}); "
            "give the BHMA code."
        )
    raise DoorError(f"No finish {code!r}; choose from {', '.join(finishes())}.")


# --- openings and their hardware ---------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Opening:
    """A door opening, as a door schedule lists it: its ``tag``, the door's nominal size in mm,
    its ``leaves`` (1, or 2 for a pair, whose hand is the active leaf's), door and frame
    materials, fire rating in minutes (0 when not rated), hand, the spaces it opens from (its
    outside) and to, and the hardware set it takes."""

    tag: str
    _: KW_ONLY
    width_mm: float
    height_mm: float
    thickness_mm: float = 44.5  # 1-3/4 in, the common commercial door
    leaves: int = 1
    material: str = "hollow-metal"
    frame: str = "hollow-metal"
    fire_rating_min: int = 0
    handing: str = "RH"
    from_space: str = ""
    to_space: str = ""
    hardware_set: str = ""

    def __post_init__(self):
        if not str(self.tag).strip():
            raise DoorError("An opening needs a tag.")
        for name in ("width_mm", "height_mm", "thickness_mm"):
            if not getattr(self, name) > 0:
                raise DoorError(f"{self.tag}: {name} must be above 0.")
        if self.leaves not in (1, 2):
            raise DoorError(f"{self.tag}: leaves must be 1 or 2, not {self.leaves}.")
        for name in ("material", "frame"):
            if getattr(self, name) not in MATERIALS:
                raise DoorError(f"{self.tag}: {name} must be one of {', '.join(MATERIALS)}.")
        if self.fire_rating_min not in FIRE_RATINGS_MIN:
            raise DoorError(
                f"{self.tag}: fire_rating_min must be one of "
                f"{', '.join(map(str, FIRE_RATINGS_MIN))}, not {self.fire_rating_min}."
            )
        _check_hand(self.handing)

    @property
    def size(self) -> str:
        return f"{self.width_mm:g} × {self.height_mm:g} × {self.thickness_mm:g} mm"

    @property
    def fire_rated(self) -> bool:
        return self.fire_rating_min > 0

    @property
    def swings(self) -> str:
        """``away`` from or ``toward`` its outside."""
        return "toward" if self.handing.endswith("R") and len(self.handing) == 3 else "away"

    @property
    def hinge(self) -> str:
        """The side its hinges are on, seen from its outside."""
        return "left" if self.handing.startswith("L") else "right"


@dataclass(frozen=True, slots=True)
class Hardware:
    """One line of a hardware set: a ``quantity`` of a ``category``, with a lock ``function``
    for a lock or exit device, a BHMA ``grade`` (1 to 3) where the category is graded, a BHMA
    ``finish`` code, and the user's own ``product`` (maker and model) when one is chosen. An
    electrified locking item fails ``safe`` (unlocked without power) or ``secure`` (locked
    without power; the inside still opens). ``height_mm`` is the height of its operable part
    above the finished floor, for the accessibility checks."""

    category: str
    _: KW_ONLY
    quantity: int = 1
    function: str = ""
    grade: int | None = None
    finish: str = ""
    product: str = ""
    note: str = ""
    fail: str = ""  # "safe" or "secure", for an electrified locking item
    height_mm: float | None = None  # its operable part above the finished floor, where it matters

    def __post_init__(self):
        c = category(self.category)
        if self.fail not in ("", "safe", "secure"):
            raise DoorError(f"{self.category}: fail must be 'safe' or 'secure', not {self.fail!r}.")
        if self.height_mm is not None and not self.height_mm > 0:
            raise DoorError(f"{self.category}: height_mm must be above 0.")
        if self.fail and not c.electrified:
            raise DoorError(f"{self.category} is not electrified, so it has no fail mode.")
        if self.quantity < 1:
            raise DoorError(f"{self.category}: quantity must be at least 1.")
        if self.function:
            if not c.lock:
                raise DoorError(f"{self.category} takes no lock function.")
            lock_function(self.function)
        if self.grade is not None:
            if not c.graded:
                raise DoorError(f"{self.category} has no BHMA grade.")
            if self.grade not in (1, 2, 3):
                raise DoorError(f"{self.category}: grade must be 1, 2 or 3, not {self.grade}.")
        if self.finish:
            object.__setattr__(self, "finish", finish(self.finish).slug)

    @property
    def kind(self) -> Category:
        return category(self.category)


@dataclass(frozen=True, slots=True)
class HardwareSet:
    """A numbered hardware set: the items one or more openings take, listed in ``ordered`` as a
    hardware schedule lists them."""

    name: str
    items: tuple[Hardware, ...] = field(default_factory=tuple)
    note: str = ""
    fire_alarm_release: bool = False  # the fire alarm releases its electrified locks and holders

    def __post_init__(self):
        if not str(self.name).strip():
            raise DoorError("A hardware set needs a name.")
        object.__setattr__(self, "items", tuple(self.items))

    @property
    def ordered(self) -> tuple[Hardware, ...]:
        keys = list(categories())
        return tuple(sorted(self.items, key=lambda h: keys.index(h.category)))

    @property
    def locks(self) -> tuple[Hardware, ...]:
        """The items that lock or latch the door: locks, exit devices, magnetic locks."""
        return tuple(h for h in self.ordered if h.kind.lock)

    @property
    def function(self) -> LockFunction | None:
        """The function of the set's first lock that names one."""
        named = [h for h in self.locks if h.function]
        return lock_function(named[0].function) if named else None

    @property
    def free_egress(self) -> bool:
        """Every lock with a function opens from the inside without a key."""
        return all(lock_function(h.function).inside_free for h in self.locks if h.function)

    @property
    def electrified(self) -> bool:
        return any(h.kind.electrified for h in self.items)
