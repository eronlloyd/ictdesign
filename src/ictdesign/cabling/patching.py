"""Cross-connects from lines of text: the racks, then a line for each cable between ports.

The racks are written as ``spaces.rackbuild`` writes one, a rack line then a line for each
device; then each cable is a line from the ports on its A end to the ports on its B end, and
what it is::

    cross-connect "Row A"
    rack A, generic-4-post-42u
    U40 FP-A1, fiber-enclosure-1u
    U38 FP-A2, fiber-enclosure-1u
    rack B, generic-4-post-42u
    U40 FP-B1, fiber-enclosure-1u
    FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m
    FP-A1 rear MPO 1 to FP-B1 rear MPO 1, MPO12PF-MPO12PF-OM4-15M-B, status planned

An end is a device's name, ``front``, ``rear`` or ``interface``, and its ports: one port
(``MPO 1``), a range of numbered ports (``1-2``), or ports joined with ``+`` (``1 + 5``).
Without a side it is ``front``, or ``interface`` on a device with interfaces and no front
ports, such as a switch: ``PP-1 1 to SW-1 1`` patches a panel to a switch's first port.
After the comma comes what the cable is: an assembly by its slug, part number or line, as
``cabling.build`` reads one, a hybrid cable with its power pairs included; or a plain cable
by its NetBox cable type with an optional length and label (``cat6a, 3 m, label "Uplink"``).
``status planned`` (or ``connected``, ``decommissioning``) goes last. An optional first
line, ``cross-connect NAME``, names the drawing; blank lines, lines starting with ``#`` and
``|`` between lines work as in the other text forms.

>>> text = '''
... rack A, generic-4-post-42u
... U40 FP-A1, fiber-enclosure-1u
... U38 FP-A2, fiber-enclosure-1u
... FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m
... '''
>>> xc = parse(text)
>>> [str(t) for t in xc.plant.cables[0].a_terminations]
['FP-A1 front 1', 'FP-A1 front 2']
>>> print(describe(xc))
rack A, generic-4-post-42u
U40 FP-A1, fiber-enclosure-1u
U38 FP-A2, fiber-enclosure-1u
FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m

``parse`` builds the ``Plant`` (``cabling.connections``) and refuses what its checks find, a
port cabled twice or a plug that does not fit, pointing at the line and the words;
``diagnose`` lists every problem. ``CrossConnect.drawing`` draws it with
``crossconnect.cross_connect``:

>>> print(diagnose(text + "FP-A2 3 to FP-A1 3, lc-lc-duplex-om4-2m")[0])
Line 5: The cable has 2 plugs on end A but lands on 1 port. Land it on 2 ports, as 3-4.
  FP-A2 3 to FP-A1 3, lc-lc-duplex-om4-2m
  ^^^^^^^
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from itertools import islice
from typing import TYPE_CHECKING

from ..draw import Drawing
from ..errors import ICTDesignError
from ..lines import LineError, Word, cut, fields, strip, suggest, unquote
from ..precision import close
from ..spaces import rackbuild
from ..spaces.racks import Rack
from .assemblies import LENGTH_UNITS, NETBOX_CABLE_TYPES, Assembly, assemblies
from .build import cable_length
from .connections import CABLE_STATUSES, SIDES, Cable, Plant, PlantError, Termination

if TYPE_CHECKING:
    from .trace import Trace

_RANGE = re.compile(r"^(\d+)\s*-\s*(\d+)$")
_TO = re.compile(r"\s+to\s+", re.IGNORECASE)
_BARE = re.compile(r"^[^,|\"#\s]+$")
_ASSEMBLY_WORDS = ("cord", "trunk", "breakout", "assembly")


@dataclass
class CrossConnect:
    """Racks and the cables between their devices' ports, as a ``Plant``."""

    racks: list[Rack]
    plant: Plant
    name: str = ""
    lines: list[str] = field(default_factory=list, compare=False, repr=False)

    def drawing(self, face: str = "front") -> Drawing:
        """The racks' ``face`` elevations with the cables routed between their ports
        (``crossconnect.cross_connect``)."""
        from .crossconnect import cross_connect

        return cross_connect(self.plant, self.racks, face=face, title=self.name)

    def trace(self) -> Trace:
        """The cross-connect as a TRACE record (``cabling.trace``), for its schedule, path
        traces and detail sheets. Equipment's interfaces become front ports of the same names,
        one port an interface with a position for each lane, as TRACE rule E-7 has it: the
        record carries such a device type of its own, under the library's slug.

        Returns
        -------
        Trace
            The record.

        Examples
        --------
        >>> xc = parse('''
        ... rack A, generic-4-post-42u
        ... U40 PP-1, patch-panel-24-1u
        ... U38 SW-1, switch-48-1u
        ... PP-1 1 to SW-1 1, cat6a, 2 m
        ... ''')
        >>> doc = xc.trace()
        >>> doc.connections[0].a, doc.connections[0].b
        (('PP-1 front 1',), ('SW-1 front 1',))
        >>> doc.schedule()[0]["length_m"]
        2.0
        """
        from dataclasses import replace

        from .chain import describe_item
        from .connections import _templates
        from .trace import Connection, Placement, RackEntry, Trace

        own: dict = {}
        for r in self.racks:
            for d in r.devices:
                dt = d.device_type
                if dt.interfaces and not dt.front_ports:
                    own[dt.slug] = replace(dt, front_ports=_templates(dt, "interface"),
                                           interfaces=())  # fmt: skip
        racks = [RackEntry(r.name, r.rack_type.slug,
                           tuple(Placement(d.name, d.device_type.slug, d.position, d.face)
                                 for d in r.devices))
                 for r in self.racks]  # fmt: skip

        def end(terms) -> tuple[str, ...]:
            return tuple(f"{t.device} {'front' if t.side == 'interface' else t.side} {t.port}"
                         for t in terms)  # fmt: skip

        connections = []
        for c in self.plant.cables:
            meters = c.length if c.length is not None and c.length_unit == "m" else None
            plain = c.assembly is None
            connections.append(Connection(
                end(c.a_terminations), end(c.b_terminations),
                assembly="" if c.assembly is None else describe_item(c.assembly),
                type=(c.type or "cat6a") if plain else "",
                status=c.status, length_m=meters, label=c.label if plain else "",
            ))  # fmt: skip
        return Trace(title=self.name, device_types=own, racks=racks, connections=connections)

    def details(self) -> list[tuple[str, Drawing]]:
        """The detail sheets the cross-connect calls for (``cabling.details``), each with its
        view title: a port-patch detail of each panel with a cable on it, ``details.ROWS``
        ports a view and only the views with a cabled port; a cassette detail of each
        splice-to-patch cassette; and a breakout detail of each breakout.

        Returns
        -------
        list[tuple[str, Drawing]]
            (view title, drawing) for each detail.

        Examples
        --------
        >>> xc = parse('''
        ... rack A, generic-4-post-42u
        ... U40 FP-A1, fiber-enclosure-1u
        ... U38 FP-A2, fiber-enclosure-1u
        ... FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m
        ... ''')
        >>> [(title, d.desc) for title, d in xc.details()]
        [('Ports of FP-A1', '48 ports, 2 cabled.'), ('Ports of FP-A2', '48 ports, 2 cabled.')]
        """
        from . import details
        from .trace import _is_panel

        doc = self.trace()
        boxes = set(details.cassettes(doc))
        cabled = {t.device for c in self.plant.cables
                  for t in (*c.a_terminations, *c.b_terminations)}  # fmt: skip
        out: list[tuple[str, Drawing]] = []
        for r in doc.racks:
            for p in r.devices:
                dt = doc.device_type(p.device_type)
                if p.name in boxes or p.name not in cabled or not _is_panel(dt):
                    continue
                n = sum(t.count for t in dt.front_ports)
                for start in range(1, n + 1, details.ROWS):
                    d = details.port_patch(doc, p.name, start=start, count=details.ROWS)
                    if not d.desc.endswith(" 0 cabled."):
                        out.append((f"Ports of {p.name}", d))
        out += [(f"Cassette {name}", details.cassette_detail(doc, name)) for name in sorted(boxes)]
        out += [(f"Breakout {doc.label(i)}", details.breakout_detail(doc, i))
                for i in details.breakouts(doc)]  # fmt: skip
        return out


def _pieces(text: str) -> list[tuple[int, str]]:
    """The lines' texts with their numbers from 1; ``|`` outside quotes splits a line."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        out += [w.text for w in cut(line, "|")]
    return list(enumerate((p for p in out if p), 1))


def _error(n: int, e: LineError, text: str = "") -> LineError:
    message = re.sub(r"^Line \d+: ", "", e.message)
    out = LineError(f"Line {n}: {message}", e.text or text, e.span, e.hint)
    out.line = n  # type: ignore[attr-defined]
    if hasattr(e, "kind"):
        out.kind = e.kind  # type: ignore[attr-defined]
    return out


def _quoted(value: str) -> str:
    return value if _BARE.match(value) else f'"{value}"'


# --- ends -------------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _End:
    terminations: tuple[Termination, ...]
    device: Word
    ports: Word


def _first_word(text: str, w: Word) -> Word:
    """The device's name at the start of ``w``: a quoted name, or the first word."""
    if w.text.startswith('"'):
        close = w.text.find('"', 1)
        return Word(w.text[: close + 1], w.start, w.start + close + 1)
    first = w.text.split(maxsplit=1)[0]
    return Word(first, w.start, w.start + len(first))


def _end(text: str, w: Word, plant: Plant) -> _End:
    if not w.text:
        raise LineError("An end is a device, its side and its ports.", text, (w.start, w.end + 1),
                        "Write it as: FP-A1 1-2, or FP-A1 rear MPO 1")  # fmt: skip
    dev = _first_word(text, w)
    name = unquote(dev.text)
    rest = strip(text, dev.end, w.end)
    side = ""
    word = rest.text.split(maxsplit=1)[0].lower() if rest.text else ""
    if word in SIDES:
        side = word
        rest = strip(text, rest.start + len(word), w.end)
    if not rest.text:
        raise LineError(
            f"Name the ports on {name}.",
            text,
            (dev.start, dev.end),
            "Write the device's ports after it: FP-A1 1-2",
        )
    if name not in plant.devices:
        raise LineError(
            f"No device “{name}” in the racks.",
            text,
            (dev.start, dev.end),
            suggest(name, plant.devices) or "Name a device from a rack's lines.",
        )
    names: list[str] = []
    if not side:  # the front, or the interfaces of a device with no front ports (a switch)
        dt = plant.devices[name]
        side = "interface" if dt.interfaces and not dt.front_ports else "front"
    known = plant.port_names(name, side)  # type: ignore[arg-type]
    for part in _split_plus(text, rest):
        m = _RANGE.match(part.text)
        if m and part.text not in known:
            lo, hi = int(m.group(1)), int(m.group(2))
            if hi < lo:
                raise LineError(f"“{part.text}” runs backwards.", text, (part.start, part.end),
                                f"Write it low to high: {hi}-{lo}")  # fmt: skip
            got = [str(k) for k in range(lo, hi + 1)]
        else:
            got = [part.text]
        for p in got:
            if p not in known:
                kind = "interface" if side == "interface" else f"{side} port"
                where = kind if known else f"{kind}s"
                hint = ("" if p.isdigit() else suggest(p, known)) or (
                    f"Its {side} ports are {known[0]}–{known[-1]}." if known
                    else "Use its other side.")  # fmt: skip
                msg = (f"{name} has no {where} “{p}”." if known
                       else f"{name} has no {where}.")  # fmt: skip
                raise LineError(msg, text, (part.start, part.end), hint)
        names += got
    terms = tuple(Termination(name, side, p) for p in names)  # type: ignore[arg-type]
    return _End(terms, Word(name, dev.start, dev.end), Word(rest.text, rest.start, rest.end))


def _split_plus(text: str, w: Word) -> list[Word]:
    out, start = [], w.start
    for i in range(w.start, w.end):
        if text[i] == "+":
            out.append(strip(text, start, i))
            start = i + 1
    out.append(strip(text, start, w.end))
    for part in out:
        if not part.text:
            raise LineError("A port is missing around the +.", text, (w.start, w.end),
                            "Join ports as 1 + 5.")  # fmt: skip
    return out


# --- cables -----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Line:
    """A cable's line: its text, its ends and the words that say what it is."""

    n: int
    text: str
    cable: Cable
    a: _End
    b: _End
    what: Word


def _plain(text: str, parts: list[Word]) -> dict:
    """A cable without an assembly: its NetBox cable type, length and label."""
    kind = parts[0]
    out: dict = {"type": kind.text}
    for f in parts[1:]:
        if f.text.lower().startswith("label"):
            out["label"] = unquote(strip(text, f.start + 5, f.end).text)
            continue
        try:
            size, unit = cable_length(f, text)
        except LineError:
            raise LineError(f"“{f.text}” is not a length or a label.", text, (f.start, f.end),
                            'A plain cable takes its length and a label: cat6a, 3 m, '
                            'label "Uplink"') from None  # fmt: skip
        out["length"], out["length_unit"] = float(size), unit
    return out


def _assembly(text: str, w: Word) -> Assembly:
    from .chain import _assembly as chain_assembly

    key = w.text.split(maxsplit=1)[0].lower()
    if key in _ASSEMBLY_WORDS:
        w = strip(text, w.start + len(key), w.end)
    return chain_assembly(text, w)


def _cable(n: int, text: str, plant: Plant) -> _Line:
    parts = fields(text)
    head = parts[0]
    m = _TO.search(head.text)
    if not m:
        raise LineError("A cable's line is its A end, “to”, its B end, then what it is.",
                        text, (head.start, head.end),
                        "Write it as: FP-A1 1-2 to FP-A2 1-2, lc-lc-duplex-om4-2m")  # fmt: skip
    a = _end(text, strip(text, head.start, head.start + m.start()), plant)
    b = _end(text, strip(text, head.start + m.end(), head.end), plant)
    rest = parts[1:]
    status = "connected"
    if rest and rest[-1].text.lower().startswith("status"):
        w = strip(text, rest[-1].start + 6, rest[-1].end)
        if w.text.lower() not in CABLE_STATUSES:
            raise LineError(f"“{w.text}” is not a cable status.", text, (w.start, w.end),
                            suggest(w.text, CABLE_STATUSES) or
                            f"Use one of {', '.join(CABLE_STATUSES)}.")  # fmt: skip
        status = w.text.lower()
        rest = rest[:-1]
    if not rest:
        raise LineError("Say what the cable is, after a comma.", text, (head.end, head.end + 1),
                        "Add an assembly (lc-lc-duplex-om4-2m, a part number or a line), or "
                        "a cable type (cat6a, 3 m).")  # fmt: skip
    what = strip(text, rest[0].start, rest[-1].end)
    if rest[0].text in NETBOX_CABLE_TYPES:
        cable = Cable(a.terminations, b.terminations, status=status,  # type: ignore[arg-type]
                      **_plain(text, rest))  # fmt: skip
    else:
        asm = _assembly(text, what)
        cable = Cable(a.terminations, b.terminations, asm, status=status,  # type: ignore[arg-type]
                      label=asm.label, color=asm.color)  # fmt: skip
    return _Line(n, text, cable, a, b, what)


def _fit_message(line: _Line, plant: Plant) -> LineError | None:
    """When an assembly's plugs on an end don't match the ports it lands on, which is what a
    line most often gets wrong, say so and point at that end."""
    asm = line.cable.assembly
    if asm is None:
        return None
    pr = asm.profile
    for side, end, count, positions in (
        ("A", line.a, pr.a_connectors, pr.a_positions),
        ("B", line.b, pr.b_connectors, pr.b_positions),
    ):
        terms = end.terminations
        lanes = sum(plant.positions(t) for t in terms)
        if len(terms) == count or lanes == count * positions:
            continue
        first = terms[0].port
        hint = (
            f"Land it on {count} ports, as {first}-{int(first) + count - 1}."
            if first.isdigit() and count > 1
            else f"Land it on {count} port{'s' * (count > 1)}."
        )
        ports = "port" if len(terms) == 1 else "ports"
        plugs = "plug" if count == 1 else "plugs"
        return LineError(f"The cable has {count} {plugs} on end {side} but lands on "
                         f"{len(terms)} {ports}.", line.text,
                         (end.device.start, end.ports.end), hint)  # fmt: skip
    return None


_PLANT_HINTS = {
    "connector": "Use plugs that fit the ports, or land it on ports that take them.",
    "polarity": "Use the other polarity type, or flip the cord at one end.",
}


def _span(line: _Line, port: str) -> tuple[int, int]:
    """The end of a line whose terminations include ``port`` (as ``str(Termination)``)."""
    for end in (line.a, line.b):
        if any(str(t) == port for t in end.terminations):
            return end.device.start, end.ports.end
    return line.what.start, line.what.end


def _problems(r: _Read) -> list[LineError]:
    """What ``Plant.problems`` finds, at the line of the cable it is about, once for each
    line and kind."""
    assert r.plant is not None
    out: list[LineError] = []
    done: set[tuple[int, str]] = set()
    for p in r.plant.problems():
        if not p.refs:  # pragma: no cover - every plant problem names its cable
            out.append(LineError(p.message))
            continue
        i = p.refs[-1]
        line = r.lines[i]
        if (i, p.kind) in done:
            continue
        done.add((i, p.kind))
        fit = _fit_message(line, r.plant) if p.kind in ("count", "positions") else None
        if fit is not None:
            e = fit
        elif p.kind == "double":
            port = p.message.split(" is cabled twice")[0]
            e = LineError(f"{port} is cabled twice (line {r.lines[p.refs[0]].n}).",
                          line.text, _span(line, port), "Each port takes one cable.")  # fmt: skip
        else:
            message = re.sub(r"^Cable \d+: ", "", p.message)
            message = message[:1].upper() + message[1:]
            where = re.search(r"fit (.+?) \(", message)
            span = _span(line, where.group(1)) if where else (line.what.start, line.what.end)
            e = LineError(message, line.text, span, _PLANT_HINTS.get(p.kind, ""))
        e = _error(line.n, e)
        e.kind = p.kind  # type: ignore[attr-defined]
        out.append(e)
    return out


# --- reading ---------------------------------------------------------------------------------


@dataclass
class _Read:
    name: str
    racks: list[Rack]
    plant: Plant | None
    lines: list[_Line]
    texts: list[str]
    errors: list[LineError]


def _read(text: str) -> _Read:
    pieces = _pieces(text)
    out = _Read("", [], None, [], [t for _, t in pieces], [])
    if pieces and pieces[0][1].lower().startswith("cross-connect"):
        out.name = unquote(pieces[0][1][len("cross-connect") :].strip())
        pieces = pieces[1:]
    blocks: list[list[tuple[int, str]]] = []
    cables: list[tuple[int, str]] = []
    for n, t in pieces:
        first = t.split(maxsplit=1)[0].lower()
        if first == "rack":
            if cables:
                out.errors.append(_error(n, LineError(
                    "Write the racks first, then the cables.", t, (0, 4),
                    "Move this rack above the cables' lines.")))  # fmt: skip
                continue
            blocks.append([(n, t)])
        elif rackbuild._UNIT.match(first):
            if not blocks or cables:
                out.errors.append(_error(n, LineError(
                    "A device goes under its rack's line.", t, (0, len(first)),
                    "Start the rack with: rack A, generic-4-post-42u")))  # fmt: skip
                continue
            blocks[-1].append((n, t))
        else:
            cables.append((n, t))
    if not blocks:
        out.errors.append(LineError("A cross-connect needs its racks.",
                                    hint="Start with: rack A, generic-4-post-42u"))  # fmt: skip
        return out
    for block in blocks:
        numbers = [n for n, _ in block]
        rack, problems = rackbuild._checked("\n".join(t for _, t in block))
        found = [e for e in problems if getattr(e, "kind", "") != "airflow"]
        for e in found:
            k = numbers[getattr(e, "line", 1) - 1]
            out.errors.append(_error(k, e))
        if rack is not None and not found:
            out.racks.append(rack)
    if out.errors:
        return out
    seen: dict[str, int] = {}
    for block, rack in zip(blocks, out.racks, strict=True):
        for (n, t), dev in zip(block[1:], rack.devices, strict=True):
            if dev.label in seen:
                e = LineError(f"Two devices are named “{dev.label}” (line {seen[dev.label]}).",
                              t, None, "Name them apart: a cable names its device.")  # fmt: skip
                out.errors.append(_error(n, e))
            seen.setdefault(dev.label, n)
    if out.errors:
        return out
    return _land(out, Plant.from_racks(out.racks), cables)


def _land(out: _Read, plant: Plant, cables: Sequence[tuple[int, str]]) -> _Read:
    """Reads the cables' lines, each with its number, onto the devices of a plant."""
    out.plant = plant
    for n, t in cables:
        try:
            line = _cable(n, t, plant)
        except LineError as e:
            out.errors.append(_error(n, e, t))
            continue
        except ValueError as e:
            out.errors.append(_error(n, LineError(str(e), t)))
            continue
        out.lines.append(line)
        plant.cables.append(line.cable)
    return out


def diagnose_cables(racks: list[Rack], cables: Sequence[str]) -> list[LineError]:
    """Every problem with some cables' lines between racks that are there already, read onto their
    devices with the ports of the modules in them. A device counts when it has a name of its own.

    Parameters
    ----------
    racks
        The racks.
    cables
        A line for each cable, as a cross-connect's text has them.

    Returns
    -------
    list[LineError]
        Every problem found; ``line`` is its cable's place in the list, from 1.
    """
    named = [d for r in racks for d in r.devices if d.name]
    times = Counter(d.name for d in named)
    plant = Plant({d.name: d.ports_type for d in named if times[d.name] == 1})
    r = _land(_Read("", racks, None, [], list(cables), []), plant, list(enumerate(cables, 1)))
    for e in r.errors:
        for name, n in times.items():
            if n > 1 and f"No device “{name}”" in e.message:
                e.hint = f"{n} devices have that name: name them apart."
    return r.errors or _problems(r)


def _checked(text: str) -> tuple[CrossConnect | None, list[LineError]]:
    """The cross-connect the text describes, or every problem with it, from one reading of the
    text."""
    r = _read(text)
    errors = r.errors or _problems(r)
    if errors or r.plant is None:
        return None, errors
    return CrossConnect(r.racks, r.plant, r.name, r.texts), []


def diagnose(text: str) -> list[LineError]:
    """Every problem with a cross-connect's text, each a ``LineError`` with its ``line``
    (from 1, counting the lines that hold something), its words and a hint; empty when it is
    good. Lines that do not read are all listed; the plant's checks run when every line
    reads.

    Parameters
    ----------
    text
        The cross-connect's text.

    Returns
    -------
    list[LineError]
        Every problem found.
    """
    return _checked(text)[1]


def parse(text: str) -> CrossConnect:
    """The cross-connect the text describes (see the module docs). Raises ``LineError`` for its
    first problem.

    Parameters
    ----------
    text
        The cross-connect's text.

    Returns
    -------
    CrossConnect
        The cross-connect.

    Raises
    ------
    LineError
        A line does not read, or the plant has a problem.
    """
    xc, found = _checked(text)
    if xc is None:
        raise found[0]
    return xc


# --- writing ---------------------------------------------------------------------------------


def _ports(terms: tuple[Termination, ...]) -> str:
    """``1-4``, ``1 + 5`` or ``MPO 1``: the ports of one end, numbered runs as ranges."""
    names = [t.port for t in terms]
    groups: list[list[str]] = []
    for p in names:
        prev = groups[-1][-1] if groups else ""
        if p.isdigit() and prev.isdigit() and int(p) == int(prev) + 1:
            groups[-1].append(p)
        else:
            groups.append([p])
    return " + ".join(g[0] if len(g) == 1 else f"{g[0]}-{g[-1]}" for g in groups)


def describe_end(terms: tuple[Termination, ...]) -> str:
    """One end of a cable as a line writes it: ``FP-A1 1-2`` or ``FP-A1 rear MPO 1``.

    Parameters
    ----------
    terms
        The end's terminations.

    Returns
    -------
    str
        The end, as a line writes it.

    Examples
    --------
    >>> describe_end((Termination("FP-A1", "rear", "MPO 1"),))
    'FP-A1 rear MPO 1'
    >>> describe_end((Termination("SW-1", "interface", "1"),))
    'SW-1 interface 1'
    """
    devices = {(t.device, t.side) for t in terms}
    if len(devices) != 1:
        raise ICTDesignError("A line writes one device and side for each end of a cable.")
    device, side = devices.pop()
    where = f" {side}" if side != "front" else ""
    return f"{_quoted(device)}{where} {_ports(terms)}"


def describe_cable(cable: Cable) -> str:
    """The canonical line for one cable.

    Parameters
    ----------
    cable
        The cable.

    Returns
    -------
    str
        The line.

    Examples
    --------
    >>> from ictdesign.cabling.connections import Cable, Termination
    >>> a = (Termination("SW-1", "front", "1"),)
    >>> b = (Termination("PP-1", "front", "1"),)
    >>> describe_cable(Cable(a, b, type="cat6a", length=3, label="Uplink"))
    'SW-1 1 to PP-1 1, cat6a, 3 m, label "Uplink"'
    """
    from .chain import describe_item

    head = f"{describe_end(cable.a_terminations)} to {describe_end(cable.b_terminations)}"
    if cable.assembly is not None:
        out = [head, describe_item(cable.assembly)]
    else:
        out = [head, cable.type or "cat6a"]
        if cable.length is not None:
            out.append(f"{cable.length:g} {cable.length_unit}")
        if cable.label:
            out.append(f'label "{cable.label}"')
    if cable.status != "connected":
        out.append(f"status {cable.status}")
    return ", ".join(out)


def _run(plant: Plant, start: Termination, connectors: int, positions: int,
         used: set[Termination]) -> tuple[Termination, ...]:  # fmt: skip
    """The free ports that an end of so many plugs lands on from ``start`` on, in the device's
    order; none when a port it needs is taken or isn't there."""
    names = plant.port_names(start.device, start.side)
    at, lanes = names.index(start.port), connectors * positions
    found: list[Termination] = []
    for name in names[at:]:
        t = replace(start, port=name)
        if t in used or plant.template(t) != plant.template(start):
            break
        found.append(t)
        # A port a plug, or a port that takes them all (a duplex interface on a duplex cord).
        if len(found) == connectors or len(found) * plant.positions(start) == lanes:
            return tuple(found)
    return ()


def _of_length(asm: Assembly, length: float, unit: str) -> Assembly:
    """An assembly in another length, named for it."""
    if unit == asm.length_unit and close(asm.length, length):
        return asm
    was = f", {asm.length:g} {asm.length_unit}"
    name = f"{asm.name.removesuffix(was)}, {length:g} {unit}"
    return replace(asm, slug="", part_number="", name=name, length=length, length_unit=unit)


_COPPER = {"8p8c", "110-punch"}  # the ports that plain twisted pair ends on
_TWISTED_PAIR = ("cat6a", "cat6", "cat5e")


def _fitting(plant: Plant, a: Termination, b: Termination, used: set[Termination],
             length: float | None = None, unit: str = "m") -> Iterator[Cable]:  # fmt: skip
    """The cables of ``cords_between``, for two ports that are there and free."""
    for listed in assemblies().values():
        p = listed.profile
        for one, other in ((a, b), (b, a)):  # a breakout goes one way round only
            ends_a = _run(plant, one, p.a_connectors, p.a_positions, used)
            ends_b = _run(plant, other, p.b_connectors, p.b_positions, used | set(ends_a))
            if not ends_a or not ends_b:
                continue
            asm = listed if length is None else _of_length(listed, length, unit)
            cable = Cable(ends_a, ends_b, asm, label=asm.label, color=asm.color)
            if not Plant(plant.devices, [cable]).problems():
                yield cable
                break
    if all(plant.template(t).type in _COPPER for t in (a, b)):  # type: ignore[union-attr]
        for kind in _TWISTED_PAIR:
            yield Cable((a,), (b,), type=kind, length=length, length_unit=unit)


def fits(plant: Plant, cable: Cable) -> bool:
    """Whether a cable goes into the ports it ends at, whatever else is in them.

    Parameters
    ----------
    plant
        The devices.
    cable
        The cable. It needn't be one of the plant's.

    Returns
    -------
    bool
        Whether the ports are there and take its plugs. Plain twisted pair needs copper ports at
        both ends.

    Examples
    --------
    >>> plant = parse('''
    ... rack A, generic-4-post-42u
    ... U40 FP-A1, fiber-enclosure-1u
    ... U38 SW-A1, switch-48-1u
    ... ''').plant
    >>> a, b = Termination("FP-A1", "front", "3"), Termination("SW-A1", "interface", "1")
    >>> fits(plant, Cable([a], [b], type="cat6a"))
    False
    """
    if not cable.assembly and cable.type in _TWISTED_PAIR:
        ends = (*cable.a_terminations, *cable.b_terminations)
        if not all((p := plant.template(t)) is not None and p.type in _COPPER for t in ends):
            return False
    return not Plant(plant.devices, [cable]).problems()


def cords_between(plant: Plant, a: Termination, b: Termination, *,
                  length: tuple[float, str] | None = None) -> list[Cable]:  # fmt: skip
    """The cables that could join two ports: one for each listed assembly whose plugs fit both
    (``cabling.assemblies``), then, between copper ports, plain twisted pair.

    A cord with several plugs takes the ports after the given one too, when they are free.

    Parameters
    ----------
    plant
        The devices, and the cables already between them.
    a, b
        The two ports.
    length
        The length of each and its unit, such as ``(2, "m")`` or ``(7, "ft")``; its listed length by
        default, and none for plain cable.

    Returns
    -------
    list[Cable]
        The cables, none of them added to the plant. Empty when nothing listed fits both.

    Raises
    ------
    PlantError
        A port isn't there or has a cable, both are the same port, or the length isn't above 0.

    Examples
    --------
    >>> plant = parse('''
    ... rack A, generic-4-post-42u
    ... U40 FP-A1, fiber-enclosure-1u
    ... U38 SW-A1, switch-48-1u
    ... ''').plant
    >>> a, b = Termination("FP-A1", "front", "3"), Termination("SW-A1", "interface", "uplink1")
    >>> for cable in cords_between(plant, a, b):
    ...     print(describe_cable(cable))
    FP-A1 3-4 to SW-A1 interface uplink1, lc-lc-duplex-om4-2m
    FP-A1 3-4 to SW-A1 interface uplink1, lc-lc-duplex-os2-3m
    """
    size, unit = length or (None, "m")
    if size is not None and not size > 0:
        raise PlantError("Give a length above 0.")
    if unit not in LENGTH_UNITS:
        raise PlantError(f"A length is in {', '.join(LENGTH_UNITS)}, not {unit}.")
    used = {t for c in plant.cables for t in (*c.a_terminations, *c.b_terminations)}
    for t in (a, b):
        if plant.template(t) is None:
            raise PlantError(f"There is no port {t}.")
        if t in used:
            raise PlantError(f"{t} has a cable already. Each port takes one.")
    if a == b:
        raise PlantError("A cable cannot end on the same port at both ends.")
    return list(_fitting(plant, a, b, used, size, unit))


def ports_for(plant: Plant, port: Termination) -> list[Termination]:
    """The free ports that some cable of ``cords_between`` could join to a port.

    Parameters
    ----------
    plant
        The devices, and the cables already between them.
    port
        The port, which has no cable yet.

    Returns
    -------
    list[Termination]
        The ports, device by device.

    Raises
    ------
    PlantError
        The port isn't there or has a cable.
    """
    used = {t for c in plant.cables for t in (*c.a_terminations, *c.b_terminations)}
    if plant.template(port) is None:
        raise PlantError(f"There is no port {port}.")
    if port in used:
        raise PlantError(f"{port} has a cable already. Each port takes one.")
    found = []
    for device in plant.devices:
        for side in SIDES:
            for name in plant.port_names(device, side):
                t = Termination(device, side, name)
                if t not in used and t != port and any(_fitting(plant, port, t, used)):
                    found.append(t)
    return found


def cords_after(plant: Plant, cable: Cable, count: int) -> list[Cable]:
    """A cable and more like it on the next ports of both ends: ``count`` in all.

    Parameters
    ----------
    plant
        The devices, and the cables already between them, ``cable`` not among them.
    cable
        The first one, as ``cords_between`` gives it.
    count
        How many in all.

    Returns
    -------
    list[Cable]
        The cables, none of them added to the plant.

    Raises
    ------
    PlantError
        There aren't that many free ports in a row, or ``count`` is under 1.

    Examples
    --------
    >>> plant = parse('''
    ... rack A, generic-4-post-42u
    ... U40 PP-1, patch-panel-24-1u
    ... U38 SW-1, switch-48-1u
    ... ''').plant
    >>> first = Cable((Termination("PP-1", "front", "5"),),
    ...               (Termination("SW-1", "interface", "1"),), type="cat6a", length=1)
    >>> for c in cords_after(plant, first, 2):
    ...     print(describe_cable(c))
    PP-1 5 to SW-1 interface 1, cat6a, 1 m
    PP-1 6 to SW-1 interface 2, cat6a, 1 m
    """
    if count < 1:
        raise PlantError("Ask for 1 cable or more.")
    found = list(islice(_row(plant, cable), count))
    if len(found) < count:
        raise PlantError(f"There are free ports for {len(found)} of these in a row, not {count}.")
    return found


def _row(plant: Plant, cable: Cable) -> Iterator[Cable]:
    """A cable, and more like it for as long as the next ports of both ends are free and alike."""
    used = {t for c in plant.cables for t in (*c.a_terminations, *c.b_terminations)}
    while True:
        yield cable
        used |= {*cable.a_terminations, *cable.b_terminations}
        ends = []
        for terms in (cable.a_terminations, cable.b_terminations):
            names = plant.port_names(terms[-1].device, terms[-1].side)
            at = names.index(terms[-1].port) + 1
            after = [replace(terms[-1], port=n) for n in names[at : at + len(terms)]]
            kind = plant.template(terms[-1])
            if len(after) < len(terms) or any(
                t in used or plant.template(t) != kind for t in after
            ):
                return
            used |= set(after)
            ends.append(tuple(after))
        cable = replace(cable, a_terminations=ends[0], b_terminations=ends[1])


def cords_from(plant: Plant, a: str, b: str, count: int | None = None) -> list[Cable]:
    """Cables from one device to another, on the free ports of both in order: for a panel that is
    put in beside a switch.

    They start at the first free port of ``a`` that a cable of ``cords_between`` joins to a free
    port of ``b``, interfaces before the front and the front before the rear, and go on from both.

    Parameters
    ----------
    plant
        The devices, and the cables already between them.
    a, b
        The names of the two devices.
    count
        How many cables. As many as there are ports for in a row by default.

    Returns
    -------
    list[Cable]
        The cables, none of them added to the plant. Empty when nothing listed joins the two.

    Raises
    ------
    PlantError
        There is no such device, or there aren't ``count`` free ports in a row.

    Examples
    --------
    >>> plant = parse('''
    ... rack A, generic-4-post-42u
    ... U40 PP-1, patch-panel-24-1u
    ... U38 SW-1, switch-48-1u
    ... PP-1 1 to SW-1 interface 1, cat6a, 1 m
    ... ''').plant
    >>> cords = cords_from(plant, "SW-1", "PP-1")
    >>> len(cords), str(cords[0].a_terminations[0]), str(cords[0].b_terminations[0])
    (23, 'SW-1 interface 2', 'PP-1 front 2')
    """
    for name in (a, b):
        if name not in plant.devices:
            raise PlantError(f"There is no device “{name}”.")
    used = {t for c in plant.cables for t in (*c.a_terminations, *c.b_terminations)}

    def free(device: str) -> list[Termination]:
        ports = (Termination(device, side, name) for side in ("interface", "front", "rear")
                 for name in plant.port_names(device, side))  # fmt: skip
        return [t for t in ports if t not in used]

    there, tried = free(b), set()
    for one in free(a):
        # Ports of one kind take the same cables, so one of each is tried.
        if (like := (one.side, plant.template(one))) in tried:
            continue
        tried.add(like)
        for other in there:
            if one != other and (first := next(_fitting(plant, one, other, used), None)):
                if count is not None:
                    return cords_after(plant, first, count)
                return list(_row(plant, first))
    return []


def describe(xc: CrossConnect) -> str:
    """The canonical text for a cross-connect: its name, each rack (``rackbuild.describe``),
    then a line for each cable; ``parse`` reads it back to an equal one.

    Parameters
    ----------
    xc
        The cross-connect.

    Returns
    -------
    str
        The text.
    """
    out = [f"cross-connect {_quoted(xc.name)}"] if xc.name else []
    out += [rackbuild.describe(r) for r in xc.racks]
    out += [describe_cable(c) for c in xc.plant.cables]
    return "\n".join(out)


__all__ = ["CrossConnect", "cords_after", "cords_from", "cords_between", "describe",
           "describe_cable", "describe_end", "diagnose", "fits", "parse", "ports_for"]  # fmt: skip
