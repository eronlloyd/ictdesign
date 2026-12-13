"""Cable channels from lines of text, one item a line, or chained together like a schematic.

A channel is its items in order, from the port at one end to the port at the other
(``cabling.channels``). As text, each item is a line, or items share a line split by ``|``::

    channel "Switch to server"
    equipment Switch, 2 × LC/UPC
    2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
    part lc-adapter, panel AD02-35
    2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
    equipment Server, 2 × LC/UPC

An item is one of:

* an assembly: its line (``cabling.build``), its part number, or a generic assembly's slug,
  optionally after ``cord``, ``trunk``, ``breakout`` or ``assembly``;
* ``equipment NAME, PLUGS``: a port at an end, such as ``equipment Switch, 2 × LC/UPC``;
* ``part SLUG``: a join from ``parts.joins`` (``lc-adapter``, ``cassette-mpo12-lc12``,
  ``fusion-splice-40``), with options ``count``, ``label``, ``panel`` and ``flip`` (yes or
  no); a join's slug alone works too;
* ``bulk NAME, TYPE, LENGTH``: cable with bare ends for splicing or punching down, with
  options ``a`` and ``b`` (a factory plug, for a pigtail) and ``outside plant``;
* ``unit KIND, HYBRID``: one unit of a hybrid cable (``cabling.hybrids``), ``fiber``,
  ``twisted-pair`` or ``coax``, the hybrid by its line or part number.

An optional first line ``channel NAME`` names the channel. Blank lines and lines starting
with ``#`` are skipped. ``describe`` writes the canonical text, which ``parse`` reads back to
an equal channel; a generic assembly keeps its slug:

>>> text = '''
... equipment Switch, 2 × LC/UPC
... lc-lc-duplex-om4-2m
... part lc-adapter, panel AD02-35
... 2 x LC/UPC -> 2 x LC/UPC, OM4, 2 m
... equipment Server, 2 × LC/UPC
... '''
>>> ch = parse(text)
>>> ch.length_m, [type(it).__name__ for it in ch.items]
(4.022, ['Equipment', 'Assembly', 'Part', 'Assembly', 'Equipment'])
>>> print(describe(ch))
equipment Switch, 2 × LC/UPC
lc-lc-duplex-om4-2m
part lc-adapter, panel AD02-35
2 × LC/UPC → 2 × LC/UPC, OM4, 2 m, type B
equipment Server, 2 × LC/UPC

``parse`` refuses a channel with a problem, as ``Channel.problems`` finds them, and points at
the item; ``diagnose`` lists every problem instead:

>>> print(diagnose("equipment Switch, 2 × LC/UPC | equipment Server, 2 × LC/UPC")[0])
Item 2: Two sockets meet at items 1 and 2: join them with a cord.
  equipment Server, 2 × LC/UPC
  ^^^^^^^^^^^^^^^^^^^^^^^^^^^^

``Chain`` builds the same channel item by item, as ``Build`` builds an assembly; an item is
a ``Port``, a ``Join``, a ``Run`` of bulk cable, a line of text, a ``Build``, or any model
object (``Equipment``, ``Assembly``, ``Part``, ``Bulk``):

>>> with Chain() as c:
...     c += Port("Switch", "2 × LC/UPC")
...     c += "lc-lc-duplex-om4-2m"
...     c += Join("lc-adapter").panel("AD02-35")
...     c += "2 × LC/UPC → 2 × LC/UPC, OM4, 2 m"
...     c += Port("Server", "2 × LC/UPC")
>>> c.channel() == ch
True
"""

import difflib
import re
from dataclasses import dataclass

from ..lines import Word as _Word
from ..lines import fields as _fields
from ..lines import strip as _strip
from ..lines import unquote as _unquote
from ..parts.joins import joins
from .assemblies import LENGTH_UNITS, Assembly, End, assemblies
from .build import (
    ARROWS,
    Build,
    BuildError,
    _end,
    _media,
    media_name,
    resolve,
)  # fmt: skip
from .build import (
    describe as describe_assembly,
)
from .build import (
    diagnose as diagnose_assembly,
)
from .catalog import CODES, _is_mt
from .channels import Bulk, Channel, Equipment, Item, Part

KEYWORDS = ("channel", "equipment", "part", "bulk", "unit")
_ASSEMBLY_WORDS = ("cord", "trunk", "breakout", "assembly")
_ALIASES = {"port": "equipment", "join": "part", "run": "bulk"}
PART_OPTIONS = ("count", "label", "panel", "flip")
BULK_OPTIONS = ("a", "b", "outside plant")
_LENGTH = re.compile(r"^(\d+(?:\.\d+)?)\s*([A-Za-z]+)$")
_BARE = re.compile(r"^[^,|\"#]*[^,|\"#\s]$")  # written without quotes
_HINTS = {  # for the channel problems whose message does not already say what to do
    "connector": "Use plugs that fit the next part, or a part that takes them.",
    "count": "Match the plugs to the ports, or give the part a count.",
    "polish": "Use APC plugs on both sides of the adapter, or UPC on both.",
}


@dataclass(frozen=True, slots=True)
class _Item:
    """An item's text, where it is (from 1), and what it reads as."""

    n: int
    text: str
    item: Item | None = None
    error: BuildError | None = None


def _error(n: int, e: BuildError, text: str) -> BuildError:
    """``e`` as an error of item ``n``, pointing into that item's text."""
    message = e.message if e.message.startswith(f"Item {n} ") else f"Item {n}: {e.message}"
    out = BuildError(message, e.text or text, e.span, e.hint)
    out.item = n  # type: ignore[attr-defined]
    return out


def _pieces(text: str) -> list[str]:
    """The items' texts, in order: lines, split again at ``|`` outside quotes."""
    out = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        start, quoted = 0, False
        for i, ch in enumerate(line):
            if ch == '"':
                quoted = not quoted
            elif ch == "|" and not quoted:
                out.append(line[start:i].strip())
                start = i + 1
        out.append(line[start:].strip())
    return [p for p in out if p]


def _keyword(text: str) -> tuple[str, _Word]:
    """The item's first word (with its aliases resolved), and the rest of it."""
    first = text.split(maxsplit=1)[0] if text else ""
    rest = _strip(text, len(first), len(text))
    key = first.lower()
    return _ALIASES.get(key, key), rest


def _value(text: str) -> str:
    return _unquote(text.strip())


def _options(text: str, fields: list[_Word], allowed: tuple[str, ...]) -> dict[str, _Word]:
    out: dict[str, _Word] = {}
    for f in fields:
        low = f.text.lower()
        key = next((k for k in allowed if low == k or low.startswith((k + " ", k + "="))), "")
        if not key:
            raise BuildError(f"“{f.text}” is not an option here.", text, (f.start, f.end),
                             _suggest(low.split()[0] if low else low, allowed)
                             or f"Options are {', '.join(allowed)}.")  # fmt: skip
        if key in out:
            raise BuildError(f"{key} is given twice.", text, (f.start, f.end))
        start = f.start + len(key) + (1 if len(f.text) > len(key) else 0)
        out[key] = _strip(text, min(start, f.end), f.end)
    return out


def _suggest(word: str, choices) -> str:
    found = difflib.get_close_matches(word.lower(), list(choices), n=1, cutoff=0.5)
    return f"Did you mean {found[0]}?" if found else ""


def _port_plug(text: str, word: _Word) -> tuple[str, int, str]:
    """An equipment port's plugs, as ``2 × LC/UPC``: connector, count and polish."""
    e = _end(text, word)
    name = CODES[e.end.connector]
    if e.end.pins:
        raise BuildError("An equipment port takes no pins here.", text, (word.start, word.end),
                         f"Write {name} with its polish only.")  # fmt: skip
    if _is_mt(e.end.connector) and e.positions:
        raise BuildError(
            "An equipment port takes no fiber count here.",
            text,
            (word.start, word.end),
            f"Write {name}, not {name}-{e.positions}.",
        )
    return e.end.connector, e.count, e.end.polish


def _equipment(text: str, rest: _Word) -> Equipment:
    fields = _fields(text[: rest.end])
    fields[0] = _strip(text, rest.start, fields[0].end)
    if len(fields) != 2 or not fields[0].text:
        raise BuildError("Equipment is its name and its plugs.", text, (0, len(text)),
                         "Write it as: equipment Switch, 2 × LC/UPC")  # fmt: skip
    connector, ports, polish = _port_plug(text, fields[1])
    return Equipment(_value(fields[0].text), connector, ports, polish)


def _part(text: str, rest: _Word) -> Part:
    fields = _fields(text[: rest.end])
    head = _strip(text, rest.start, fields[0].end)
    slug = head.text.lower()
    if slug not in joins():
        raise BuildError(f"“{head.text}” is not a part.", text, (head.start, head.end),
                         _suggest(slug, joins()) or
                         "Name a join from parts.joins, such as lc-adapter.")  # fmt: skip
    opts = _options(text, fields[1:], PART_OPTIONS)
    count = 0
    if "count" in opts:
        w = opts["count"]
        if not w.text.isdigit() or int(w.text) < 1:
            raise BuildError(f"“{w.text}” is not a count.", text, (w.start, w.end),
                             "Write a whole number of parts, such as count 2.")  # fmt: skip
        count = int(w.text)
    flip = None
    if "flip" in opts:
        w = opts["flip"]
        word = w.text.lower() or "yes"
        if word not in ("yes", "no"):
            raise BuildError(f"“{w.text}” is not yes or no.", text, (w.start, w.end),
                             "Write flip yes, or flip no.")  # fmt: skip
        flip = word == "yes"
    label = _value(opts["label"].text) if "label" in opts else ""
    panel = _value(opts["panel"].text) if "panel" in opts else ""
    return Part(slug, count, label, panel, flip)


def _bulk(text: str, rest: _Word) -> Bulk:
    fields = _fields(text[: rest.end])
    fields[0] = _strip(text, rest.start, fields[0].end)
    if len(fields) < 3 or not fields[0].text:
        raise BuildError("Bulk cable is its name, cable type and length.", text,
                         (0, len(text)),
                         "Write it as: bulk Horizontal, Cat6A, 85 m")  # fmt: skip
    name, media, length = fields[:3]
    cable_type = _media().get(media.text.upper())
    if cable_type is None:
        raise BuildError(f"“{media.text}” is not a cable type.", text, (media.start, media.end),
                         "Use OS2, OM4, Cat6A or a NetBox cable type.")  # fmt: skip
    m = _LENGTH.match(length.text)
    if not m or m.group(2).lower() not in LENGTH_UNITS:
        raise BuildError(f"“{length.text}” is not a length.", text, (length.start, length.end),
                         f"Write a number and a unit, such as 85 m "
                         f"({', '.join(LENGTH_UNITS)}).")  # fmt: skip
    opts = _options(text, fields[3:], BULK_OPTIONS)
    ends: dict[str, End | None] = {"a": None, "b": None}
    for side in ("a", "b"):
        if side in opts:
            e = _end(text, opts[side])
            if e.count != 1:
                raise BuildError("A pigtail has one plug at an end.", text,
                                 (opts[side].start, opts[side].end))  # fmt: skip
            ends[side] = e.end
    meters = float(m.group(1)) * LENGTH_UNITS[m.group(2).lower()]
    return Bulk(_value(name.text), cable_type, round(meters, 6), ends["a"], ends["b"],
                "outside plant" in opts)  # fmt: skip


def _assembly(text: str, rest: _Word) -> Assembly:
    from .hybrids import is_hybrid

    ref = rest.text
    if is_hybrid(ref):
        raise BuildError("A channel follows one unit of a hybrid cable.", text,
                         (rest.start, rest.end),
                         f"Name the unit: unit fiber, {ref}")  # fmt: skip
    if any(a in ref for a in ARROWS):
        found = diagnose_assembly(ref)
        if found:
            e = found[0]
            span = (e.span[0] + rest.start, e.span[1] + rest.start) if e.span else None
            raise BuildError(e.message, text, span, e.hint)
    return resolve(ref)


def _unit(text: str, rest: _Word) -> Assembly:
    from . import hybrids

    kind, comma, _ = rest.text.partition(",")
    kind = kind.strip().lower()
    if not comma or kind not in hybrids.KINDS:
        raise BuildError("A hybrid's unit is its kind, then the hybrid's line or part number.",
                         text, (0, len(text)),
                         "Write it as: unit fiber, 2 × LC/UPC → 2 × LC/UPC, "
                         "OS2 + 2 × 12 AWG Cu stranded, 30 m")  # fmt: skip
    start = text.index(",", rest.start) + 1
    ref = _strip(text, start, len(text))
    if any(a in ref.text for a in ARROWS):
        found = hybrids.diagnose(ref.text)
        if found:
            e = found[0]
            span = (e.span[0] + ref.start, e.span[1] + ref.start) if e.span else None
            raise BuildError(e.message, text, span, e.hint)
        h = hybrids.parse(ref.text)
    else:
        h = hybrids.from_part_number(ref.text)
        problems = hybrids.checks(h)
        if problems:
            raise BuildError(problems[0], text, (ref.start, ref.end))
    try:
        return hybrids.unit_of(h, kind)
    except ValueError as e:
        raise BuildError(str(e), text, (rest.start, rest.start + len(kind))) from None


def _read(n: int, text: str) -> _Item:
    key, rest = _keyword(text)
    try:
        if key == "equipment":
            item: Item = _equipment(text, rest)
        elif key == "part":
            item = _part(text, rest)
        elif key == "bulk":
            item = _bulk(text, rest)
        elif key == "unit":
            item = _unit(text, rest)
        elif key in _ASSEMBLY_WORDS:
            item = _assembly(text, rest)
        elif text.lower() in joins():
            item = Part(text.lower())
        elif key == "channel":
            raise BuildError("Name the channel on its first line only.", text, (0, len(text)))
        else:
            try:
                item = _assembly(text, _Word(text, 0, len(text)))
            except BuildError as e:
                if any(a in text for a in ARROWS):
                    raise
                first = text.split()[0] if text.split() else text
                raise BuildError(f"“{first}” starts no item.", text, (0, len(first)),
                                 _suggest(first, (*KEYWORDS[1:], *_ASSEMBLY_WORDS))
                                 or "Start with equipment, part or bulk, or write an "
                                 "assembly's line, part number or slug.") from e  # fmt: skip
    except BuildError as e:
        return _Item(n, text, error=_error(n, e, text))
    except ValueError as e:
        return _Item(n, text, error=_error(n, BuildError(str(e), text), text))
    return _Item(n, text, item)


def _items(text: str) -> tuple[str, list[_Item]]:
    pieces = _pieces(text)
    name = ""
    if pieces and _keyword(pieces[0])[0] == "channel":
        name = _value(_keyword(pieces[0])[1].text)
        pieces = pieces[1:]
    return name, [_read(n, p) for n, p in enumerate(pieces, 1)]


def _problems(name: str, items: list[_Item]) -> list[BuildError]:
    if not items:
        return [BuildError("A channel has at least one item.", hint="Start with equipment.")]
    ch = Channel(tuple(it.item for it in items if it.item is not None), name=name)
    out = []
    for p in ch.problems():
        hint = _HINTS.get(p.kind, "")
        if not p.items:  # the whole channel's, such as its polarity
            e = BuildError(f"Channel: {p.message}", hint=hint)
            e.item = 0  # type: ignore[attr-defined]
            out.append(e)
            continue
        n = p.items[-1] + 1
        text = items[n - 1].text
        msg = re.sub(r"^Item \d+: ", "", p.message)
        out.append(_error(n, BuildError(msg, text, None, hint), text))
    return out


def diagnose(text: str) -> list[BuildError]:
    """Every problem with a channel's text, each a ``BuildError`` naming its item (``item``,
    from 1, or 0 for the whole channel, such as its polarity) with the item's text, a span in
    it and a hint; empty when the channel is good.
    Items that do not read are all listed; the channel's own checks run when every item
    reads."""
    name, items = _items(text)
    errors = [it.error for it in items if it.error]
    return errors or _problems(name, items)


def parse(text: str) -> Channel:
    """The channel the text describes (see the module docs). Raises ``BuildError`` for its
    first problem, an item that does not read or one ``Channel.problems`` finds."""
    found = diagnose(text)
    if found:
        raise found[0]
    name, items = _items(text)
    return Channel(tuple(it.item for it in items if it.item is not None), name=name)


def _quoted(value: str) -> str:
    return value if _BARE.match(value) and value == value.strip() else f'"{value}"'


def _plug_text(connector: str, count: int, polish: str) -> str:
    name = CODES[connector]
    plug = "/".join([name, *([polish.upper()] if polish else [])])
    return f"{count} × {plug}" if count > 1 else plug


def describe_item(item: Item) -> str:
    """The canonical line for one item of a channel.

    >>> describe_item(Part("cassette-mpo12-lc12", panel="AD02-35", flip=True))
    'part cassette-mpo12-lc12, panel AD02-35, flip yes'
    """
    if isinstance(item, Equipment):
        return (f"equipment {_quoted(item.name)}, "
                f"{_plug_text(item.connector, item.ports, item.polish)}")  # fmt: skip
    if isinstance(item, Assembly):
        from .hybrids import unit_source

        source = unit_source(item)
        if source:
            return f"unit {source}"
        if item.slug and assemblies().get(item.slug) == item:
            return item.slug
        return describe_assembly(item)
    if isinstance(item, Part):
        out = [f"part {item.slug}"]
        if item.count:
            out.append(f"count {item.count}")
        if item.label:
            out.append(f"label {_quoted(item.label)}")
        if item.panel:
            out.append(f"panel {_quoted(item.panel)}")
        if item.flip is not None:
            out.append(f"flip {'yes' if item.flip else 'no'}")
        return ", ".join(out)
    if isinstance(item, Bulk):
        m = item.length_m
        length = f"{m / 1000:g} km" if m >= 1000 else f"{m:g} m"
        out = [f"bulk {_quoted(item.name)}", media_name(item.type), length]
        for side, end in (("a", item.a), ("b", item.b)):
            if end is not None:
                out.append(f"{side} {_plug_text(end.connector, 1, end.polish)}"
                           + (f"/{end.pins}" if end.pins else ""))  # fmt: skip
        if item.outside_plant:
            out.append("outside plant")
        return ", ".join(out)
    raise BuildError(f"A {type(item).__name__} is not a channel item.")


def describe(ch: Channel) -> str:
    """The canonical text for a channel, one item a line, which ``parse`` reads back."""
    head = [f"channel {_quoted(ch.name)}"] if ch.name else []
    return "\n".join([*head, *(describe_item(it) for it in ch.items)])


# --- building item by item --------------------------------------------------------------------


class Port:
    """A port at an end of the channel: ``Port("Switch", "2 × LC/UPC")``."""

    def __init__(self, name: str, plugs: str):
        text = f"equipment {_quoted(name)}, {plugs}"
        self.item = _read(0, text)
        if self.item.error:
            raise self.item.error


class Join:
    """A join from ``parts.joins``, with ``count``, ``label``, ``panel`` and ``flip`` chained
    on: ``Join("cassette-mpo12-lc12").panel("AD02-35").flip()``."""

    def __init__(self, slug: str):
        if slug not in joins():
            raise BuildError(f"“{slug}” is not a part.", hint=_suggest(slug, joins()))
        self.part = Part(slug)

    def _set(self, **kw) -> Join:
        from dataclasses import replace

        self.part = replace(self.part, **kw)
        return self

    def count(self, n: int) -> Join:
        return self._set(count=n)

    def label(self, text: str) -> Join:
        return self._set(label=text)

    def panel(self, name: str) -> Join:
        return self._set(panel=name)

    def flip(self, yes: bool = True) -> Join:
        return self._set(flip=yes)


class Run:
    """Bulk cable with bare ends: ``Run("Horizontal", "Cat6A").length(85)``; ``a`` and ``b``
    put a factory plug on an end, and ``outside_plant`` marks it outdoor."""

    def __init__(self, name: str, type: str):
        self.name, self.type = name, type
        self.length_text, self.ends, self.osp = "", {"a": "", "b": ""}, False

    def length(self, value: float, unit: str = "m") -> Run:
        self.length_text = f"{value:g} {unit}"
        return self

    def a(self, plug: str) -> Run:
        self.ends["a"] = plug
        return self

    def b(self, plug: str) -> Run:
        self.ends["b"] = plug
        return self

    def outside_plant(self) -> Run:
        self.osp = True
        return self

    def line(self) -> str:
        if not self.length_text:
            raise BuildError("The run needs a length.", hint="Chain .length(85) on the Run.")
        out = [f"bulk {_quoted(self.name)}", self.type, self.length_text]
        out += [f"{side} {plug}" for side, plug in self.ends.items() if plug]
        return ", ".join(out + (["outside plant"] if self.osp else []))


Element = Port | Join | Run | Build | str | Equipment | Assembly | Part | Bulk


class Chain:
    """A channel built by adding its items in order, as a ``Schematic`` adds its own.
    ``channel()`` makes it, with the same checks and messages as ``parse``; ``str()`` gives
    its text."""

    def __init__(self, name: str = ""):
        self.name = name
        self.items: list[Item] = []

    def __enter__(self) -> Chain:
        return self

    def __exit__(self, *exc) -> None:
        return None

    def __iadd__(self, element: Element) -> Chain:
        self.add(element)
        return self

    def add(self, element: Element) -> Item:
        """Add the next item and return it as the channel holds it. A string is read as an
        item's line, as ``parse`` reads it; an error names the item by its place."""
        n = len(self.items) + 1
        item: Item
        if isinstance(element, (Equipment, Assembly, Part, Bulk)):
            item = element
        elif isinstance(element, Port):
            item = element.item.item  # type: ignore[assignment]
        elif isinstance(element, Join):
            item = element.part
        elif isinstance(element, Build):
            item = element.assembly()
        else:
            text = element.line() if isinstance(element, Run) else str(element).strip()
            read = _read(n, text)
            if read.error:
                raise read.error
            item = read.item  # type: ignore[assignment]
        self.items.append(item)
        return item

    def text(self) -> str:
        """The channel's text, which ``parse`` reads (its checks come with ``channel()``)."""
        return describe(Channel(tuple(self.items), name=self.name))

    def channel(self) -> Channel:
        """The channel, checked as ``parse`` checks its text."""
        text = [describe_item(it) for it in self.items]
        found = _problems(
            self.name,
            [_Item(n, t, it) for n, (t, it) in enumerate(zip(text, self.items, strict=True), 1)],
        )
        if found:
            raise found[0]
        return Channel(tuple(self.items), name=self.name)

    def __str__(self) -> str:
        return self.text()


__all__ = [
    "BULK_OPTIONS", "KEYWORDS", "PART_OPTIONS", "Chain", "Join", "Port", "Run", "describe",
    "describe_item", "diagnose", "parse",
]  # fmt: skip
