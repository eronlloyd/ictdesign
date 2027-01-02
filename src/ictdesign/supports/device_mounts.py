"""What holds the devices of audiovisual and security systems: boxes, brackets, poles, screws and
anchors, as assemblies with one bill of materials (#519 phase 6).

A ``Mount`` is a way to hold a device on a wall, a corner, a pole, a floor or a ceiling, with its
parts. ``mount`` reads one and ``usual`` picks the one a kind of device takes when nobody says:

>>> usual("scheduler").name
'Two-gang box in a wall'
>>> mount("camera-corner").on
'corner'

``room_mounts`` takes the devices, displays and loudspeakers of an A/V room, ``camera_mounts`` the
placed cameras of a security design, and ``mounted`` anything else, such as a card reader. Each
gives ``parts.assembly.Occurrence`` objects, placed where the device is, for
``parts.assembly.bom``:

>>> from ictdesign.parts.assembly import Placement, bom
>>> reader = mounted("reader:D-101", "reader", Placement(1200, 0, 1070))
>>> for row in bom([reader]):
...     print(*row[:4])
1 each generic:reader Reader
1 each generic:device-box-1g Device box, one gang
2 each generic:device-screw Device screw, No. 6-32
2 each generic:wall-anchor Wall anchor or lag screw

``display_interface`` gives the holes a display of a size usually has in its back, and
``check_display`` says when it is heavier than they are made for:

>>> display_interface(diagonal_in=75).pattern
'200 mm steps, from 200 x 200 mm'
>>> check_display("D-1", diagonal_in=27, weight_kg=30)[0].kind
'weight'

The mounts are in ``data/assemblies_mounts.toml``, generic and to be confirmed against the products
a project buys. They say nothing of what a wall or a ceiling can carry: that stays with the
structural engineer. Ceiling poles for cameras are in ``supports.poles``.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import cache
from typing import TYPE_CHECKING

from .. import data
from ..errors import ICTDesignError
from ..parts.assembly import AssemblyType, Line, Occurrence, PartType, Placement
from ..precision import EPS, fmt
from ..problems import Problem

if TYPE_CHECKING:
    from ..av.devices import Device
    from ..av.display import Display
    from ..av.rooms import Room
    from ..geometry.plan import Point
    from ..security.coverage import Placement as PlacedCamera

__all__ = ["Interface", "Mount", "MountError", "camera_mounts", "check_display",
           "display_interface", "mount", "mounted", "mounts", "room_mounts", "usual"]  # fmt: skip


class MountError(ICTDesignError):
    """A mount the library doesn't know."""


@dataclass(frozen=True, slots=True)
class Mount:
    """A way to hold a device: what it goes ``on`` (``wall``, ``corner``, ``pole``, ``ceiling``,
    ``ceiling-grid`` or ``floor``), what it ``holds`` (``device``, ``display``, ``camera`` or
    ``speaker``), its parts, and the kinds of device it is ``usual_for``."""

    slug: str
    name: str
    on: str
    holds: str
    lines: tuple[Line, ...]
    usual_for: tuple[str, ...] = ()
    source: str = ""


@dataclass(frozen=True, slots=True)
class Interface:
    """The holes in the back of a display: their ``pattern``, the ``screw`` and how many
    (``screws``), and the largest diagonal and most weight they are made for."""

    slug: str
    pattern: str
    screw: str
    screws: int
    max_diagonal_in: float
    max_weight_kg: float
    source: str


@cache
def mounts() -> tuple[Mount, ...]:
    """Every mount, in file order."""
    parts = {r["slug"]: PartType(f"generic:{r['slug']}", r["name"], r["kind"], r["level"],
                                 source=r["source"])
             for r in data.rows("assemblies_mounts", "part")}  # fmt: skip
    lines: dict[str, list[Line]] = {}
    for r in data.rows("assemblies_mounts", "line"):
        lines.setdefault(r["mount"], []).append(Line(parts[r["part"]], r["quantity"]))
    return tuple(Mount(r["slug"], r["name"], r["on"], r["holds"], tuple(lines[r["slug"]]),
                       tuple(r.get("usual_for", ())), r["source"])
                 for r in data.rows("assemblies_mounts", "mount"))  # fmt: skip


def mount(slug: str) -> Mount:
    """A mount by its slug.

    Parameters
    ----------
    slug
        Its slug, such as ``"camera-corner"``.

    Returns
    -------
    Mount
        The mount.

    Raises
    ------
    MountError
        No mount has this slug.
    """
    for m in mounts():
        if m.slug == slug:
            return m
    raise MountError(f"Unknown mount “{slug}”; one of {', '.join(m.slug for m in mounts())}.")


def usual(kind: str) -> Mount:
    """The mount a kind of device takes when nobody says which.

    Parameters
    ----------
    kind
        The kind: ``"reader"``, ``"camera"``, ``"display"``, ``"speaker"``, or a kind of
        ``av.devices``.

    Returns
    -------
    Mount
        The mount.

    Raises
    ------
    MountError
        No mount is usual for this kind.
    """
    for m in mounts():
        if kind in m.usual_for:
            return m
    have = ", ".join(k for m in mounts() for k in m.usual_for)
    raise MountError(f"No mount is usual for “{kind}”; name one, or use one of {have}.")


def mounted(key: str, kind: str, at: Placement = Placement(), *, how: str = "",  # noqa: B008 (frozen)
            name: str = "") -> Occurrence:  # fmt: skip
    """A device on its mount, as one placed assembly.

    Parameters
    ----------
    key
        Its key, such as ``"reader:D-101"``.
    kind
        What it is, in lowercase words joined by hyphens.
    at
        Where it is.
    how
        The slug of its mount; empty for the usual one of its kind.
    name
        What its kind is called in the bill; empty for the kind in words.

    Returns
    -------
    Occurrence
        The device and the parts that hold it.
    """
    m = mount(how) if how else usual(kind)
    words = name or kind.replace("-", " ").capitalize()
    device = PartType(f"generic:{kind}", words, kind)
    return Occurrence(key, AssemblyType(f"{kind}-on-{m.slug}", f"{words}: {m.name.lower()}",
                                        kind, (Line(device), *m.lines), source=m.source),
                      at)  # fmt: skip


def _how(name: str, chosen: Mapping[str, str]) -> str:
    return chosen.get(name, "")


def _named(names: Iterable[str], chosen: Mapping[str, str]) -> None:
    """Refuse a mount chosen for something that isn't there."""
    if lost := sorted(set(chosen) - set(names)):
        raise MountError(f"Nothing here is called {', '.join(lost)}.")


def room_mounts(room: Room, devices: Sequence[Device] = (), displays: Sequence[Display] = (),
                speakers: Mapping[str, Point] | None = None,
                how: Mapping[str, str] | None = None) -> list[Occurrence]:  # fmt: skip
    """The devices, displays and loudspeakers of an A/V room on their mounts.

    Parameters
    ----------
    room
        The room (``av.rooms``).
    devices
        Its panels, backboxes and floor boxes (``av.devices``).
    displays
        Its flat-panel displays (``av.display``). A projected image has no mount here.
    speakers
        Its ceiling loudspeakers, each name with its point on the plan.
    how
        The mount of each one that doesn't take its usual one, by name.

    Returns
    -------
    list[Occurrence]
        One for each, in the order given, at its middle on the plan and its bottom above the
        floor.

    Raises
    ------
    MountError
        ``how`` names something that isn't in the room, or a mount the library doesn't have.
    """
    chosen, spots = how or {}, speakers or {}
    panels = [d for d in displays if d.kind == "flat-panel"]
    _named([*(d.name for d in devices), *(d.name for d in panels), *spots], chosen)
    out = []
    for d in devices:
        if d.position is not None:
            at = Placement(*d.position)
        else:
            assert d.wall is not None  # a device with no position has a wall (av.devices)
            at = Placement(*room.wall(d.wall).point_at(d.offset_mm), d.bottom)
        out.append(mounted(f"av-device:{d.name}", d.kind, at, how=_how(d.name, chosen),
                           name=d.kind_info.name))  # fmt: skip
    for s in panels:
        wall = room.front if s.wall is None else room.wall(s.wall)
        along = wall.length_mm / 2 if s.offset_mm is None else s.offset_mm
        out.append(mounted(f"display:{s.name}", "display",
                           Placement(*wall.point_at(along), s.bottom_mm),
                           how=_how(s.name, chosen)))  # fmt: skip
    out += [mounted(f"speaker:{name}", "speaker", Placement(*p), how=_how(name, chosen),
                    name="Ceiling loudspeaker") for name, p in spots.items()]  # fmt: skip
    return out


def camera_mounts(cameras: Sequence[PlacedCamera],
                  how: Mapping[str, str] | None = None) -> list[Occurrence]:  # fmt: skip
    """The placed cameras of a security design on their mounts.

    Parameters
    ----------
    cameras
        The cameras (``security.coverage.Placement``).
    how
        The mount of each one that isn't on a wall arm, by its name.

    Returns
    -------
    list[Occurrence]
        One for each camera, at its point on the plan and its lens height.

    Raises
    ------
    MountError
        ``how`` names a camera that isn't there, or a mount the library doesn't have.
    """
    chosen = how or {}
    _named([c.name for c in cameras], chosen)
    return [mounted(f"camera:{c.name}", "camera", Placement(*c.at, c.mount.height_m * 1000,
                                                            c.facing_deg),
                    how=_how(c.name, chosen)) for c in cameras]  # fmt: skip


def display_interface(*, diagonal_in: float) -> Interface:
    """The mounting holes a display of a size usually has, by VESA's interface.

    Parameters
    ----------
    diagonal_in
        The display's diagonal.

    Returns
    -------
    Interface
        The holes. The maker's drawing of the display decides.

    Raises
    ------
    MountError
        The display is larger than the interfaces cover.
    """
    for r in data.rows("assemblies_mounts", "interface"):
        if diagonal_in <= r["max_diagonal_in"] + EPS:
            return Interface(**r)
    raise MountError(f"No interface is listed for a {diagonal_in:g} in display: use its "
                     "maker's own bracket.")  # fmt: skip


def check_display(name: str, *, diagonal_in: float, weight_kg: float) -> list[Problem]:
    """Whether a display is lighter than its mounting holes are made for.

    Parameters
    ----------
    name
        Its name.
    diagonal_in
        Its diagonal.
    weight_kg
        Its weight, without the bracket.

    Returns
    -------
    list[Problem]
        ``weight`` when it is heavier; empty when it is not.
    """
    i = display_interface(diagonal_in=diagonal_in)
    if weight_kg <= i.max_weight_kg + EPS:
        return []
    has, most = fmt(weight_kg, "weight_kg"), fmt(i.max_weight_kg, "weight_kg")
    return [Problem("weight", f"{name} weighs {has}; its usual holes ({i.pattern}) are made for "
                    f"{most}: use its maker's own bracket.", (name,), source=i.source)]  # fmt: skip
