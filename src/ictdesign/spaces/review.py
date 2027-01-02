"""One check of a whole layout: everything the library can check about it, and what was checked.

The library has a check for each part of a floor, each beside what it checks: outlets in
``cabling.horizontal``, trays in ``pathways.moves``, doors in ``planning.floor.doors``. ``review``
runs all that apply to a layout. It also says which ran and which didn't, so that no news from a
check that never ran isn't taken for good news.

>>> from ictdesign.spaces.floor import Floor, Layout, PlacedRack, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> layout = Layout(Floor("L1", rect(0, 0, 6000, 6000)))
>>> rack = Rack(rack_type("generic-4-post-42u"), name="R1")
>>> layout.racks.append(PlacedRack(rack, x_mm=5800, y_mm=2000))
>>> found = review(layout)
>>> print(found.problems[0])
error (floor): R1 is not wholly on the floor.
>>> [r.name for r in found.ran]
['floor']
>>> print(found.skipped[0])
bonding: The layout has no busbars or bonds.
"""

from collections.abc import Callable
from dataclasses import dataclass
from importlib import import_module
from typing import TYPE_CHECKING, Any

from ..errors import ICTDesignError
from ..problems import Problem

if TYPE_CHECKING:
    from .floor import Layout, Pathway

__all__ = ["Ran", "Review", "Skipped", "review"]


@dataclass(frozen=True, slots=True)
class Ran:
    """A check that ran: its ``name``, the ``function`` to call to run it alone, and what it
    found."""

    name: str
    function: str
    problems: tuple[Problem, ...] = ()


@dataclass(frozen=True, slots=True)
class Skipped:
    """A check that didn't run: its ``name``, the ``function`` to call to run it alone, and
    ``why``. ``needs`` says what the check needs that a layout doesn't hold; it is empty when the
    layout has nothing to check."""

    name: str
    function: str
    why: str
    needs: str = ""

    def __str__(self) -> str:
        return f"{self.name}: {self.why}"


@dataclass(frozen=True, slots=True)
class Review:
    """What a review of a layout found: the checks that ``ran``, each with its problems, and the
    ones that were ``skipped``, each with the reason."""

    ran: tuple[Ran, ...]
    skipped: tuple[Skipped, ...]

    @property
    def problems(self) -> list[Problem]:
        """Every problem found, errors first, each once."""
        seen: dict[tuple[str, str], Problem] = {}
        for r in self.ran:
            for p in r.problems:
                seen.setdefault((p.kind, p.message), p)
        return sorted(seen.values(), key=lambda p: not p.is_error)

    @property
    def ok(self) -> bool:
        """True when nothing found is an error. A check that was skipped found nothing, so look
        at ``skipped`` too."""
        return not any(p.is_error for r in self.ran for p in r.problems)

    def __str__(self) -> str:
        found = self.problems
        errors = sum(p.is_error for p in found)
        head = (f"{len(self.ran)} checks ran, {len(self.skipped)} skipped: "
                f"{_n(errors, 'error')}, {_n(len(found) - errors, 'warning')}")  # fmt: skip
        return "\n".join([head, *(str(p) for p in found)])


def _n(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


@dataclass(frozen=True, slots=True)
class _Check:
    """A check: its function, whether a layout has what it checks, what to say if it hasn't, and
    what the function needs that isn't in the layout, for a check to run by hand."""

    name: str
    function: str  # module.function, under ictdesign
    applies: Callable[["Layout"], Any]
    missing: str
    needs: str = ""


def _spaces(*kinds: str) -> Callable[["Layout"], bool]:
    return lambda layout: any(s.kind in kinds for s in layout.spaces)


def _keepouts(*kinds: str) -> Callable[["Layout"], bool]:
    return lambda layout: any(k.kind in kinds for k in layout.floor.keepouts)


def _carrier(pathway: "Pathway") -> str:
    """What carries the cables: "" where that can't be told, which the checks of trays report."""
    from ..pathways.components import carrier_of

    try:
        return carrier_of(pathway)[0]
    except ICTDesignError:
        return ""


def _carried_by(carrier: str) -> Callable[["Layout"], bool]:
    return lambda layout: any(_carrier(p) == carrier for p in layout.pathways)


def _pathways(layout: "Layout") -> bool:
    return bool(layout.pathways)


def _no(what: str) -> str:
    return f"The layout has no {what}."


_TELECOM = ("telecommunications-room", "equipment-room", "entrance-room",
            "telecommunications-enclosure")  # fmt: skip

# Every check of one layout. tests/test_review.py fails when one is written and isn't here.
_CHECKS = (
    _Check("floor", "spaces.floor_checks.check_layout", lambda layout: True, ""),
    _Check("bonding", "spaces.bonding.plan_check", lambda x: x.bonding, _no("busbars or bonds")),
    _Check("bonding-parts", "spaces.bonding_parts.check", lambda x: x.bonding,
           _no("busbars or bonds")),
    _Check("backboards", "spaces.backboards.check", lambda x: x.backboards, _no("backboards")),
    _Check("patching", "design.check_patching", lambda x: x.patch_cables or x.basis,
           _no("patch cables or editions it is held to")),
    _Check("containment", "spaces.containment.check_containment", lambda x: x.containment,
           _no("aisle containment")),
    _Check("entrance", "spaces.entrance.check", lambda x: x.entrance, _no("entrance facilities")),
    _Check("telecom-spaces", "spaces.sizing.check", _spaces(*_TELECOM),
           _no("telecommunications spaces")),
    _Check("doors", "planning.floor.doors.check_doors",
           lambda x: any(k.uses for k in x.floor.keepouts), _no("doors with a use")),
    _Check("areas", "planning.floor.areas.check_areas", _keepouts("reserved"),
           _no("reserved areas")),
    _Check("building-joints", "planning.floor.hall_joints.check_building_joints",
           lambda x: x.floor.joints, _no("expansion joints")),
    _Check("overhead", "planning.floor.overhead.check_overhead",
           lambda x: x.pathways or x.service_runs, _no("pathways or services")),
    _Check("fronts", "planning.floor.corridors.check_fronts",
           lambda x: x.pathways and any(p.group for p in x.racks), _no("trays over rows of racks")),
    _Check("supports", "pathways.components.check_supports", _pathways, _no("pathways")),
    _Check("tray-supports", "pathways.tray_supports.check",
           lambda x: any(p.held_by for p in x.pathways), _no("trays on wall arms or hangers")),
    _Check("fittings", "pathways.components.check_fittings", _pathways, _no("pathways")),
    _Check("tray-ends", "pathways.components.check_ends", _pathways, _no("pathways")),
    _Check("tray-widths", "pathways.components.check_widths", _pathways, _no("pathways")),
    _Check("waterfalls", "pathways.components.check_waterfalls", _pathways, _no("pathways")),
    _Check("power-trays", "pathways.components.check_power_trays",
           lambda x: any(p.service == "power" for p in x.pathways), _no("power pathways")),
    _Check("moves", "pathways.moves.check_moves", _pathways, _no("pathways")),
    _Check("joints", "pathways.joints.check_joints", _pathways, _no("pathways")),
    _Check("guide-lines", "pathways.guide_lines.check", lambda x: x.guide_lines,
           _no("guide lines")),
    _Check("raceways", "pathways.raceways.check", _carried_by("raceway"), _no("fiber raceways")),
    _Check("systems", "pathways.systems.check", lambda x: x.systems, _no("pathway systems")),
    _Check("services", "pathways.services.check_services", lambda x: x.service_runs,
           _no("busbars or pipes")),
    _Check("connections", "pathways.connections.check_connections",
           lambda x: x.connections or x.service_runs, _no("connections to cabinets")),
    _Check("horizontal-pathway", "pathways.drops.check",
           lambda x: x.pathway_items or (x.outlets and x.pathways),
           _no("drops, sleeves or pull boxes")),
    _Check("firestop", "pathways.firestop.check", lambda x: x.barriers, _no("rated barriers")),
    _Check("outlets", "cabling.horizontal.check", lambda x: x.outlets, _no("outlets")),
    _Check("devices", "cabling.devices.check", lambda x: x.devices or x.switches,
           _no("devices or access switches")),
    _Check("enclosures", "cabling.enclosures.check", lambda x: x.enclosures, _no("enclosures")),
    _Check("labels", "cabling.labels.check", lambda x: x.outlets, _no("outlets to label")),
    _Check("room-outlets", "cabling.room_outlets.check",
           lambda x: any(s.use for s in x.spaces), _no("rooms with a use")),
    _Check("serving", "cabling.serving.check", _spaces("work-area"), _no("work areas")),
    _Check("tenants", "cabling.tenants.check", lambda x: any(s.tenant for s in x.spaces),
           _no("tenants")),
    _Check("furniture", "cabling.work_areas.check", _spaces("work-area"), _no("work areas"),
           "the work areas its furniture makes"),
    _Check("j-hooks", "pathways.jhooks.check_hooks", _carried_by("jhook"), _no("J-hooks"),
           "the cables on each pathway"),
    _Check("conduit-supports", "pathways.conduit_supports.check_conduits", _carried_by("conduit"),
           _no("conduits"), "the cables in each conduit"),
    _Check("conduit-expansion", "pathways.conduit_supports.check_expansion",
           _carried_by("conduit"), _no("conduits"), "the coldest and warmest temperatures"),
    _Check("trapezes", "pathways.trapezes.check_trapezes", _pathways, _no("pathways"),
           "the weight of the cables on each pathway"),
    _Check("racking", "pathways.racking.check_racking", lambda x: x.racking, _no("racking"),
           "the weight of the cables on each pathway"),
    _Check("deliveries", "planning.floor.equipment.check_equipment", lambda x: x.racks,
           _no("racks"), "the loads to bring in and the doors they come through"),
)  # fmt: skip


def review(layout: "Layout") -> Review:
    """Check everything the library can check about a layout.

    A check runs when the layout has what it checks, with that check's usual rules. To use other
    rules, or to run a check that needs more than the layout, call its ``function`` yourself. A
    check that can't finish, such as one of a tray whose carrier has no such name, gives an error
    of the kind ``cannot-check``, and the others still run.

    Parameters
    ----------
    layout
        The layout. It isn't changed.

    Returns
    -------
    Review
        The checks that ran, with their problems, and the ones that were skipped, with the reason.
    """
    ran, skipped = [], []
    for c in _CHECKS:
        path, _, name = c.function.rpartition(".")
        function = f"ictdesign.{c.function}"
        if not c.applies(layout):
            skipped.append(Skipped(c.name, function, c.missing))
        elif c.needs:
            why = f"It needs {c.needs}: call {function}."
            skipped.append(Skipped(c.name, function, why, c.needs))
        else:
            check = getattr(import_module(f"ictdesign.{path}"), name)
            try:
                found = tuple(check(layout))
            except ICTDesignError as e:  # one bad part doesn't stop the other checks
                found = (Problem("cannot-check", f"The {c.name} check stopped: {e}"),)
            ran.append(Ran(c.name, function, found))
    return Review(tuple(ran), tuple(skipped))
