"""Splice plans from lines of text: the cables on each side of a closure, then the splices.

A plan is written as the closure is worked: the cables and splitters on its A and B sides,
then a line for each run of splices from A-side fibers to B-side fibers::

    splice plan "SC-12 splice closure", trays of 12
    a F1, 24 fibers
    a D1, 12 fibers
    b F2, 24 fibers
    b SP1, splitter 1×8
    F1 1-12 to F2 1-12
    F1 13 to SP1 in
    D1 1-8 to SP1 out 1-8

A cable line is its side, ``a`` or ``b``, its name and its fiber count, with ``N per tube``
when its tubes do not hold 12; a splitter's is its side, its name and ``splitter 1×8`` (or
``2×32``), and an unbalanced splitter's or a tap's gives each output's share in percent:
``tap 10/90``, ``splitter 5/15/80``. A splice line is the A side's cable and fibers, ``to``,
and the B side's: a fiber (``13``) or a run of them (``1-12``), and for a splitter ``in``
(``in 2`` when it has two) or ``out`` with its outputs (``out 1-8``). ``mechanical`` marks
mechanical splices, and
``tray 3`` puts them in a tray; otherwise each run fills the trays in order, as
``SplicePlan.join`` does. The header line, ``splice plan [NAME][, trays of N]``, is optional;
blank lines, lines starting with ``#`` and ``|`` between lines work as in the other text
forms.

>>> plan = parse('''
... a F1, 24 fibers
... b F2, 24 fibers
... F1 1-12 to F2 1-12
... ''')
>>> len(plan.splices), plan.splices[-1]
(12, Splice(a_cable='F1', a_fiber=12, b_cable='F2', b_fiber=12, tray=1, slot=12, kind='fusion'))
>>> print(describe(plan))
a F1, 24 fibers
b F2, 24 fibers
F1 1-12 to F2 1-12

Problems point at the words they are about, as for any line: a fiber a cable doesn't have,
a fiber spliced twice, a run whose two ends differ in length, a cable on the wrong side:

>>> print(diagnose('''
... a F1, 24 fibers
... b F2, 24 fibers
... F1 1-12 to F2 1-8
... ''')[0])
Line 3: 12 fibers on the A side meet 8 on the B side. Give both sides the same count.
  F1 1-12 to F2 1-8
  ^^^^^^^^^^^^^^^^^
"""

import re
from dataclasses import dataclass

from ..lines import LineError, Word, fields, strip, suggest, unquote
from .splices import (
    SPLICE_KINDS,
    FiberCable,
    Item,
    Splice,
    SplicePlan,
    Splitter,
    check,
    strand,
)

_FIBERS = re.compile(r"^(\d+)\s*fibers?$", re.IGNORECASE)
_PER_TUBE = re.compile(r"^(\d+)\s*per\s+tube$", re.IGNORECASE)
_SPLITTER = re.compile(r"^splitter\s+(\d+)\s*[×xX*]\s*(\d+)$", re.IGNORECASE)
_UNBALANCED = re.compile(r"^(?:splitter|tap)\s+(\d+(?:\.\d+)?(?:\s*/\s*\d+(?:\.\d+)?)+)$",
                         re.IGNORECASE)  # fmt: skip
_TRAYS = re.compile(r"^trays\s+of\s+(\d+)$", re.IGNORECASE)
_TRAY = re.compile(r"^tray\s+(\d+)$", re.IGNORECASE)
_RUN = re.compile(r"^(\d+)(?:\s*-\s*(\d+))?$")
_TO = re.compile(r"\s+to\s+", re.IGNORECASE)
_BARE = re.compile(r"^[^,|\"#\s]+$")


def _pieces(text: str) -> list[tuple[int, str]]:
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
    return list(enumerate((p for p in out if p), 1))


def _error(n: int, e: LineError) -> LineError:
    out = LineError(f"Line {n}: {e.message}", e.text, e.span, e.hint)
    out.line = n  # type: ignore[attr-defined]
    return out


def _quoted(value: str) -> str:
    return value if _BARE.match(value) else f'"{value}"'


def _name(text: str, w: Word) -> tuple[str, Word]:
    """The name at the start of ``w`` (quoted, or its first word) and the rest of ``w``."""
    if w.text.startswith('"'):
        close = w.text.find('"', 1)
        if close < 0:
            raise LineError("A quote is not closed.", text, (w.start, w.end),
                            'Close it with another ".')  # fmt: skip
        word = Word(w.text[: close + 1], w.start, w.start + close + 1)
    else:
        first = w.text.split(maxsplit=1)[0] if w.text else ""
        word = Word(first, w.start, w.start + len(first))
    return unquote(word.text), strip(text, word.end, w.end)


# --- header and cables ------------------------------------------------------------------------


def _header(text: str) -> tuple[str, int]:
    parts = fields(text)
    head = strip(text, parts[0].start + len("splice plan"), parts[0].end)
    trays = 12
    for f in parts[1:]:
        m = _TRAYS.match(f.text)
        if not m or not int(m.group(1)):
            raise LineError(f"“{f.text}” is not a tray size.", text, (f.start, f.end),
                            "Write it as: trays of 12")  # fmt: skip
        trays = int(m.group(1))
    return unquote(head.text), trays


def _item(text: str) -> tuple[str, Item]:
    side = text.split(maxsplit=1)[0].lower()
    parts = fields(text)
    name, rest = _name(text, strip(text, len(side), parts[0].end))
    if not name or rest.text:
        raise LineError("A cable line is its side, its name and its fiber count.", text,
                        (0, len(text)), "Write it as: a F1, 24 fibers")  # fmt: skip
    if len(parts) < 2:
        raise LineError(f"Give {name} its fiber count, or say it is a splitter.", text,
                        (parts[0].start, parts[0].end),
                        f"Write it as: {side} {_quoted(name)}, 24 fibers")  # fmt: skip
    what = parts[1]
    m = _SPLITTER.match(what.text) or _UNBALANCED.match(what.text)
    if m:
        if len(parts) > 2:
            raise LineError("A splitter takes no other options.", text,
                            (parts[2].start, parts[-1].end))  # fmt: skip
        try:
            if m.re is _UNBALANCED:
                ratios = tuple(float(r) for r in m.group(1).split("/"))
                return side, Splitter(name, len(ratios), ratios=ratios)
            return side, Splitter(name, int(m.group(2)), int(m.group(1)))
        except ValueError as e:
            raise LineError(str(e), text, (what.start, what.end),
                            "Write it as splitter 1×8, 2×32, or tap 10/90.") from None  # fmt: skip
    m = _FIBERS.match(what.text)
    if not m:
        raise LineError(f"“{what.text}” is not a fiber count.", text, (what.start, what.end),
                        "Write it as 24 fibers, or splitter 1×8 for a splitter.")  # fmt: skip
    per_tube = 12
    for f in parts[2:]:
        t = _PER_TUBE.match(f.text)
        if not t:
            raise LineError(f"“{f.text}” is not an option of a cable.", text, (f.start, f.end),
                            "A cable takes its fibers per tube: 6 per tube.")  # fmt: skip
        per_tube = int(t.group(1))
    try:
        return side, FiberCable(name, int(m.group(1)), per_tube)
    except ValueError as e:
        raise LineError(str(e).split(": ", 1)[-1], text, (what.start, parts[-1].end)) from None


# --- splices ----------------------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class _Side:
    item: Item
    fibers: tuple[int, ...]
    word: Word  # the whole side: cable and fibers


def _fibers(text: str, w: Word, plan: SplicePlan) -> _Side:
    name, rest = _name(text, w)
    known = {c.name: c for c in (*plan.a, *plan.b)}
    span = (w.start, w.start + len(w.text) - len(rest.text) - (1 if rest.text else 0))
    if name not in known:
        raise LineError(f"No cable “{name}” in the plan.", text, (w.start, span[1]),
                        suggest(name, known) or "Add it first: a F1, 24 fibers")  # fmt: skip
    item = known[name]
    words = rest.text.split(maxsplit=1)
    if isinstance(item, Splitter):
        port = words[0].lower() if words else ""
        if port not in ("in", "out"):
            raise LineError(
                f"Name {name}'s ports: in, or out with its outputs.",
                text,
                (w.start, w.end),
                f"Write it as: {name} out 1-{item.outputs}",
            )
        nums = strip(text, rest.start + len(port), rest.end)
        if port == "in" and not nums.text:
            nums = Word("1", nums.start, nums.start)
        m = _RUN.match(nums.text)
        if not m:
            raise LineError(
                f"“{nums.text}” is not a port or a run of them.",
                text,
                (nums.start, max(nums.end, nums.start + 1)),
                f"Write it as {port} 1-{item.outputs if port == 'out' else 1}.",
            )
        lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
        try:
            ports = [item.input(k) if port == "in" else item.output(k) for k in range(lo, hi + 1)]
        except ValueError as e:
            raise LineError(str(e), text, (nums.start, nums.end)) from None
        return _Side(item, tuple(ports), w)
    m = _RUN.match(rest.text)
    if not m:
        raise LineError(f"Give {name}'s fibers: one, or a run of them.", text,
                        (rest.start, max(rest.end, rest.start + 1)),
                        f"Write it as: {name} 1-12")  # fmt: skip
    lo, hi = int(m.group(1)), int(m.group(2) or m.group(1))
    if hi < lo:
        raise LineError(f"“{rest.text}” runs backwards.", text, (rest.start, rest.end),
                        f"Write it low to high: {hi}-{lo}")  # fmt: skip
    if not 1 <= lo or hi > item.fibers:
        raise LineError(f"{name} has fibers 1–{item.fibers}.", text, (rest.start, rest.end),
                        f"Splice fibers 1–{item.fibers} of it.")  # fmt: skip
    return _Side(item, tuple(range(lo, hi + 1)), w)


def _splice(text: str, plan: SplicePlan, used: dict[tuple[str, int], int], n: int) -> None:
    parts = fields(text)
    head = parts[0]
    m = _TO.search(head.text)
    if not m:
        raise LineError(
            "A splice line is the A side's fibers, “to”, and the B side's.",
            text,
            (head.start, head.end),
            "Write it as: F1 1-12 to F2 1-12",
        )
    a = _fibers(text, strip(text, head.start, head.start + m.start()), plan)
    b = _fibers(text, strip(text, head.start + m.end(), head.end), plan)
    a_side, b_side = {c.name for c in plan.a}, {c.name for c in plan.b}
    if a.item.name not in a_side or b.item.name not in b_side:
        swapped = a.item.name in b_side and b.item.name in a_side
        wrong = a if a.item.name not in a_side else b
        side = "B" if wrong is a else "A"
        raise LineError(f"{wrong.item.name} is on the {side} side.", text,
                        (wrong.word.start, wrong.word.end),
                        f"Write the A side first: {b.word.text} to {a.word.text}" if swapped
                        else "A splice joins an A-side fiber to a B-side fiber.")  # fmt: skip
    if len(a.fibers) != len(b.fibers):
        raise LineError(f"{len(a.fibers)} fibers on the A side meet {len(b.fibers)} on the B "
                        "side.", text, (head.start, head.end),
                        "Give both sides the same count.")  # fmt: skip
    tray, kind = None, "fusion"
    for f in parts[1:]:
        t = _TRAY.match(f.text)
        if t:
            tray = int(t.group(1))
        elif f.text.lower() in SPLICE_KINDS:
            kind = f.text.lower()
        else:
            raise LineError(
                f"“{f.text}” is not an option of a splice.",
                text,
                (f.start, f.end),
                suggest(f.text, SPLICE_KINDS)
                or "A splice takes mechanical (or fusion) and a tray: tray 3.",
            )
    for sd in (a, b):
        for fiber in sd.fibers:
            if (sd.item.name, fiber) in used:
                what = (strand(sd.item, fiber).port if isinstance(sd.item, Splitter)
                        else f"fiber {fiber}")  # fmt: skip
                raise LineError(f"{sd.item.name} {what} is spliced twice (line "
                                f"{used[sd.item.name, fiber]}).", text,
                                (sd.word.start, sd.word.end),
                                "Splice each fiber once.")  # fmt: skip
    if tray is not None and sum(1 for s in plan.splices if s.tray == tray) + len(a.fibers) > (
        plan.tray_capacity
    ):
        raise LineError(
            f"Tray {tray} holds {plan.tray_capacity} splices.",
            text,
            next((f.start, f.end) for f in parts[1:] if _TRAY.match(f.text)),
            "Use another tray, or leave the tray out to fill them in order.",
        )
    for sd in (a, b):
        for fiber in sd.fibers:
            used[sd.item.name, fiber] = n
    plan.join(a.item, a.fibers[0], b.item, b.fibers[0], count=len(a.fibers), tray=tray, kind=kind)  # type: ignore[arg-type]


# --- reading ---------------------------------------------------------------------------------


def _read(text: str) -> tuple[SplicePlan, list[LineError]]:
    return _read_pieces(_pieces(text))


def _read_pieces(pieces: list[tuple[int, str]]) -> tuple[SplicePlan, list[LineError]]:
    plan = SplicePlan([], [])
    errors: list[LineError] = []
    if pieces and pieces[0][1].lower().startswith("splice plan"):
        n, t = pieces[0]
        try:
            plan.name, plan.tray_capacity = _header(t)
        except LineError as e:
            errors.append(_error(n, e))
        pieces = pieces[1:]
    used: dict[tuple[str, int], int] = {}
    splicing = False
    for n, t in pieces:
        side = t.split(maxsplit=1)[0].lower()
        try:
            if side in ("a", "b") and not _TO.search(fields(t)[0].text):
                if splicing:
                    raise LineError("Write the cables first, then the splices.", t, (0, 1),
                                    "Move this line above the splices.")  # fmt: skip
                where, item = _item(t)
                if item.name in {c.name for c in (*plan.a, *plan.b)}:
                    raise LineError(
                        f"Two cables are named “{item.name}”.",
                        t,
                        (2, 2 + len(_quoted(item.name))),
                        "Name them apart.",
                    )
                (plan.a if where == "a" else plan.b).append(item)
            elif t.lower().startswith("splice plan"):
                raise LineError("Name the plan on its first line only.", t, (0, len(t)))
            else:
                splicing = True
                _splice(t, plan, used, n)
        except LineError as e:
            errors.append(_error(n, e))
        except ValueError as e:
            errors.append(_error(n, LineError(str(e), t)))
    if not errors and not (plan.a and plan.b):
        errors.append(LineError("A splice plan has cables on both sides.",
                                hint="Add them: a F1, 24 fibers | b F2, 24 fibers"))  # fmt: skip
    return plan, errors


def diagnose(text: str) -> list[LineError]:
    """Every problem with a splice plan's text, each a ``LineError`` with its ``line`` (from
    1, counting the lines that hold something), its words and a hint; empty when it is good.
    ``splices.check`` runs too, so nothing it would refuse gets through.

    Parameters
    ----------
    text
        The splice plan's text.

    Returns
    -------
    list[LineError]
        Every problem found.
    """
    plan, errors = _read(text)
    if errors:
        return errors
    return [LineError(p.message) for p in check(plan)]


def parse(text: str) -> SplicePlan:
    """The splice plan the text describes (see the module docs). Raises ``LineError`` for its
    first problem.

    Parameters
    ----------
    text
        The splice plan's text.

    Returns
    -------
    SplicePlan
        The splice plan.

    Raises
    ------
    LineError
        A line does not read, or the plan has a problem.
    """
    found = diagnose(text)
    if found:
        raise found[0]
    return _read(text)[0]


# --- networks of closures ---------------------------------------------------------------------


def _plans(text: str) -> list[list[tuple[int, str]]]:
    """The text's lines, split into one plan each where a ``splice plan`` line starts one."""
    out: list[list[tuple[int, str]]] = []
    for n, t in _pieces(text):
        if not out or t.lower().startswith("splice plan"):
            out.append([])
        out[-1].append((n, t))
    return out


def diagnose_network(text: str) -> list[LineError]:
    """Every problem with a network's text: several splice plans one after another, each from
    its ``splice plan`` line, as a bedsheet lays out the closures of a network. Lines are
    counted through the whole text; a problem ``splices.check`` finds names its plan.

    Parameters
    ----------
    text
        The network's text.

    Returns
    -------
    list[LineError]
        Every problem found.

    Examples
    --------
    >>> print(diagnose_network('''
    ... splice plan "SC-1"
    ... a F1, 12 fibers
    ... b F2, 12 fibers
    ... F1 1-12 to F2 1-12
    ... splice plan "SC-2"
    ... a F2, 12 fibers
    ... b F3, 12 fibers
    ... F2 1-12 to F3 1-13
    ... ''')[0])
    Line 8: F3 has fibers 1–12. Splice fibers 1–12 of it.
      F2 1-12 to F3 1-13
                    ^^^^
    """
    out: list[LineError] = []
    blocks = _plans(text)
    if not blocks:
        _, errors = _read_pieces([])
        return errors
    for k, block in enumerate(blocks, 1):
        plan, errors = _read_pieces(block)
        if errors:
            out += errors
            continue
        who = plan.name or f"Plan {k}"
        out += [LineError(f"{who}: {p.message}") for p in check(plan)]
    return out


def parse_network(text: str) -> list[SplicePlan]:
    """The splice plans of a network's text (``diagnose_network``), in order, for
    ``splices.bedsheet``. Raises ``LineError`` for the first problem. A text with one plan is
    a network of one.

    Parameters
    ----------
    text
        The network's text.

    Returns
    -------
    list[SplicePlan]
        The plans.

    Raises
    ------
    LineError
        A line does not read, or a plan has a problem.

    Examples
    --------
    >>> plans = parse_network('''
    ... splice plan "SC-1" | a F1, 24 fibers | b F2, 24 fibers | F1 1-24 to F2 1-24
    ... splice plan "SC-2" | a F2, 24 fibers | b D1, 12 fibers | F2 13-24 to D1 1-12
    ... ''')
    >>> [(p.name, len(p.splices)) for p in plans]
    [('SC-1', 24), ('SC-2', 12)]
    """
    found = diagnose_network(text)
    if found:
        raise found[0]
    return [_read_pieces(block)[0] for block in _plans(text)]


def describe_network(plans: list[SplicePlan]) -> str:
    """The canonical text for a network: each plan's (``describe``) in order, which
    ``parse_network`` reads back. A plan after the first needs a ``splice plan`` line to start
    it, so an unnamed one gets ``splice plan "Plan N"``.

    Parameters
    ----------
    plans
        The plans.

    Returns
    -------
    str
        The text.
    """
    out = []
    for k, plan in enumerate(plans, 1):
        text = describe(plan)
        if k > 1 and not text.lower().startswith("splice plan"):
            text = f'splice plan "Plan {k}"\n{text}'  # a header is written when trays differ
        out.append(text)
    return "\n".join(out)


# --- writing ---------------------------------------------------------------------------------


def describe_item(item: Item, side: str) -> str:
    """The line for a cable or splitter on side ``a`` or ``b``.

    Parameters
    ----------
    item
        The cable or splitter.
    side
        ``a`` or ``b``.

    Returns
    -------
    str
        The line.

    Examples
    --------
    >>> describe_item(Splitter("SP1", 8), "b")
    'b SP1, splitter 1×8'
    """
    if isinstance(item, Splitter):
        if item.ratios:
            word = "tap" if item.outputs == 2 else "splitter"
            return f"{side} {_quoted(item.name)}, {word} {item.ratio}"
        return f"{side} {_quoted(item.name)}, splitter {item.inputs}×{item.outputs}"
    tube = f", {item.fibers_per_tube} per tube" if item.fibers_per_tube != 12 else ""
    return f"{side} {_quoted(item.name)}, {item.fibers} fibers{tube}"


def _side(item: Item, first: int, last: int) -> str:
    run = f"{first}" if first == last else f"{first}-{last}"
    if isinstance(item, Splitter):
        if first <= item.inputs:
            port = "in" if item.inputs == 1 else f"in {run}"
            return f"{_quoted(item.name)} {port}"
        lo, hi = first - item.inputs, last - item.inputs
        return f"{_quoted(item.name)} out {lo if lo == hi else f'{lo}-{hi}'}"
    return f"{_quoted(item.name)} {run}"


def _chain(plan: SplicePlan, start: int, same_tray: bool) -> int:
    """How many splices from ``start`` one line could write: one cable to one cable, fibers
    in order, one kind, and not across a splitter's inputs and outputs; with ``same_tray``,
    in one tray's consecutive slots too."""
    ss = plan.splices
    n = 1
    while start + n < len(ss):
        p, s = ss[start + n - 1], ss[start + n]
        if ((p.a_cable, p.b_cable, p.kind) != (s.a_cable, s.b_cable, s.kind)
                or s.a_fiber != p.a_fiber + 1 or s.b_fiber != p.b_fiber + 1
                or _port(plan, s) != _port(plan, p)
                or (same_tray and (s.tray != p.tray or s.slot != p.slot + 1))):  # fmt: skip
            break
        n += 1
    return n


def _port(plan: SplicePlan, s: Splice) -> tuple[bool, bool]:
    """Whether each side of a splice is a splitter's input."""
    out = []
    for name, fiber in ((s.a_cable, s.a_fiber), (s.b_cable, s.b_fiber)):
        item = plan.cable(name)
        out.append(isinstance(item, Splitter) and fiber <= item.inputs)
    return out[0], out[1]


def describe(plan: SplicePlan) -> str:
    """The canonical text for a splice plan: its header (when it has a name or trays of
    other than 12), its cables and splitters, then a line for each run of splices, with its
    tray when filling the trays in order would put it elsewhere. ``parse`` reads it back to an
    equal plan when the plan's splices fill their trays' slots from 1, as ``join`` fills
    them.

    Parameters
    ----------
    plan
        The splice plan.

    Returns
    -------
    str
        The text.
    """
    out = []
    if plan.name or plan.tray_capacity != 12:
        head = f"splice plan {_quoted(plan.name)}" if plan.name else "splice plan"
        if plan.tray_capacity != 12:
            head += f", trays of {plan.tray_capacity}"
        out.append(head)
    out += [describe_item(c, "a") for c in plan.a] + [describe_item(c, "b") for c in plan.b]
    done = SplicePlan(list(plan.a), list(plan.b), tray_capacity=plan.tray_capacity)
    i = 0
    while i < len(plan.splices):
        s = plan.splices[i]
        # The longest run that filling the trays in order puts where the plan has it, else
        # the run in one tray, with its tray.
        tray: int | None = None
        for n in range(_chain(plan, i, False), 0, -1):
            trial = SplicePlan(list(plan.a), list(plan.b), list(done.splices),
                               plan.tray_capacity)  # fmt: skip
            trial.join(s.a_cable, s.a_fiber, s.b_cable, s.b_fiber, count=n, tray=None, kind=s.kind)
            if trial.splices[i:] == plan.splices[i : i + n]:
                break
        else:
            n, tray = _chain(plan, i, True), s.tray
        last = plan.splices[i + n - 1]
        line = (f"{_side(plan.cable(s.a_cable), s.a_fiber, last.a_fiber)} to "
                f"{_side(plan.cable(s.b_cable), s.b_fiber, last.b_fiber)}")  # fmt: skip
        if s.kind != "fusion":
            line += f", {s.kind}"
        if tray is not None:
            line += f", tray {tray}"
        done.join(s.a_cable, s.a_fiber, s.b_cable, s.b_fiber, count=n, tray=tray, kind=s.kind)
        out.append(line)
        i += n
    return "\n".join(out)


__all__ = [
    "describe", "describe_item", "describe_network", "diagnose", "diagnose_network", "parse",
    "parse_network",
]  # fmt: skip
