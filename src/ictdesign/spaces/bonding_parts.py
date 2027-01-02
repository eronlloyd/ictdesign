"""What a room's bonding is made of: its busbars, its bonding conductors, and the lugs, clamps and
taps at their ends, as assemblies with one bill of materials (#519 phase 6).

``occurrences(layout)`` reads the ``Busbar`` and ``Bond`` rows of ``Layout.bonding``
(``spaces.bonding``) and gives each one as a ``parts.assembly.Occurrence`` under its key in the
layout (``spaces.keys.item_key``):

* a busbar is a bar with its brackets, insulators and anchors;
* a bond is its conductor by length and size, a two-hole lug on the busbar, and what its other end
  takes: a lug on a rack, a panelboard or another busbar, a clamp on a tray or on building steel,
  a tap on a bonding backbone.

>>> from ictdesign.spaces.bonding import Bond, Busbar
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> room = Layout(Floor("TR 2", rect(0, 0, 3000, 3000)))
>>> room.bonding += [
...     Busbar("SBB-2", 200, 200),
...     Bond("PNL-2", "panel", "SBB-2", "Panel L2A", size="6 AWG", points=((200, 2200),)),
...     Bond("STL-2", "steel", "SBB-2", "Column C3", points=((1200, 200),), rise_m=1.5),
... ]
>>> for row in bom(room):
...     print(*row[:3])
1 each generic:bonding-busbar-sbb-600
4.5 m generic:bonding-conductor-6-awg
2 each generic:busbar-bracket
2 each generic:busbar-insulator
3 each generic:bonding-lug-two-hole
1 each generic:bonding-clamp-steel
4 each generic:busbar-anchor
6 each generic:bonding-bolt-set

A bond with no ``size`` counts as the smallest it may be, where ``data/bonding.toml`` gives one, and
otherwise as a conductor whose size is still to be chosen. ``check`` finds those, the bonds with no
length, and a busbar with more lugs than it has room for:

>>> check(room)
[]

What each thing takes is in ``data/assemblies_bonding.toml``, generic and to be confirmed
against the products a project buys.
"""

from __future__ import annotations

from collections import Counter
from functools import cache
from typing import TYPE_CHECKING, Any

from .. import data
from ..parts.assembly import AssemblyType, Line, Occurrence, PartType, Placement
from ..parts.assembly import bom as _bom
from ..precision import EPS
from ..problems import Problem
from .bonding import Bond, Busbar, bond_length_m, bonds, busbars, minimum_size
from .keys import item_key, unique_key

if TYPE_CHECKING:
    from .floor import Layout
    from .raised_floor_bonding import BondingGrid

__all__ = ["bom", "check", "lug_positions", "lugs_on", "occurrences"]

_LEAST = ("tbb", "panel", "steel", "rbc", "pathway")  # the kinds bonding.toml has a least size for


@cache
def _parts() -> dict[str, PartType]:
    return {r["slug"]: PartType(f"generic:{r['slug']}", r["name"], r["kind"], r["level"],
                                source=r["source"])
            for r in data.rows("assemblies_bonding", "part")}  # fmt: skip


@cache
def _lines(of: str) -> tuple[Line, ...]:
    return tuple(Line(_parts()[r["part"]], r["quantity"])
                 for r in data.rows("assemblies_bonding", "line") if r["of"] == of)  # fmt: skip


@cache
def _bars() -> dict[str, dict[str, Any]]:
    return {r["role"]: r for r in data.rows("assemblies_bonding", "bar")}


def _size(bond: Bond) -> str:
    """The size a bond counts as; empty when it is still to be chosen."""
    return bond.size or (minimum_size(bond.kind) if bond.kind in _LEAST else "")


def _conductor(size: str) -> PartType:
    if not size:
        return PartType("generic:bonding-conductor", "Bonding conductor, size to be chosen",
                        "conductor", unit="m", ifc_class="IfcCableSegment",
                        ifc_predefined="CONDUCTORSEGMENT")  # fmt: skip
    slug = size.lower().replace("/", "-").replace(" ", "-")
    return PartType(f"generic:bonding-conductor-{slug}", f"Bonding conductor, {size} copper",
                    "conductor", unit="m", ifc_class="IfcCableSegment",
                    ifc_predefined="CONDUCTORSEGMENT")  # fmt: skip


def _bar_type(bar: Busbar) -> AssemblyType:
    row = _bars()[bar.role]
    size = f"{bar.length_mm:g}"
    slug = f"bonding-busbar-{bar.role.lower()}-{size.replace('.', '-')}"
    words = "Primary" if bar.role == "PBB" else "Secondary"
    bare = PartType(f"generic:{slug}",
                    f"{words} bonding busbar, {size} x {row['height_mm']:g} x {row['thick_mm']:g} "
                    "mm copper", "busbar", ifc_class="IfcCableSegment",
                    ifc_predefined="BUSBARSEGMENT", source=row["source"])  # fmt: skip
    return AssemblyType(f"{bare.slug}-kit", f"{words} bonding busbar kit, {size} mm", "busbar-kit",
                        (Line(bare), *_lines(bar.role)))  # fmt: skip


def _ends(layout: Layout, bond: Bond) -> list[str]:
    """What a bond's two ends are, as the data names them."""
    grid = {b.tag for b in bonds(layout) if b.kind == "grid"}
    start = "end-grid" if bond.busbar in grid else "lug"
    far = f"end-{bond.kind}"
    return [start, far if _lines(far) else "lug"]


def _bond_type(layout: Layout, bond: Bond) -> AssemblyType:
    lines: list[Line] = []
    if (length := bond_length_m(layout, bond)) > EPS:
        lines.append(Line(_conductor(_size(bond)), length))
    for end in _ends(layout, bond):
        lines += _lines(end)
    return AssemblyType(item_key(bond), f"Bond {bond.tag}", "bond", tuple(lines))


def occurrences(layout: Layout, grid: BondingGrid | None = None) -> list[Occurrence]:
    """A room's busbars and bonds as placed assemblies.

    Parameters
    ----------
    layout
        The layout, with its busbars and bonds in ``bonding``.
    grid
        The bonding grid under its raised floor, for its conductor and its clamps. Its bonds are
        in the layout.

    Returns
    -------
    list[Occurrence]
        The busbars, then the bonds, then the grid.
    """
    used: set[str] = set()
    out = [Occurrence(unique_key(item_key(b), used), _bar_type(b), Placement(b.x_mm, b.y_mm))
           for b in busbars(layout)]  # fmt: skip
    where = {b.tag: Placement(b.x_mm, b.y_mm) for b in busbars(layout)}
    out += [Occurrence(unique_key(item_key(b), used), _bond_type(layout, b),
                       where.get(b.busbar, Placement())) for b in bonds(layout)]  # fmt: skip
    if grid is not None:
        clamp = PartType("generic:bonding-clamp-pedestal", "Pedestal clamp for two conductors",
                         "clamp", "accessory")  # fmt: skip
        mesh = AssemblyType("bonding-grid", "Bonding grid under the raised floor", "bonding-grid",
                            (Line(_conductor(grid.size), grid.length_m),
                             Line(clamp, len(grid.clamps))))  # fmt: skip
        out.append(Occurrence(unique_key("bonding-grid:1", used), mesh))
    return out


def bom(layout: Layout, grid: BondingGrid | None = None) -> list[tuple[Any, ...]]:
    """The bill of materials of a room's bonding.

    Parameters
    ----------
    layout
        The layout.
    grid
        The bonding grid under its raised floor, if it has one.

    Returns
    -------
    list[tuple]
        Its lines, as ``parts.assembly.bom`` gives them: quantity, unit, part, name and level.
        Conductor is the length on the plan and its rise, with nothing added for waste.
    """
    return _bom(occurrences(layout, grid))


def lug_positions(bar: Busbar) -> int:
    """How many two-hole lugs a busbar has room for, side by side.

    Parameters
    ----------
    bar
        The busbar.

    Returns
    -------
    int
        The number.
    """
    return int((bar.length_mm + EPS) // _bars()[bar.role]["lug_pitch_mm"])


def lugs_on(layout: Layout, bar: Busbar) -> int:
    """How many lugs the layout's bonds put on a busbar: one for each bond that starts there, and
    one for each that ends there.

    Parameters
    ----------
    layout
        The layout.
    bar
        The busbar.

    Returns
    -------
    int
        The number.
    """
    on = Counter(b.busbar for b in bonds(layout))
    on.update(b.to for b in bonds(layout) if _ends(layout, b)[1] == "lug")
    return on[bar.tag]


def check(layout: Layout) -> list[Problem]:
    """What keeps a room's bonding from being bought as it stands.

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    list[Problem]
        ``full`` for a busbar with more lugs than it has room for, ``length`` for a bond with no
        length and ``size`` for one whose size nobody chose (warnings). ``bonding.plan_check``
        finds what has no bond.
    """
    out: list[Problem] = []
    for bar in busbars(layout):
        have, want = lug_positions(bar), lugs_on(layout, bar)
        if want > have:
            out.append(Problem("full", f"{bar.tag} takes {want} lugs and has room for {have}: use "
                               "a longer busbar.", (bar.tag,),
                               source=_bars()[bar.role]["source"]))  # fmt: skip
    for b in bonds(layout):
        if bond_length_m(layout, b) <= EPS:
            out.append(Problem("length", f"{b.tag} has no length, so its conductor is not "
                               "counted: give it points or a rise.", (b.tag,),
                               "warning"))  # fmt: skip
        if not _size(b):
            out.append(Problem("size", f"{b.tag} has no size: choose its conductor.", (b.tag,),
                               "warning"))  # fmt: skip
    return out
