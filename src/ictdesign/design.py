"""A design as one versioned document: its spaces, the racks in them, their devices and the
cables between their ports.

A ``Design`` is plain data that ``serialize`` writes as JSON (format ``ictdesign.design``,
with a JSON Schema), so a design can be saved, diffed, sent to an agent and read back. Racks
and devices name their types by slug (``racks.rack_types``, ``racks.device_types``), and
each cable is the line ``cabling.patching`` reads (``FP-A1 1-2 to FP-A2 1-2,
lc-lc-duplex-om4-2m``), so the document stays short and every part of it is something a
person can read:

>>> d = Design("Level 1")
>>> d = add_space(d, "TR-1", kind="telecommunications-room")
>>> d = add_rack(d, "A", "generic-4-post-42u", space="TR-1")
>>> d = place(d, "A", "fiber-enclosure-1u", 40, name="FP-A1")
>>> d = place(d, "A", "fiber-enclosure-1u", 38, name="FP-A2")
>>> d = connect(d, "FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m")
>>> d.revision, check(d)
(6, [])
>>> print(to_text(d))
cross-connect Level 1
rack A, generic-4-post-42u
U40 FP-A1, fiber-enclosure-1u
U38 FP-A2, fiber-enclosure-1u
FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m

Each edit (``add_space``, ``add_rack``, ``place``, ``move``, ``connect``, ``disconnect``,
``remove_space``, ``remove_rack``, ``remove_device``, ``add_basis``, ``remove_basis``) returns
a new design one ``revision`` on, and leaves the old one as it was; an edit that can't apply
(a rack that isn't there, a name taken twice) raises ``DesignError``. ``check`` reads the
design as the cross-connect text ``to_text`` writes, with ``racks.rack_report`` and the plant's
checks, and returns each problem at its ``path`` in the document, so a fix can go straight to
the field:

>>> [p] = check(connect(d, "FP-A2 3 to FP-A1 3, lc-lc-duplex-om4-2m"))
>>> p.path, p.message
('cables[1]', 'The cable has 2 plugs on end A but lands on 1 port.')
>>> p.hint
'Land it on 2 ports, as 3-4.'

``add_basis`` pins the design to the edition of a code or standard it is held to, with the
release of the rows it was checked against (``ictdesign.references``), so a newer edition
never changes what an older design has to meet; ``check`` warns about a pin that needs a look:

>>> d = add_basis(d, "nfpa-70", edition="2023", reason="The edition the state has adopted")
>>> d.basis[0].id, d.basis[0].reason, check(d)
('nfpa-70:2023', 'The edition the state has adopted', [])

A design has no places on a floor. Where a room is laid out as well (``spaces.floor.Layout``), the
design is a short view of it: ``from_layout`` writes its racks, devices and patch cables as a
design, and ``into_layout`` puts a design's changes back, keeping all the design doesn't show.

``from_text`` reads a cross-connect's text into a design, and ``cross_connect`` gives the
``patching.CrossConnect`` to draw.
"""

import re
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal

from .errors import ICTDesignError
from .lines import LineError, next_name
from .problems import Problem as BaseProblem
from .references import Basis

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .cabling.patching import CrossConnect
    from .spaces.floor import Layout, PlacedRack
    from .spaces.racks import Device, DeviceType, RackType


__all__ = [
    "Basis", "Change", "Design", "DesignError", "DeviceRef", "Problem", "RackRef", "Space",
    "add_basis", "add_rack", "add_space", "check", "check_patching", "compare", "connect",
    "cross_connect", "disconnect", "extract", "from_layout", "from_text", "insert",
    "into_layout", "move", "place", "remove_basis", "remove_device", "remove_rack",
    "remove_space", "swap_device", "to_text",
]  # fmt: skip


class DesignError(ICTDesignError):
    """An edit that can't apply to the design: something it names isn't there, or a name it
    gives is taken."""


@dataclass(frozen=True, slots=True)
class Space:
    """A room or area that holds racks: its ``name`` and its ``kind``, one of
    ``spaces.floor.SPACE_KINDS`` (``telecommunications-room``, ``equipment-room``, ``mda``…)."""

    name: str
    kind: str = "telecommunications-room"


@dataclass(frozen=True, slots=True)
class DeviceRef:
    """A device in a rack: its ``device_type`` slug, the unit its bottom sits in (None for a
    device off the rails, such as a 0U PDU), its face and its name."""

    device_type: str
    position: float | None
    face: Literal["front", "rear"] = "front"
    name: str = ""


@dataclass(frozen=True, slots=True)
class RackRef:
    """A rack: its ``name``, its ``rack_type`` slug, the ``space`` it stands in, an optional
    power budget and its devices, in the order they were placed."""

    name: str
    rack_type: str
    space: str = ""
    power_budget_w: float | None = None
    devices: tuple[DeviceRef, ...] = ()


@dataclass(frozen=True, slots=True)
class Design:
    """A design: its ``name``, its ``revision`` (one more after every edit), its spaces, its
    racks and its cables, each a ``cabling.patching`` cable line; and its ``basis``, the
    editions of the codes and standards it is held to."""

    name: str = ""
    revision: int = 1
    spaces: tuple[Space, ...] = ()
    racks: tuple[RackRef, ...] = ()
    cables: tuple[str, ...] = ()
    basis: tuple[Basis, ...] = ()


@dataclass(frozen=True, slots=True)
class Problem(BaseProblem):
    """One thing ``check`` found: the library's ``ictdesign.problems.Problem``, with the
    ``path`` of the part of the document it is about (``racks[0].devices[2]``, ``cables[1]``),
    and, for a line that does not read, its ``text``, the ``span`` of the words in it and a
    ``hint``."""

    refs: tuple[str, ...] = ()
    path: str = ""
    text: str = ""
    span: tuple[int, int] | None = None
    hint: str = ""


# --- edits -------------------------------------------------------------------------------------


def _next(design: Design, **changes) -> Design:
    return replace(design, revision=design.revision + 1, **changes)


def _rack_index(design: Design, name: str) -> int:
    for i, r in enumerate(design.racks):
        if r.name == name:
            return i
    raise DesignError(f"No rack “{name}”; the racks are "
                      f"{', '.join(r.name for r in design.racks) or 'none yet'}.")  # fmt: skip


def _device_index(design: Design, name: str) -> tuple[int, int]:
    for i, r in enumerate(design.racks):
        for j, dev in enumerate(r.devices):
            if dev.name == name:
                return i, j
    raise DesignError(f"No device named “{name}”.")


def _name(name: str, what: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise DesignError(f"A {what} needs a name.")
    if '"' in name or "\n" in name or name != name.strip():
        raise DesignError(f"“{name}”: a {what}'s name has no quotes, line breaks or spaces "
                          "at its ends.")  # fmt: skip
    return name


def add_space(design: Design, name: str, *, kind: str = "telecommunications-room") -> Design:
    """The design with a new space.

    Parameters
    ----------
    design
        The design.
    name
        The space's name.
    kind
        The kind of space.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        The name is taken or not valid, or the kind is unknown.
    """
    from .spaces.floor import SPACE_KINDS

    _name(name, "space")
    if any(s.name == name for s in design.spaces):
        raise DesignError(f"There is a space “{name}” already.")
    if kind not in SPACE_KINDS:
        raise DesignError(f"“{kind}” is not a kind of space; use one of "
                          f"{', '.join(SPACE_KINDS)}.")  # fmt: skip
    return _next(design, spaces=(*design.spaces, Space(name, kind)))


def add_rack(design: Design, name: str, rack_type: str, *, space: str = "",
             power_budget_w: float | None = None) -> Design:  # fmt: skip
    """The design with a new, empty rack, in ``space`` if given (it must be there).

    Parameters
    ----------
    design
        The design.
    name
        The rack's name.
    rack_type
        The rack type's slug.
    space
        The space it stands in.
    power_budget_w
        Its power budget.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        The name is taken or not valid, or the space is not there.
    """
    _name(name, "rack")
    if any(r.name == name for r in design.racks):
        raise DesignError(f"There is a rack “{name}” already.")
    if space and not any(s.name == space for s in design.spaces):
        raise DesignError(f"No space “{space}”: add it first.")
    rack = RackRef(name, rack_type, space, power_budget_w)
    return _next(design, racks=(*design.racks, rack))


def place(design: Design, rack: str, device_type: str, position: float | None, *,
          face: Literal["front", "rear"] = "front", name: str = "") -> Design:  # fmt: skip
    """The design with a device placed in a rack, its bottom in unit ``position``.

    Parameters
    ----------
    design
        The design.
    rack
        The rack's name.
    device_type
        The device type's slug.
    position
        The unit of its bottom; None for unracked.
    face
        ``front`` or ``rear``.
    name
        The device's name.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        The rack is not there, or the name is taken or not valid.
    """
    i = _rack_index(design, rack)
    if name:
        _name(name, "device")
        if any(dev.name == name for r in design.racks for dev in r.devices):
            raise DesignError(f"There is a device “{name}” already.")
    r = design.racks[i]
    r = replace(r, devices=(*r.devices, DeviceRef(device_type, position, face, name)))
    return _next(design, racks=(*design.racks[:i], r, *design.racks[i + 1 :]))


def move(design: Design, device: str, position: float | None, *, rack: str = "",
         face: Literal["front", "rear"] | None = None) -> Design:  # fmt: skip
    """The design with a named device moved to ``position``, on ``face`` and into ``rack``
    when given.

    Parameters
    ----------
    design
        The design.
    device
        The device's name.
    position
        The unit of its bottom; None for unracked.
    rack
        The rack to move it into; its own by default.
    face
        ``front`` or ``rear``; its own by default.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        The device or rack is not there.
    """
    i, j = _device_index(design, device)
    dev = design.racks[i].devices[j]
    dev = replace(dev, position=position, face=face or dev.face)
    racks = list(design.racks)
    racks[i] = replace(racks[i], devices=tuple(d for k, d in enumerate(racks[i].devices)
                                               if k != j))  # fmt: skip
    k = _rack_index(design, rack) if rack else i
    racks[k] = replace(racks[k], devices=(*racks[k].devices, dev) if k != i else
                       (*racks[i].devices[:j], dev, *racks[i].devices[j:]))  # fmt: skip
    return _next(design, racks=tuple(racks))


_LINE = re.compile(r'^[^\n"|#]*(?:"[^"\n]*"[^\n"|]*)*$')


def connect(design: Design, line: str) -> Design:
    """The design with a cable, as the ``cabling.patching`` line for it. ``check`` reads the
    line; an edit only refuses one that is not a single line.

    Parameters
    ----------
    design
        The design.
    line
        The cable's ``cabling.patching`` line.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        The text is not a single line.
    """
    line = line.strip() if isinstance(line, str) else line
    if not isinstance(line, str) or not line or not _LINE.match(line):
        raise DesignError("A cable is one line, as FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m "
                          "(no line breaks, # or | outside quotes).")  # fmt: skip
    return _next(design, cables=(*design.cables, line))


def disconnect(design: Design, cable: int) -> Design:
    """The design without the cable at index ``cable`` of ``design.cables``.

    Parameters
    ----------
    design
        The design.
    cable
        The cable's index.

    Returns
    -------
    Design
        The new design.
    """
    if not isinstance(cable, int) or not 0 <= cable < len(design.cables):
        raise DesignError(f"No cable {cable}; the design has {len(design.cables)}, "
                          "numbered from 0.")  # fmt: skip
    return _next(design, cables=design.cables[:cable] + design.cables[cable + 1 :])


def swap_device(design: Design, device: str, device_type: str) -> Design:
    """The design with another type for a named device, in the same units and on the same face. The
    cables that don't fit its ports are taken out: ``compare`` lists them.

    >>> d = from_text('''
    ... rack A, generic-4-post-42u
    ... U40 PP-1, patch-panel-24-1u
    ... U38 SW-1, switch-48-1u
    ... PP-1 1 to SW-1 interface 1, cat6a, 1 m
    ... ''')
    >>> len(swap_device(d, "SW-1", "switch-48-poe-1u").cables)
    1
    >>> len(swap_device(d, "PP-1", "fiber-enclosure-1u").cables)
    0

    Parameters
    ----------
    design
        The design.
    device
        The device's name.
    device_type
        The slug of the new type.

    Returns
    -------
    Design
        The new design. ``check`` says if the new device needs units that are taken.

    Raises
    ------
    DesignError
        No device has that name, or there is no such type.
    LineError
        The design's text does not read.
    """
    from .cabling.connections import Cable, Plant
    from .cabling.patching import fits
    from .spaces.racks import device_types

    if device_type not in device_types():
        raise DesignError(f"There is no device type “{device_type}”.")
    i, j = _device_index(design, device)
    r = design.racks[i]
    new = replace(r.devices[j], device_type=device_type)
    r = replace(r, devices=(*r.devices[:j], new, *r.devices[j + 1 :]))
    after = _next(design, racks=(*design.racks[:i], r, *design.racks[i + 1 :]))
    was = cross_connect(design).plant
    plant = Plant({**was.devices, device: device_types()[device_type]}, [])

    def stays(c: Cable) -> bool:
        ends = {t.device for t in (*c.a_terminations, *c.b_terminations)}
        return device not in ends or fits(plant, c)

    kept = (line for line, c in zip(design.cables, was.cables, strict=True) if stays(c))
    return replace(after, cables=tuple(kept))


def extract(design: Design, racks: Iterable[str]) -> Design:
    """Some racks as a design of their own, with what is in them and the cables that stay among
    them, to keep and ``insert`` again.

    Parameters
    ----------
    design
        The design.
    racks
        The names of the racks.

    Returns
    -------
    Design
        The piece, at its first revision.

    Raises
    ------
    DesignError
        A rack is not there.
    LineError
        The design's text does not read.
    """
    from .cabling.patching import describe_cable

    held = tuple(replace(design.racks[_rack_index(design, n)], space="") for n in racks)
    inside = {d.name for r in held for d in r.devices}
    cables = (c for c in cross_connect(design).plant.cables
              if {t.device for t in (*c.a_terminations, *c.b_terminations)} <= inside)  # fmt: skip
    return Design(racks=held, cables=tuple(map(describe_cable, cables)))


def insert(design: Design, piece: Design, racks: Mapping[str, str] | None = None) -> Design:
    """The design with the racks of a piece that ``extract`` made, what is in them, and their
    cables. Devices keep their names, or get the next free ones.

    >>> d = from_text('''
    ... rack A, generic-4-post-42u
    ... U40 PP-1, patch-panel-24-1u
    ... U38 SW-1, switch-48-1u
    ... PP-1 1 to SW-1 interface 1, cat6a, 1 m
    ... ''')
    >>> print(to_text(insert(d, extract(d, ["A"]), {"A": "B"})))
    rack A, generic-4-post-42u
    U40 PP-1, patch-panel-24-1u
    U38 SW-1, switch-48-1u
    rack B, generic-4-post-42u
    U40 PP-2, patch-panel-24-1u
    U38 SW-2, switch-48-1u
    PP-1 1 to SW-1 interface 1, cat6a, 1 m
    PP-2 1 to SW-2 interface 1, cat6a, 1 m

    Parameters
    ----------
    design
        The design.
    piece
        The racks to put in.
    racks
        New names for them. One that isn't given keeps its name.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        The name of a rack is taken or not valid.
    LineError
        The piece's text does not read.
    """
    from .cabling.patching import describe_cable

    taken = {d.name for r in design.racks for d in r.devices}
    names: dict[str, str] = {}
    for d in (d for r in piece.racks for d in r.devices if d.name):
        names[d.name] = next_name(d.name, taken) if d.name in taken else d.name
        taken.add(names[d.name])
    out, called = list(design.racks), dict(racks or {})
    for r in piece.racks:
        name = _name(called.get(r.name, r.name), "rack")
        if any(name == o.name for o in out):
            raise DesignError(f"There is a rack “{name}” already.")
        devices = tuple(replace(d, name=names.get(d.name, "")) for d in r.devices)
        out.append(replace(r, name=name, space="", devices=devices))

    def of(ends: tuple) -> tuple:
        return tuple(replace(t, device=names.get(t.device, t.device)) for t in ends)

    cables = (describe_cable(replace(c, a_terminations=of(c.a_terminations),
                                     b_terminations=of(c.b_terminations)))
              for c in cross_connect(piece).plant.cables)  # fmt: skip
    return _next(design, racks=tuple(out), cables=(*design.cables, *cables))


def remove_space(design: Design, name: str) -> Design:
    """The design without an empty space.

    Parameters
    ----------
    design
        The design.
    name
        The space's name.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        No space has that name, or it holds racks.
    """
    if not any(s.name == name for s in design.spaces):
        raise DesignError(f"No space “{name}”.")
    if held := [r.name for r in design.racks if r.space == name]:
        raise DesignError(f"Space “{name}” holds racks {', '.join(held)}: remove or move "
                          "them first.")  # fmt: skip
    return _next(design, spaces=tuple(s for s in design.spaces if s.name != name))


def remove_rack(design: Design, name: str) -> Design:
    """The design without a rack and its devices; cables to them stay, for ``check`` to
    report, until they are disconnected.

    Parameters
    ----------
    design
        The design.
    name
        The rack's name.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        No rack has that name.
    """
    i = _rack_index(design, name)
    return _next(design, racks=design.racks[:i] + design.racks[i + 1 :])


def remove_device(design: Design, name: str) -> Design:
    """The design without a named device.

    Parameters
    ----------
    design
        The design.
    name
        The device's name.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        No device has that name.
    """
    i, j = _device_index(design, name)
    r = design.racks[i]
    r = replace(r, devices=r.devices[:j] + r.devices[j + 1 :])
    return _next(design, racks=(*design.racks[:i], r, *design.racks[i + 1 :]))


def add_basis(design: Design, reference: str | Basis, *, edition: str = "",
              reason: str = "") -> Design:  # fmt: skip
    """The design pinned to an edition of a code or standard.

    Parameters
    ----------
    design
        The design.
    reference
        The document's slug (``nfpa-70``), pinned with the library's list of editions and its
        provisions; or a pin already made, such as ``references.pin`` gives for a project's
        own documents.
    edition
        The edition; the current one by default.
    reason
        Why that edition, such as who adopted it.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        The design has a pin to that document already, or the edition isn't known.
    """
    from .data import DataError
    from .references import pin

    if isinstance(reference, Basis):
        if edition or reason:
            raise DesignError("A pin already made has its own edition and reason.")
        new = reference
    else:
        try:
            new = pin(reference, edition, reason=reason)
        except DataError as e:
            raise DesignError(str(e)) from None
    if held := next((b for b in design.basis if b.reference == new.reference), None):
        raise DesignError(f"The design is already pinned to {held.id}; remove that first.")
    return _next(design, basis=(*design.basis, new))


def remove_basis(design: Design, reference: str) -> Design:
    """The design without its pin to a document.

    Parameters
    ----------
    design
        The design.
    reference
        The document's slug.

    Returns
    -------
    Design
        The new design.

    Raises
    ------
    DesignError
        The design has no pin to it.
    """
    if not any(b.reference == reference for b in design.basis):
        raise DesignError(f"The design has no pin to “{reference}”.")
    return _next(design, basis=tuple(b for b in design.basis if b.reference != reference))


# --- text --------------------------------------------------------------------------------------


_BARE = re.compile(r"^[^,|\"#]*[^,|\"#\s]$")


def _quoted(value: str) -> str:
    """A name as a line writes it: in quotes when it holds a comma, ``|`` or ``#``."""
    return value if _BARE.match(value) and value == value.strip() else f'"{value}"'


def _slug(kind, table: dict, what: str) -> str:
    if kind.slug and table.get(kind.slug) == kind:
        return kind.slug
    raise DesignError(f"{kind.model} is not a generic {what}, so a design can't name it.")


def _lines(design: Design) -> list[tuple[str, str]]:
    """Each line of the cross-connect text with the path it comes from."""
    out = [(f"cross-connect {_quoted(design.name)}", "name")] if design.name else []
    for i, r in enumerate(design.racks):
        head = f"rack {_quoted(r.name)}, {r.rack_type}" if r.name else f"rack {r.rack_type}"
        if r.power_budget_w is not None:
            w = r.power_budget_w
            head += f", power {w / 1000:g} kW" if w >= 1000 else f", power {w:g} W"
        out.append((head, f"racks[{i}]"))
        for j, dev in enumerate(r.devices):
            where = "0U" if dev.position is None else f"U{dev.position:g}"
            face = " rear" if dev.face == "rear" else ""
            name = f"{_quoted(dev.name)}, " if dev.name else ""
            out.append((f"{where}{face} {name}{dev.device_type}", f"racks[{i}].devices[{j}]"))
    out += [(c, f"cables[{k}]") for k, c in enumerate(design.cables)]
    return out


def to_text(design: Design) -> str:
    """The design as a cross-connect's text (``cabling.patching``): its name, each rack and
    its devices, then the cables. Spaces are not part of the text.

    Parameters
    ----------
    design
        The design.

    Returns
    -------
    str
        The text.
    """
    return "\n".join(t for t, _ in _lines(design))


def from_text(text: str, *, name: str = "") -> Design:
    """A design from a cross-connect's text (``cabling.patching``), which must read; ``name``
    overrides the text's own. Raises ``LineError`` for the text's first problem.

    Parameters
    ----------
    text
        The cross-connect's text.
    name
        The design's name; the text's own by default.

    Returns
    -------
    Design
        The design.

    Raises
    ------
    LineError
        The text does not read.
    """
    from .cabling import patching
    from .spaces.racks import device_types, rack_types

    xc = patching.parse(text)
    racks = tuple(
        RackRef(r.name, _slug(r.rack_type, rack_types(), "rack type"), "", r.power_budget_w,
                tuple(DeviceRef(_slug(d.device_type, device_types(), "device type"),
                                d.position, d.face, d.name) for d in r.devices))
        for r in xc.racks
    )  # fmt: skip
    cables = tuple(patching.describe_cable(c) for c in xc.plant.cables)
    return Design(name or xc.name, 1, (), racks, cables)


def cross_connect(design: Design) -> "CrossConnect":
    """The design's ``cabling.patching.CrossConnect``, to draw (``.drawing()``) or to export.
    Raises ``LineError`` for its first problem.

    Parameters
    ----------
    design
        The design.

    Returns
    -------
    CrossConnect
        The cross-connect.

    Raises
    ------
    LineError
        The design's text does not read.
    """
    from .cabling import patching

    return patching.parse(to_text(design))


# --- checks ------------------------------------------------------------------------------------


def _structure(design: Design) -> list[Problem]:
    """What keeps the document from being read as text: names, cable lines and spaces."""
    from .spaces.floor import SPACE_KINDS

    out: list[Problem] = []

    def add(kind: str, message: str, path: str, hint: str = "") -> None:
        out.append(Problem(kind, message, (path,), path=path, hint=hint))

    seen: set[str] = set()
    for i, s in enumerate(design.spaces):
        if s.name in seen:
            add("name", f"Two spaces are named “{s.name}”.", f"spaces[{i}]", "Name them apart.")
        seen.add(s.name)
        if s.kind not in SPACE_KINDS:
            add("space", f"“{s.kind}” is not a kind of space.", f"spaces[{i}].kind",
                f"Use one of {', '.join(SPACE_KINDS)}.")  # fmt: skip
    racks: set[str] = set()
    for i, r in enumerate(design.racks):
        try:
            _name(r.name, "rack")
        except DesignError as e:
            add("name", str(e), f"racks[{i}].name")
        if r.name in racks:
            add("name", f"Two racks are named “{r.name}”.", f"racks[{i}]", "Name them apart.")
        racks.add(r.name)
        if r.space and r.space not in seen:
            add("space", f"Rack {r.name} stands in “{r.space}”, which is not a space of the "
                "design.", f"racks[{i}].space",
                "Add the space, or name one that is there.")  # fmt: skip
        for j, dev in enumerate(r.devices):
            if dev.name:
                try:
                    _name(dev.name, "device")
                except DesignError as e:
                    add("name", str(e), f"racks[{i}].devices[{j}].name")
    for k, c in enumerate(design.cables):
        if not c.strip() or not _LINE.match(c):
            add("line", "A cable is one line, with no line breaks, # or | outside quotes.",
                f"cables[{k}]")  # fmt: skip
    return out


def _from_line(e: LineError, paths: list[str]) -> Problem:
    n = getattr(e, "line", None)
    path = paths[n - 1] if n and 0 < n <= len(paths) else ""
    message = re.sub(r"^Line \d+: ", "", e.message)
    kind = getattr(e, "kind", "") or "line"
    return Problem(
        kind,
        message,
        (path,) if path else (),
        "error",
        "",
        path,
        e.text,
        (e.span[0], e.span[1]) if e.span else None,
        e.hint,
    )


def _basis(basis: tuple[Basis, ...]) -> list[Problem]:
    from .references import check as check_basis

    out = []
    for p in check_basis(basis):
        path = str(p.refs[0])  # basis[0]
        out.append(Problem(p.kind, p.message, (path,), p.severity, p.source, path))
    return out


def check(design: Design) -> list[Problem]:
    """Every problem with a design, errors then warnings, each at its ``path`` in the document:
    names and spaces first; then, when those are sound, each line of its text as
    ``cabling.patching`` reads it (unknown types, devices off the rails or overlapping, a
    port cabled twice, plugs that don't fit); then ``racks.rack_report``'s airflow warnings. Its
    pins to editions are checked against the library's list and provisions
    (``references.check``); check pins to a project's own documents with that function.

    Parameters
    ----------
    design
        The design.

    Returns
    -------
    list[Problem]
        The problems, errors first.
    """
    return sorted(_contents(design) + _basis(design.basis), key=lambda p: p.severity != "error")


def _contents(design: Design) -> list[Problem]:
    """The problems of the spaces, racks and cables."""
    out = _structure(design)
    if out:
        return out
    from .cabling import patching
    from .spaces.racks import rack_report

    lines = _lines(design)
    paths = [p for _, p in lines]
    xc, found = patching._checked("\n".join(t for t, _ in lines))
    if xc is None:
        return [_from_line(e, paths) for e in found]
    for i, rack in enumerate(xc.racks):
        for p in rack_report(rack).problems:
            if p.severity == "warning":
                path = f"racks[{i}].devices[{p.refs[-1]}]" if p.refs else f"racks[{i}]"
                out.append(Problem(p.kind, p.message, (path,), "warning", p.source, path))
    return out


# --- a layout's racks as a design ----------------------------------------------------------------


def _type_slug(kind: "RackType | DeviceType") -> str:
    """What a layout's record calls a type."""
    return kind.slug or kind.model


def _by_name(layout: "Layout") -> "dict[str, PlacedRack]":
    """The layout's racks by what a design calls them: the name, else the place on the floor."""
    out: dict[str, PlacedRack] = {}
    for p in layout.racks:
        name = p.rack.name or layout.identifier(p) or layout.label(p)
        if name in out:
            raise DesignError(f"Two racks of the layout are called “{name}”: name them apart.")
        out[name] = p
    return out


def from_layout(layout: "Layout") -> Design:
    """The layout's racks as a design: the spaces they stand in, their devices, its patch cables and
    the editions it is held to. What a design has no place for stays in the layout alone: where a
    rack stands, modules in a device, trays and the rest. A type of the designer's own is named by
    its slug, which ``check`` doesn't know; ``check_patching`` reads the cables with those types.

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    Design
        The design, at revision 1.

    Raises
    ------
    DesignError
        Two racks have one name.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, rect
    >>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
    >>> room = Layout(Floor("TR-1", rect(0, 0, 3600, 3000)), name="TR-1")
    >>> switch = Device(device_type("switch-48-1u"), 40, name="SW-1")
    >>> _ = room.place(Rack(rack_type("generic-4-post-42u"), [switch], name="A"), 1200, 900)
    >>> print(to_text(from_layout(room)))
    cross-connect TR-1
    rack A, generic-4-post-42u
    U40 SW-1, switch-48-1u
    """
    racks, spaces = [], {}
    for name, p in _by_name(layout).items():
        if p.space is not None:
            spaces[p.space.name] = Space(p.space.name, p.space.kind)
        devices = tuple(DeviceRef(_type_slug(d.device_type), d.position, d.face, d.name)
                        for d in p.rack.devices)  # fmt: skip
        racks.append(RackRef(name, _type_slug(p.rack.rack_type), p.space.name if p.space else "",
                             p.rack.power_budget_w, devices))  # fmt: skip
    return Design(layout.name, 1, tuple(spaces.values()), tuple(racks),
                  tuple(layout.patch_cables), tuple(layout.basis))  # fmt: skip


def into_layout(design: Design, layout: "Layout") -> "Layout":
    """The layout with the design's racks, devices, patch cables and basis: what ``from_layout``
    wrote, after it was edited. Racks and devices are matched by name, so a device that moves keeps
    its modules, and a type of the designer's own is kept; a new name is a new device. Everything
    the design doesn't show stays as it is, and a space the design leaves out stays in the
    layout.

    Parameters
    ----------
    design
        The design.
    layout
        The layout it is a view of. It isn't changed.

    Returns
    -------
    Layout
        The new layout.

    Raises
    ------
    DesignError
        The design has a rack or a space that isn't in the layout, or a rack in another space: each
        needs a place on the floor, so put it in the layout first (``spaces.layout_edits``). Or a
        rack is left out that other parts of the layout name, or a type is unknown.

    Examples
    --------
    >>> from ictdesign.spaces.floor import Floor, Layout, rect
    >>> from ictdesign.spaces.racks import Device, Rack, device_type, rack_type
    >>> room = Layout(Floor("TR-1", rect(0, 0, 3600, 3000)), name="TR-1")
    >>> switch = Device(device_type("switch-48-1u"), 40, name="SW-1")
    >>> _ = room.place(Rack(rack_type("generic-4-post-42u"), [switch], name="A"), 1200, 900)
    >>> d = place(move(from_layout(room), "SW-1", 38), "A", "patch-panel-24-1u", 40, name="PP-1")
    >>> after = into_layout(connect(d, "PP-1 1 to SW-1 1, cat6a, 1 m"), room)
    >>> [(x.name, x.position) for x in after.racks[0].rack.devices], after.patch_cables
    ([('SW-1', 38), ('PP-1', 40)], ['PP-1 1 to SW-1 1, cat6a, 1 m'])
    """
    from .spaces.floor import SPACE_KINDS

    out = layout.copy()
    have = _by_name(out)
    for what, names in (("rack", [r.name for r in design.racks]),
                        ("space", [s.name for s in design.spaces]),
                        ("device", [d.name for r in design.racks for d in r.devices if d.name]),
                        ):  # fmt: skip
        if twice := [n for n, k in Counter(names).items() if k > 1]:
            raise DesignError(f"Two {what}s are named “{twice[0]}”: name them apart.")
    spaces = {s.name: s for s in out.spaces}
    for s in design.spaces:
        if s.name not in spaces:
            raise DesignError(f"Space “{s.name}” has no place on the floor: draw it in the layout "
                              "first.")  # fmt: skip
        if s.kind not in SPACE_KINDS:
            raise DesignError(f"“{s.kind}” is not a kind of space; use one of "
                              f"{', '.join(SPACE_KINDS)}.")  # fmt: skip
        spaces[s.name].kind = s.kind
    for r in design.racks:
        if r.name not in have:
            raise DesignError(f"Rack “{r.name}” has no place on the floor: put it in the layout "
                              "first.")  # fmt: skip
        space = have[r.name].space
        if r.space != (space.name if space else ""):
            where = space.name if space else "no space"
            raise DesignError(f"Rack “{r.name}” stands in {where}, not in "
                              f"{r.space or 'no space'}: move it in the layout.")  # fmt: skip
    _put_devices(design, have)
    keys = {r.name for r in design.racks}
    out.patch_cables = []  # a cable of a rack that goes may stay, for check_patching to report
    out = _without(out, [p for n, p in have.items() if n not in keys])
    out.name, out.patch_cables, out.basis = design.name, list(design.cables), design.basis
    return out


def _put_devices(design: Design, have: "dict[str, PlacedRack]") -> None:
    """Gives the racks the design's devices: the same ones where the design still has them."""
    from .spaces import racks as R

    made = [d for p in have.values() for d in p.rack.devices]
    device_types = R.device_types() | {_type_slug(d.device_type): d.device_type for d in made}
    rack_types = R.rack_types() | {
        _type_slug(p.rack.rack_type): p.rack.rack_type for p in have.values()}  # fmt: skip

    def known(table: dict, slug: str, what: str):
        if slug not in table:
            from .lines import suggest

            raise DesignError(f"“{slug}” is not a {what} of the layout or the catalog. "
                              f"{suggest(slug, table)}".strip())  # fmt: skip
        return table[slug]

    named = {d.name: d for d in made if d.name}
    for r in design.racks:
        rack = have[r.name].rack
        spare = [d for d in rack.devices if not d.name]

        found: list[Device | None] = []
        for exact in (True, False):  # what stays where it is first, then one of a type that moved
            for i, ref in enumerate(r.devices):
                if exact:
                    found.append(named.get(ref.name))
                if found[i] is not None or ref.name:
                    continue
                at = (ref.position, ref.face)
                old = next((d for d in spare if _type_slug(d.device_type) == ref.device_type
                            and (not exact or (d.position, d.face) == at)), None)  # fmt: skip
                found[i] = old
                spare = [d for d in spare if d is not old]
        devices = []
        for ref, old in zip(r.devices, found, strict=True):
            kind = known(device_types, ref.device_type, "device type")
            if old is None:
                devices.append(R.Device(kind, ref.position, ref.face, ref.name))
            elif _type_slug(old.device_type) == ref.device_type:
                devices.append(replace(old, position=ref.position, face=ref.face))
            else:
                devices.append(replace(old, device_type=kind, position=ref.position, face=ref.face))
        rack.devices = devices
        if _type_slug(rack.rack_type) != r.rack_type:
            rack.rack_type = known(rack_types, r.rack_type, "rack type")
        rack.power_budget_w = r.power_budget_w


def _without(layout: "Layout", gone: "list[PlacedRack]") -> "Layout":
    from .spaces.floor import LayoutError
    from .spaces.keys import rack_key
    from .spaces.layout_edits import remove

    for key in [rack_key(layout, p) for p in gone]:
        try:
            layout = remove(layout, key)
        except LayoutError as e:
            raise DesignError(str(e)) from None
    return layout


def check_patching(layout: "Layout") -> list[Problem]:
    """What is wrong with a layout's ``patch_cables``, read onto its own devices with their
    installed modules (a port cabled twice, plugs that don't fit, a device that isn't there), and
    with the editions in its ``basis``.

    Parameters
    ----------
    layout
        The layout.

    Returns
    -------
    list[Problem]
        The problems, each at its ``path`` in the layout's record (``patch_cables[1]``).
    """
    from .cabling.patching import diagnose_cables

    lines = layout.patch_cables
    bad = [Problem("line", "A cable is one line, with no line breaks, # or | outside quotes.",
                   (f"patch_cables[{k}]",), path=f"patch_cables[{k}]")
           for k, c in enumerate(lines) if not c.strip() or not _LINE.match(c)]  # fmt: skip
    if not bad:
        paths = [f"patch_cables[{k}]" for k in range(len(lines))]
        bad = [_from_line(e, paths) for e in diagnose_cables([p.rack for p in layout.racks], lines)]
    return bad + _basis(layout.basis)


# --- comparing two designs ---------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Change:
    """One difference between two designs, said in ``message``. ``kind`` is ``added``,
    ``removed``, ``moved`` or ``changed``, and ``item`` the space, rack or device it is about,
    or the cable's line."""

    kind: Literal["added", "removed", "moved", "changed"]
    item: str
    message: str


def _unit(dev: DeviceRef) -> str:
    side = " at the rear" if dev.face == "rear" else ""
    return ("off the rails" if dev.position is None else f"U{dev.position:g}") + side


def _devices(design: Design) -> dict[tuple, tuple[str, DeviceRef]]:
    """Each device and its rack, by its name; one without a name, by its type and place."""
    out: dict[tuple, tuple[str, DeviceRef]] = {}
    for r in design.racks:
        for dev in r.devices:
            key: tuple = (dev.name,) if dev.name else (r.name, dev.device_type, _unit(dev))
            while key in out:
                key = (*key, "again")
            out[key] = r.name, dev
    return out


def compare(before: Design, after: Design) -> list[Change]:
    """What is different in ``after``: spaces, racks and devices by name, then cables. A device
    without a name that moves reads as removed and added.

    Parameters
    ----------
    before
        The design as it was.
    after
        The design as it is.

    Returns
    -------
    list[Change]
        The differences; empty when there are none. A different ``revision`` is not one.

    Examples
    --------
    >>> d = place(add_rack(Design(), "R1", "generic-4-post-42u"), "R1", "server-2u", 10, name="S1")
    >>> for c in compare(d, move(add_rack(d, "R2", "generic-4-post-42u"), "S1", 20)):
    ...     print(c.message)
    Rack R2 is added: generic-4-post-42u.
    S1 moves from U10 to U20 in rack R1.
    """
    out: list[Change] = []
    if before.name != after.name:
        out.append(Change("changed", after.name, f"The design is now named {after.name}."))
    old_s, new_s = ({s.name: s for s in d.spaces} for d in (before, after))
    out += [Change("removed", n, f"Space {n} is removed.") for n in old_s if n not in new_s]
    for n, space in new_s.items():
        if n not in old_s:
            out.append(Change("added", n, f"Space {n} is added."))
        elif space != old_s[n]:
            out.append(Change("changed", n, f"Space {n} is now a {space.kind}."))
    old_r, new_r = ({r.name: r for r in d.racks} for d in (before, after))
    out += [Change("removed", n, f"Rack {n} is removed.") for n in old_r if n not in new_r]
    for n, rack in new_r.items():
        if n not in old_r:
            out.append(Change("added", n, f"Rack {n} is added: {rack.rack_type}."))
            continue
        was = old_r[n]
        if was.rack_type != rack.rack_type:
            out.append(Change("changed", n, f"Rack {n} becomes a {rack.rack_type}."))
        if was.space != rack.space:
            out.append(Change("moved", n, f"Rack {n} is now in {rack.space or 'no space'}."))
        if was.power_budget_w != rack.power_budget_w:
            power = "no limit" if rack.power_budget_w is None else f"{rack.power_budget_w:g} W"
            out.append(Change("changed", n, f"Rack {n}'s power budget is now {power}."))
    old_d, new_d = _devices(before), _devices(after)
    for k, (rack_name, dev) in old_d.items():
        if k not in new_d:
            what = dev.name or f"A {dev.device_type}"
            out.append(Change("removed", dev.name, f"{what} is removed from rack {rack_name}."))
    for k, (rack_name, dev) in new_d.items():
        what = dev.name or f"A {dev.device_type}"
        if k not in old_d:
            out.append(Change("added", dev.name, f"{what} ({dev.device_type}) is added to rack "
                              f"{rack_name}, {_unit(dev)}."))  # fmt: skip
            continue
        was_in, old = old_d[k]
        if was_in != rack_name:
            out.append(Change("moved", dev.name, f"{what} moves from rack {was_in} to rack "
                              f"{rack_name}, {_unit(dev)}."))  # fmt: skip
        elif _unit(old) != _unit(dev):
            out.append(Change("moved", dev.name, f"{what} moves from {_unit(old)} to {_unit(dev)} "
                              f"in rack {rack_name}."))  # fmt: skip
        if old.device_type != dev.device_type:
            out.append(Change("changed", dev.name, f"{what} becomes a {dev.device_type}."))
    old_c, new_c = Counter(before.cables), Counter(after.cables)
    out += [Change("removed", c, f"Cable {c} is removed.") for c in (old_c - new_c).elements()]
    out += [Change("added", c, f"Cable {c} is added.") for c in (new_c - old_c).elements()]
    if before.basis != after.basis:
        out.append(Change("changed", "", "The editions of the codes and standards it is held to "
                          "are different."))  # fmt: skip
    return out
