"""Racks from lines of text, one device a line, or mounted device by device like a schematic.

A rack is a line naming its rack type, then a line for each device: where it sits, which
face, its name and its device type, as an elevation reads::

    rack A01, generic-cabinet-42u-600x1070, power 5 kW
    U42 PP-A01-1, patch-panel-24-1u
    U41 cable-manager-1u
    U40 SW-A01-1, switch-48-1u
    U20 server-2u
    U10 rear UPS-A01, ups-2u
    0U PDU-A01-L, pdu-1u

The rack line is ``rack [NAME,] RACK_TYPE``, a type from ``data/racks.toml``
(``racks.rack_types``), with an optional ``power`` budget (``5 kW``, ``3800 W``). A device
line is its position, the unit its bottom sits in (``U20``, ``U20.5`` for half units, or
``0U`` for a device off the rails, such as a vertical PDU), ``rear`` when it is mounted from
the back, an optional name, and its device type (``racks.device_types``). Blank lines and
lines starting with ``#`` are skipped. ``describe`` writes the canonical text, which
``parse`` reads back:

>>> text = '''
... rack A01, generic-cabinet-42u-600x1070
... U42 PP-A01-1, patch-panel-24-1u
... U40 SW-A01-1, switch-48-1u
... U20 server-2u
... '''
>>> rack = parse(text)
>>> rack.name, [(d.position, d.label) for d in rack.devices]
('A01', [(42, 'PP-A01-1'), (40, 'SW-A01-1'), (20, 'Server, 2U')])
>>> print(describe(rack))
rack A01, generic-cabinet-42u-600x1070
U42 PP-A01-1, patch-panel-24-1u
U40 SW-A01-1, switch-48-1u
U20 server-2u

``parse`` refuses a rack that ``racks.rack_report`` does not pass (a device off the rails, two
devices in one unit, too much weight or power), pointing at the device's line; ``diagnose``
lists every problem instead, airflow warnings too:

>>> print(diagnose("rack generic-cabinet-42u-600x1070 | U20 server-2u | U21 Web-1, server-1u")[0])
Line 3: Web-1 overlaps Server, 2U on the front. Move it to a free unit.
  U21 Web-1, server-1u
  ^^^

An item the catalog lacks is a ``type`` line, anywhere after the rack line: its own slug,
then its height (``2U``, ``1.5U`` or ``0U``) and any of ``full depth`` or ``half depth``, a
weight (``18 kg``, ``40 lb``), its planned draw (``450 W``) and maximum (``max 750 W``), an
airflow (``front-to-rear``), a role (``role server``) and a model name (``model "Web server"``).
Device lines then name it by its slug, as they name a catalog type, and ``describe`` writes the
type lines first:

>>> custom = parse('''
... rack A01, generic-cabinet-42u-600x1070
... type web-2u, 2U, full depth, 18 kg, 450 W, front-to-rear, model "Web server"
... U20 Web-1, web-2u
... ''')
>>> dt = custom.devices[0].device_type
>>> dt.model, dt.u_height, dt.weight_kg, dt.allocated_draw, dt.airflow
('Web server', 2, 18.0, 450.0, 'front-to-rear')
>>> print(describe(custom))
rack A01, generic-cabinet-42u-600x1070
type web-2u, 2U, full depth, 18 kg, 450 W, front-to-rear, model "Web server"
U20 Web-1, web-2u

``RackBuild`` mounts the same devices one by one, as ``Build`` builds an assembly:

>>> with RackBuild("A01", "generic-cabinet-42u-600x1070") as r:
...     r += Mount("patch-panel-24-1u").at(42).named("PP-A01-1")
...     r += Mount("switch-48-1u").at(40).named("SW-A01-1")
...     r += Mount("server-2u").at(20)
>>> r.rack() == rack
True
"""

from __future__ import annotations

import re

from ..lines import LineError as BuildError
from ..lines import fields as _fields
from ..lines import strip as _strip
from ..lines import suggest as _close
from ..lines import unquote as _unquote
from .racks import (
    AIRFLOWS,
    FACES,
    WEIGHT_KG,
    Device,
    DeviceType,
    Rack,
    device_types,
    rack_report,
    rack_types,
    roles,
)

_UNIT = re.compile(r"^(?:U(\d+(?:\.5)?)|(0U|unracked))$", re.IGNORECASE)
_POWER = re.compile(r"^(\d+(?:\.\d+)?)\s*(W|kW)$", re.IGNORECASE)
_BARE = re.compile(r"^[^,|\"#]*[^,|\"#\s]$")
_HEIGHT = re.compile(r"^(\d+(?:\.5)?)\s*U$", re.IGNORECASE)
_WEIGHT = re.compile(r"^(\d+(?:\.\d+)?)\s*(kg|lb)$", re.IGNORECASE)
_DRAW = re.compile(r"^(max\s+)?(\d+(?:\.\d+)?)\s*W$", re.IGNORECASE)
_SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
CUSTOM_SOURCE = "Custom: a type line in the rack's text"
_HINTS = {
    "range": "Move it so it sits within the rack's units.",
    "overlap": "Move it to a free unit.",
    "depth": "Move it, or mount a shallower device on the other face.",
    "weight": "Lighten the rack, or use a rack type rated for more.",
    "power": "Raise the budget, or move a device to another rack.",
    "airflow": "Turn it round (front or rear), or use its other fan option.",
}


def _suggest(word: str, choices: list[str]) -> str:
    """A choice that starts with the word, else the closest one."""
    starts = [c for c in choices if c.lower().startswith(word.lower())]
    return f"Did you mean {starts[0]}?" if starts else _close(word, choices)


def _pieces(text: str) -> list[tuple[int, str]]:
    """The lines' texts with their numbers (from 1, after the rack line's own); a line may
    hold several, split by ``|``."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        out += [p.strip() for p in line.split("|") if p.strip()]
    return list(enumerate(out, 1))


def _error(n: int, e: BuildError) -> BuildError:
    out = BuildError(f"Line {n}: {e.message}", e.text, e.span, e.hint)
    out.line = n  # type: ignore[attr-defined]
    return out


def _quoted(value: str) -> str:
    return value if _BARE.match(value) and value == value.strip() else f'"{value}"'


def _rack_line(text: str) -> Rack:
    if not text.lower().startswith("rack"):
        raise BuildError("A rack starts with its rack line.", text, (0, len(text.split()[0])),
                         "Write it first: rack A01, generic-cabinet-42u-600x1070")  # fmt: skip
    fields = _fields(text)
    fields[0] = _strip(text, 4, fields[0].end)
    power = None
    rest = []
    for f in fields:
        if f.text.lower().startswith("power"):
            w = _strip(text, f.start + 5, f.end)
            m = _POWER.match(w.text)
            if not m:
                raise BuildError(f"“{w.text}” is not a power budget.", text, (w.start, w.end),
                                 "Write it in W or kW, such as power 5 kW.")  # fmt: skip
            power = float(m.group(1)) * (1000 if m.group(2).lower() == "kw" else 1)
        else:
            rest.append(f)
    if not 1 <= len(rest) <= 2 or not rest[-1].text:
        raise BuildError("A rack line is the rack's name and its rack type.", text,
                         (0, len(text)),
                         "Write it as: rack A01, generic-cabinet-42u-600x1070")  # fmt: skip
    kind = rest[-1]
    if kind.text not in rack_types():
        raise BuildError(f"“{kind.text}” is not a rack type.", text, (kind.start, kind.end),
                         _suggest(kind.text, list(rack_types())) or
                         f"Use one of {', '.join(rack_types())}.")  # fmt: skip
    name = _unquote(rest[0].text) if len(rest) == 2 else ""
    return Rack(rack_types()[kind.text], [], name, power)


def _type_line(text: str) -> DeviceType:
    """A custom device type from its ``type`` line (see the module docs)."""
    parts = _fields(text)
    head = _strip(text, 4, parts[0].end)
    if not _SLUG.match(head.text):
        raise BuildError("A type line starts with the type's slug.", text,
                         (head.start, max(head.end, head.start + 1)),
                         "Write it as: type web-2u, 2U, 18 kg, 450 W")  # fmt: skip
    if head.text in device_types():
        raise BuildError(f"“{head.text}” is already a catalog device type.", text,
                         (head.start, head.end), "Give yours a slug of its own, such as "
                         f"{head.text}-custom.")  # fmt: skip
    kw: dict = {"model": head.text, "slug": head.text, "source": CUSTOM_SOURCE}
    height = None
    for f in parts[1:]:
        word, low = f.text, f.text.lower()
        if m := _HEIGHT.match(word):
            v = float(m.group(1))
            height = int(v) if v.is_integer() else v
        elif low in ("full depth", "half depth"):
            kw["is_full_depth"] = low == "full depth"
        elif m := _WEIGHT.match(word):
            kw["weight_kg"] = round(float(m.group(1)) * WEIGHT_KG[m.group(2).lower()], 3)
        elif m := _DRAW.match(word):
            kw["maximum_draw" if m.group(1) else "allocated_draw"] = float(m.group(2))
        elif low in AIRFLOWS:
            kw["airflow"] = low
        elif low.startswith("role "):
            slug = low[5:].strip()
            if slug not in roles():
                raise BuildError(f"“{slug}” is not a device role.", text, (f.start, f.end),
                                 _suggest(slug, list(roles())) or
                                 f"Use one of {', '.join(roles())}.")  # fmt: skip
            kw["role"] = roles()[slug]
        elif low.startswith("model "):
            kw["model"] = _unquote(word[6:].strip())
        else:
            raise BuildError(f"“{word}” is not something a type line takes.", text,
                             (f.start, f.end), "Use a height (2U), full depth or half depth, "
                             "a weight (18 kg), a draw (450 W, max 750 W), an airflow "
                             "(front-to-rear), role SLUG or model \"NAME\".")  # fmt: skip
    if height is None:
        raise BuildError("A type line needs the type's height.", text, (0, len(text)),
                         f"Add it after the slug: type {head.text}, 2U")  # fmt: skip
    return DeviceType(u_height=height, **kw)


def describe_type(dt: DeviceType) -> str:
    """The ``type`` line for a custom device type, which ``parse`` reads back to an equal one.

    Parameters
    ----------
    dt
        The device type.

    Returns
    -------
    str
        The line.

    Examples
    --------
    >>> describe_type(DeviceType("Shelf", 1, False, weight_kg=4.0, slug="shelf-1u-custom"))
    'type shelf-1u-custom, 1U, half depth, 4 kg, model "Shelf"'
    """
    out = [f"type {dt.slug}", f"{dt.u_height:g}U", "full depth" if dt.is_full_depth else
           "half depth"]  # fmt: skip
    if dt.weight_kg is not None:
        out.append(f"{dt.weight_kg:g} kg")
    if dt.allocated_draw is not None:
        out.append(f"{dt.allocated_draw:g} W")
    if dt.maximum_draw is not None:
        out.append(f"max {dt.maximum_draw:g} W")
    if dt.airflow is not None:
        out.append(dt.airflow)
    if dt.role is not None:
        out.append(f"role {dt.role.slug}")
    if dt.model != dt.slug:
        out.append(f'model "{dt.model}"')
    return ", ".join(out)


def _custom(dt: DeviceType) -> bool:
    """Whether a device type is one a ``type`` line writes: not the catalog's, with a slug
    such a line can carry, and nothing a line can't say."""
    return (bool(dt.slug) and _SLUG.match(dt.slug) is not None and dt.slug not in device_types()
            and dt.source == CUSTOM_SOURCE)  # fmt: skip


def _device(text: str, own: dict[str, DeviceType] | None = None) -> Device:
    first = text.split(maxsplit=1)[0] if text.strip() else ""
    m = _UNIT.match(first)
    if not m:
        raise BuildError(f"“{first}” is not a position.", text, (0, len(first)),
                         "Start the line with the unit its bottom sits in, such as U20, "
                         "or 0U for a device off the rails.")  # fmt: skip
    position: float | None = None
    if m.group(1):
        v = float(m.group(1))
        position = int(v) if v.is_integer() else v
    rest = _strip(text, len(first), len(text))
    face = "front"
    word = rest.text.split(maxsplit=1)[0].lower() if rest.text else ""
    if word in FACES:
        face = word
        rest = _strip(text, rest.start + len(word), len(text))
    fields = _fields(text[: rest.end])
    fields[0] = _strip(text, rest.start, fields[0].end)
    if not 1 <= len(fields) <= 2 or not fields[-1].text:
        raise BuildError("A device line is its position, an optional name and its device "
                         "type.", text, (0, len(text)),
                         "Write it as: U40 SW-A01-1, switch-48-1u")  # fmt: skip
    kind = fields[-1]
    found = (own or {}).get(kind.text) or device_types().get(kind.text)
    if found is None:
        known = {**device_types(), **(own or {})}
        raise BuildError(f"“{kind.text}” is not a device type.", text, (kind.start, kind.end),
                         _suggest(kind.text, list(known)) or
                         "Name a device type from racks.device_types(), or write a type "
                         "line for it.")  # fmt: skip
    name = _unquote(fields[0].text) if len(fields) == 2 else ""
    return Device(found, position, face, name)  # type: ignore[arg-type]


def _is_type(text: str) -> bool:
    return text[:5].lower() == "type " or text.lower() == "type"


def _read(text: str) -> tuple[Rack | None, list[str], list[BuildError], list[int]]:
    pieces = _pieces(text)
    if not pieces:
        return (
            None,
            [],
            [
                BuildError(
                    "A rack needs its rack line.",
                    hint="Start with: rack A01, generic-cabinet-42u-600x1070",
                )
            ],
            [],
        )
    errors: list[BuildError] = []
    rack = None
    try:
        rack = _rack_line(pieces[0][1])
    except BuildError as e:
        errors.append(_error(1, e))
    except ValueError as e:
        errors.append(_error(1, BuildError(str(e), pieces[0][1])))
    texts = [t for _, t in pieces]
    own: dict[str, DeviceType] = {}
    for n, t in pieces[1:]:
        if not _is_type(t):
            continue
        try:
            dt = _type_line(t)
        except BuildError as e:
            errors.append(_error(n, e))
            continue
        except ValueError as e:
            errors.append(_error(n, BuildError(str(e), t)))
            continue
        if dt.slug in own:
            errors.append(_error(n, BuildError(f"Type “{dt.slug}” is written twice.", t, None,
                                               "Keep one type line for it.")))  # fmt: skip
        own[dt.slug] = dt
    lines = []  # each device's line, as an index into texts
    for n, t in pieces[1:]:
        if _is_type(t):
            continue
        try:
            device = _device(t, own)
        except BuildError as e:
            errors.append(_error(n, e))
            continue
        except ValueError as e:
            errors.append(_error(n, BuildError(str(e), t)))
            continue
        if rack is not None:
            rack.devices.append(device)
            lines.append(n - 1)
    return rack, texts, errors, lines


def _problems(rack: Rack, texts: list[str], lines: list[int] | None = None) -> list[BuildError]:
    out = []
    for p in rack_report(rack).problems:
        hint = _HINTS.get(p.kind, "")
        if not p.refs:
            e = BuildError(f"Rack: {p.message}", texts[0], None, hint)
            e.line, e.kind = 1, p.kind  # type: ignore[attr-defined]
            out.append(e)
            continue
        k = lines[p.refs[-1]] if lines is not None else p.refs[-1] + 1  # rack line is texts[0]
        n, text = k + 1, texts[k]
        span = (0, len(text.split()[0]))
        e = _error(n, BuildError(p.message, text, span, hint))
        e.kind = p.kind  # type: ignore[attr-defined]
        out.append(e)
    return out


def _checked(text: str) -> tuple[Rack | None, list[BuildError]]:
    """The rack the text describes and every problem with it, from one reading of the text."""
    rack, texts, errors, lines = _read(text)
    if errors or rack is None:
        return None, errors
    return rack, _problems(rack, texts, lines)


def diagnose(text: str) -> list[BuildError]:
    """Every problem with a rack's text, each a ``BuildError`` naming its ``line`` (from 1, the
    rack line first) with the line's text, a span in it and a hint; empty when the rack is
    good. Lines that do not read are all listed; ``racks.rack_report`` runs when every line reads,
    and its problems carry their ``kind``, airflow warnings included.

    Parameters
    ----------
    text
        The rack's text.

    Returns
    -------
    list[LineError]
        Every problem found.
    """
    return _checked(text)[1]


def parse(text: str) -> Rack:
    """The rack the text describes (see the module docs). Raises ``BuildError`` for its first
    problem: a line that does not read, or one that keeps ``racks.rack_report`` from passing
    (airflow warnings do not).

    Parameters
    ----------
    text
        The rack's text.

    Returns
    -------
    Rack
        The rack.

    Raises
    ------
    BuildError
        A line does not read, or the rack does not pass ``racks.rack_report``.
    """
    rack, problems = _checked(text)
    found = [e for e in problems if getattr(e, "kind", "") != "airflow"]
    if found:
        raise found[0]
    assert rack is not None
    return rack


def _slug(kind, table: dict, what: str) -> str:
    if kind.slug and table.get(kind.slug) == kind:
        return kind.slug
    raise BuildError(f"{kind.model} is not a generic {what}, so a line can't name it.",
                     hint="Keep a custom one as data with to_dict, or add it to "
                     "data/racks.toml.")  # fmt: skip


def describe_device(device: Device) -> str:
    """The canonical line for one device.

    Parameters
    ----------
    device
        The device.

    Returns
    -------
    str
        The line.

    Examples
    --------
    >>> from ictdesign.spaces.racks import device_type
    >>> describe_device(Device(device_type("ups-2u"), 10, "rear", "UPS-A01"))
    'U10 rear UPS-A01, ups-2u'
    """
    where = "0U" if device.position is None else f"U{device.position:g}"
    face = " rear" if device.face == "rear" else ""
    name = f"{_quoted(device.name)}, " if device.name else ""
    dt = device.device_type
    slug = dt.slug if _custom(dt) else _slug(dt, device_types(), "device type")
    return f"{where}{face} {name}{slug}"


def describe(rack: Rack) -> str:
    """The canonical text for a rack, its rack line then a line for each device in order,
    which ``parse`` reads back to an equal rack.

    Parameters
    ----------
    rack
        The rack.

    Returns
    -------
    str
        The text.
    """
    head = ["rack"]
    if rack.name:
        head.append(f" {_quoted(rack.name)},")
    head.append(f" {_slug(rack.rack_type, rack_types(), 'rack type')}")
    if rack.power_budget_w is not None:
        w = rack.power_budget_w
        head.append(f", power {w / 1000:g} kW" if w >= 1000 else f", power {w:g} W")
    custom = dict.fromkeys(d.device_type for d in rack.devices if _custom(d.device_type))
    types = [describe_type(dt) for dt in custom]
    return "\n".join(["".join(head), *types, *(describe_device(d) for d in rack.devices)])


# --- mounting device by device ----------------------------------------------------------------


class Mount:
    """A device to mount: ``Mount("switch-48-1u").at(40).named("SW-A01-1")``; ``rear()``
    mounts it from the back, and leaving out ``at`` puts it off the rails (0U)."""

    def __init__(self, device_type: str):
        _device(f"0U {device_type}")  # known, or a BuildError with a suggestion
        self.kind, self.face, self.name = device_type, "front", ""
        self.position: float | None = None

    def at(self, unit: float) -> Mount:
        self.position = unit
        return self

    def rear(self) -> Mount:
        self.face = "rear"
        return self

    def named(self, name: str) -> Mount:
        self.name = name
        return self

    def device(self) -> Device:
        return Device(device_types()[self.kind], self.position, self.face,  # type: ignore[arg-type]
                      self.name)  # fmt: skip


class RackBuild:
    """A rack built by mounting its devices in order, as a ``Schematic`` adds its elements.
    ``rack()`` makes it, with the same checks and messages as ``parse``; ``str()`` gives its
    text."""

    def __init__(self, name: str, rack_type: str, power_budget_w: float | None = None):
        head = f"rack {_quoted(name)}, {rack_type}" if name else f"rack {rack_type}"
        try:
            self._rack = _rack_line(head)
        except BuildError as e:
            raise _error(1, e) from None
        self._rack.power_budget_w = power_budget_w

    def __enter__(self) -> RackBuild:
        return self

    def __exit__(self, *exc) -> None:
        return None

    def __iadd__(self, element: Mount | Device | str) -> RackBuild:
        self.add(element)
        return self

    def add(self, element: Mount | Device | str) -> Device:
        """Mount the next device and return it; a string is read as a device line."""
        if isinstance(element, Mount):
            device = element.device()
        elif isinstance(element, Device):
            device = element
        else:
            try:
                device = _device(element.strip())
            except BuildError as e:
                raise _error(len(self._rack.devices) + 2, e) from None
        self._rack.devices.append(device)
        return device

    def text(self) -> str:
        return describe(self._rack)

    def rack(self) -> Rack:
        """The rack, checked as ``parse`` checks its text."""
        rack = Rack(self._rack.rack_type, list(self._rack.devices), self._rack.name,
                    self._rack.power_budget_w)  # fmt: skip

        def line(d: Device) -> str:
            try:
                return describe_device(d)
            except BuildError:  # a custom device type, kept as data
                return d.label

        texts = [describe(Rack(rack.rack_type, [], rack.name, rack.power_budget_w)),
                 *(line(d) for d in rack.devices)]  # fmt: skip
        found = [e for e in _problems(rack, texts) if getattr(e, "kind", "") != "airflow"]
        if found:
            raise found[0]
        return rack

    def __str__(self) -> str:
        return self.text()


__all__ = [
    "CUSTOM_SOURCE", "Mount", "RackBuild", "describe", "describe_device", "describe_type",
    "diagnose", "parse",
]  # fmt: skip
