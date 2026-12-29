"""Which modules are stable, and which may still change.

Every public module is one or the other:

* A **stable** module keeps working. A name in it is only renamed or removed after a release in
  which the old name still works and warns with ``DeprecationWarning``.
* A **provisional** module may change in any release, with a line in the changelog.

``level`` answers for a module or for anything in one, so that a program or an agent can check
before it builds on a name:

>>> level("ictdesign.pathways.conduit")
'stable'
>>> level("ictdesign.planning.floor.search")
'provisional'

A name that starts with an underscore, or that a module leaves out of its ``__all__``, is
internal: it can change at any time, and has no level.
"""

from types import ModuleType
from typing import Any, Literal

from .errors import ICTDesignError

__all__ = ["Level", "StabilityError", "is_public", "level", "stable_modules"]

Level = Literal["stable", "provisional"]

# The stable modules by area; "." is the area's own module. tests/stable_api.txt lists what is in
# them. Adding a module here is a promise, so do it once its names have held for a release.
_STABLE = {
    "api": ".",
    "av": (
        "acoustics audio devices display drawings equipment loads microphones network problems "
        "rooms scheduling seating sightlines signal verify"
    ),
    "cabling": (
        "assemblies bends build cables catalog chain channels connections constructions "
        "crossconnect details devices dressing enclosures horizontal interconnects labels "
        "patching polarity racksheet splices splicing trace"
    ),
    "cli": ".",
    "copper": "interfaces media pinouts poe testing transmission",
    "design": ".",
    "draw": (
        ". anchors arrays chart cords diff drawing dxf equations families fans graph heat "
        "keynotes labels layout marks paginate pdf pens png route screens section shapes sheets "
        "specs states store styles svg symbols tags text transform transmittal"
    ),
    "errors": ".",
    "geometry": ". packing plan",
    "identifiers": ".",
    "ifc": ". guid mapping model read site view write",
    "lines": ".",
    "markups": ". read write",
    "mcp": ".",
    "network": (
        "clos cvt frontend ipam ipam.drawing ipam.netbox ipam.plan ipam.sites linkhealth netbox "
        "pon pon.budget pon.cabinets pon.classes pon.draw pon.odn pon.planner pon.pol "
        "pon.schedules pon.testing pon.text pon.tree rail roadm subnet topology wireless.antennas "
        "wireless.bands wireless.coverage wireless.das wireless.erces wireless.heatmap "
        "wireless.materials wireless.passives wireless.placement wireless.problems "
        "wireless.propagation wireless.rf wireless.rfof wireless.wifi"
    ),
    "optical": (
        "budget components dispersion ethernet filters grid interfaces media osnr otdr otdr.draw "
        "testing transceivers"
    ),
    "parts": "assembly formfactors joins plugs specifications",
    "pathways": (
        "assemblies components conduit detail drops ductbank elevation firestop microtrench pull "
        "routing sizes systems tray"
    ),
    "planning": ". case fit graphs modules reference sweep",
    "power": "ampacity batteries circuits conductors dc fmp netbox ocp phases podl poe ups",
    "precision": ".",
    "problems": ".",
    "refsheets": ". data door_wired form_factors layout pon subnetting",
    "routing": ". assign bends graph horizontal rules search views",
    "schematic": ". av elements legend models power rf schematic telecom wiring",
    "security": (
        "access analysis coverage doors egress elevations fit lighting lock_power locks perimeter "
        "products recording riser schedule sheets video wiring"
    ),
    "serialize": ".",
    "spaces": (
        "backbone bonding capacity clearances cooling entrance floor floor_capacity floor_plan "
        "hall keys netbox rack_views rackbuild racks routes sizing survey walls"
    ),
    "stability": ".",
    "units": ".",
}


class StabilityError(ICTDesignError):
    """A name that isn't a public part of the library."""


def stable_modules() -> tuple[str, ...]:
    """The full names of the stable modules, in order.

    Examples
    --------
    >>> "ictdesign.units" in stable_modules()
    True
    """
    return tuple(sorted(f"ictdesign.{area}" if name == "." else f"ictdesign.{area}.{name}"
                        for area, names in _STABLE.items() for name in names.split()))  # fmt: skip


_STABLE_MODULES = frozenset(stable_modules())


def is_public(module: ModuleType, name: str) -> bool:
    """Whether ``name`` is a public part of ``module``: it is in the module's ``__all__`` or,
    where the module has none, it is defined there without a leading underscore.

    Examples
    --------
    >>> from ictdesign import units
    >>> is_public(units, "mm_to_in"), is_public(units, "Decimal")
    (True, False)
    """
    if name.startswith("_") or not hasattr(module, name):
        return False
    listed = getattr(module, "__all__", None)
    if listed is not None:
        return name in listed
    thing = getattr(module, name)
    if isinstance(thing, ModuleType):
        return False
    return getattr(thing, "__module__", module.__name__) == module.__name__


def level(thing: Any) -> Level:
    """How firm a part of the library is: ``"stable"`` or ``"provisional"``.

    Parameters
    ----------
    thing : module, class, function or str
        What to look up. A string is a module's full name, or a name in a module, such as
        ``"ictdesign.units.mm_to_in"``.

    Returns
    -------
    str
        ``"stable"`` or ``"provisional"``.

    Raises
    ------
    StabilityError
        If it isn't a public part of the library.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Layout
    >>> level(Layout)
    'stable'
    """
    import importlib

    if isinstance(thing, ModuleType):
        name = thing.__name__
    elif isinstance(thing, str):
        name = thing
    else:
        name = f"{getattr(thing, '__module__', '')}.{getattr(thing, '__qualname__', '')}"
    parts = name.split(".")
    if parts[0] != "ictdesign" or any(p.startswith("_") for p in parts[1:]):
        raise StabilityError(f"{name!r} isn't a public part of ictdesign.")
    for n in range(len(parts), 0, -1):
        path = ".".join(parts[:n])
        try:
            module = importlib.import_module(path)
        except ModuleNotFoundError as e:
            if e.name is not None and not path.startswith(e.name):
                raise  # an optional extra is missing
            continue
        rest = parts[n:]
        if rest and not is_public(module, rest[0]):
            raise StabilityError(f"{path} has no public name {rest[0]!r}.")
        return "stable" if path in _STABLE_MODULES else "provisional"
    raise StabilityError(f"{name!r} isn't a public part of ictdesign.")
