"""Distilling a code or standard into provisions: checking drafted rows against the text, and
a person's review of each value (#744).

A section becomes provisions in five steps. Keep the section's text on your own machine, never
in git. Draft the rows, by hand or with an agent: one ``[[provision]]`` per discrete point
with a summary in your own words, and one ``[[provision.value]]`` per number it fixes, each
``proposed``, with ``extracted_by`` saying who drafted it. Then ``verify`` checks the draft
against the text by machine, a person reviews every value on a review sheet
(``review_csv``), and ``apply_review`` writes the verdicts back and counts the errors, so the
error rate of each way of drafting is known.

**The text.** ``read_source`` splits a section's text at each line that starts with a clause
designation (``6.6.4.4``, ``1910.303(g)(1)(i)``, ``Table S-1``), after any Markdown heading
or emphasis marks, so notes kept in Markdown read as they are. A clause's text holds its
sub-clauses:

>>> src = read_source('''
... ## 4.2 Aisles
... 4.2.1 An aisle shall be at least 1.2 m (4 ft) wide.
... 4.2.2 An aisle should be no longer than 14 m (46 ft) between exits.
... Table 4-1 Depth by condition
... A 0.9 m (3 ft) B 1.0 m (3.5 ft)
... ''')
>>> src.clauses()
['4.2', '4.2.1', '4.2.2', 'Table 4-1']
>>> "14 m" in src.text("4.2")
True

A number printed twice, such as a table continued on the next page or one the document reuses,
is kept apart: the second is ``4.2.1#2``, and a row cites the one it means (``4.2.1#1`` says
the first on purpose; ``page`` helps a person find it):

>>> twice = read_source("4.2.1 Aisles: 1.2 m.\\n4.2.2 Doors.\\n4.2.1 Lifts: 2.5 m.")
>>> twice.clauses(), twice.repeated()
(['4.2.1', '4.2.2', '4.2.1#2'], ['4.2.1'])
>>> twice.text("4.2.1#2")
'4.2.1 Lifts: 2.5 m.'

**Checking by machine.** ``verify`` reports, as ``Problem``s: a clause the text doesn't have;
a ``stated`` value its clause doesn't hold (or holds only glued to a footnote marker, as
``10.9`` for ``0.9`` with a superscript 1 in front); a stated value that doesn't convert to
the row's ``value`` in the name's unit, or whose two units disagree (``0.9 m (3 ft)`` is
fine, ``600 mm (24 in)`` is not); and a summary or note that repeats a run of the text's
words, which would quote it:

>>> from ictdesign.provisions import loads
>>> doc = loads('''
... [document]
... slug = "sample"
... name = "A sample standard"
... edition = "1"
... source = "A sample standard, written for this example"
...
... [[provision]]
... point = "aisle-width"
... clause = "4.2.1"
... kind = "requirement"
... summary = "Aisles at least a minimum width"
... source = "Sample 4.2.1"
...
... [[provision.value]]
... name = "width_mm"
... op = ">="
... value = 1200
... clause = "4.2.1"
... stated = "1.2 m (4 ft)"
...
... [[provision]]
... point = "aisle-length"
... clause = "4.2.2"
... kind = "recommendation"
... summary = "an aisle should be no longer than 14 m"
... source = "Sample 4.2.2"
...
... [[provision.value]]
... name = "length_mm"
... op = "<="
... value = 1400
... clause = "4.2.2"
... stated = "14 m (46 ft)"
... ''')
>>> for p in verify(doc, src, quote_words=6):
...     print(p.kind, "|", p.message.split(": ", 1)[1])
quote | the summary repeats 9 words of 4.2.2 in a row; say it in your own words.
conversion | “14 m (46 ft)” is 14000 mm, but the value is 1400.

``verify`` reads only the clauses a row cites. ``uncited`` lists the others, each with the word that
gives an order in it, so that none is left out by accident:

>>> uncited(doc, read_source("4.2.1 An aisle shall be wide.\\n4.2.3 A door shall open outward."))
{'4.2.3': 'shall'}

**Review.** ``review_csv`` gives one line per value for a person to check against the
document: ``ok``, or ``wrong`` with what kind of error (``value``, ``unit``, ``condition``,
``op``, ``clause``, ``kind``...) and a corrected value. A line with the verdict ``missing``
records a value the draft left out. ``apply_review`` marks the rows found right
``validated``, applies corrections (which a person has then checked), and counts:

>>> sheet = review_csv(doc)
>>> sheet.splitlines()[0]
'id,name,op,value,when,clause,page,stated,extracted_by,verdict,error,correct_value,note'
>>> filled = (sheet.replace("1.2 m (4 ft),,", "1.2 m (4 ft),,ok")
...           .replace("14 m (46 ft),,", "14 m (46 ft),,wrong,value,14000"))
>>> r = apply_review(doc, filled, reviewer="A reviewer")
>>> print(r)
2 values reviewed: 1 right, 1 wrong (value 1), 0 missing; error rate 50%
>>> r.document["aisle-length"].values[0].value, r.document["aisle-length"].values[0].status
(14000.0, 'validated')

**Without the text.** A standard whose terms keep it off other tools can still be drafted: the
person reads their own copy, and ``verify(doc)`` with no text makes the checks that need only
the rows. ``stated_value`` works out a row's number from the value as written, ``unready``
lists what is left to do, and ``release`` issues the rows once nothing is:

>>> stated_value("width_mm", "1.2 m (4 ft)"), stated_value("width_mm", "wide")
(1200, None)
>>> [p.kind for p in verify(doc)]
['conversion']
>>> [p.kind for p in unready(r.document)]
['review', 'review']
>>> done = replace(r.document, provisions=tuple(
...     replace(p, status="validated", validated_by="A reviewer") for p in r.document))
>>> first = release(done)
>>> first.release, unready(first)
(1, [])

**Trying the rows.** A person writes ``provisions.Case``s for a row: a design that meets it, one
that misses it, one exactly at the limit and one it doesn't apply to. ``try_cases`` works each one
out and compares it with what the person expected, ``unready`` holds a release back while one
disagrees, and ``untried`` says which of the four a row still lacks:

>>> tried = replace(done, provisions=tuple(
...     replace(p, cases=(Case({"width_mm": 1200}, "met"), Case({"width_mm": 900}, "met")))
...     if p.point == "aisle-width" else p for p in done))
>>> for t in try_cases(tried):
...     print(t.ok, "|", t.got.outcome, "|", t.got.why)
True | met | width_mm is 1200, and must be at least 1200
False | missed | width_mm is 900, and must be at least 1200
>>> untried(tried)
{'aisle-width': ('missed',), 'aisle-length': ('met', 'missed', 'at the limit')}

**What was not checked.** A clean result only covers the rules it was given. ``unchecked`` lists
every row that no check decides and why: a judgment for an engineer, something for the
specification or an inspection, a missing input, an exception with no condition, or a rule that
nothing in the library tests on a design yet:

>>> [(u.point, u.group) for u in unchecked(done)]
[('aisle-width', 'check'), ('aisle-length', 'check')]
"""

import csv
import io
import re
from collections import Counter
from dataclasses import dataclass, field, replace

from .data import DataError
from .precision import EPS
from .problems import Problem
from .provisions import UNITS, Case, Document, Judgment, Provision, Value, judge, unit_of
from .provisions import check as check_rows

__all__ = ["UNCHECKED", "Review", "Source", "Tried", "Unchecked", "apply_review", "read_source",
           "release", "review_csv", "review_rows", "stated_mm", "stated_value", "try_cases",
           "unchecked", "unchecked_csv", "uncited", "unready", "untried", "verify"]  # fmt: skip

# A clause designation at the start of a line: dotted numbers (6.6.4.4), a section with
# lettered or numbered paragraphs (1910.303(g)(1)(i)), or a table or figure (Table S-1).
_DESIGNATION = re.compile(
    r"(?:§\s*)?("
    r"\d+(?:\.\d+)+[A-Za-z]?(?:\([0-9A-Za-z]+\))*"
    r"|\d+(?:\([0-9A-Za-z]+\))+"
    r"|(?:Table|Figure)\s+[A-Z0-9][\w.]*(?:-[\w.]+)*"
    r")(?=[:\s—–-]|$)"
)
_LEAD = re.compile(r"^[\s#>*_\-]*")

# The units a document writes a value in: the dimension, and the factor to the base unit the
# library names (mm, mm2, V, A, W, kg, s, Pa). Temperature is left unscaled.
_STATED: dict[str, tuple[str, float | None]] = {
    "mm": ("length", 1.0), "cm": ("length", 10.0), "m": ("length", 1000.0),
    "km": ("length", 1e6), "in": ("length", 25.4), "ft": ("length", 304.8),
    "yd": ("length", 914.4), "mm2": ("area", 1.0), "m2": ("area", 1e6),
    "in2": ("area", 645.16), "ft2": ("area", 92903.04),
    "v": ("voltage", 1.0), "kv": ("voltage", 1000.0), "a": ("current", 1.0),
    "w": ("power", 1.0), "kw": ("power", 1000.0), "kg": ("mass", 1.0),
    "lb": ("mass", 0.45359237), "s": ("time", 1.0), "min": ("time", 60.0),
    "h": ("time", 3600.0), "pa": ("pressure", 1.0), "kpa": ("pressure", 1000.0),
    "°c": ("temperature", None), "°f": ("temperature", None), "%": ("ratio", 1.0),
    "db": ("level", 1.0), "lux": ("illuminance", 1.0), "u": ("rack-unit", 1.0),
    "ru": ("rack-unit", 1.0), "volt": ("voltage", 1.0), "volts": ("voltage", 1.0),
    "ampere": ("current", 1.0), "amperes": ("current", 1.0), "amps": ("current", 1.0),
    "meter": ("length", 1000.0), "meters": ("length", 1000.0), "feet": ("length", 304.8),
    "foot": ("length", 304.8), "inch": ("length", 25.4), "inches": ("length", 25.4),
    "degree": ("angle", 1.0), "degrees": ("angle", 1.0),
}  # fmt: skip
_FEET, _INCHES = ("ft", "feet", "foot"), ("in", "inch", "inches")
_QUANTITY = re.compile(r"(-?\d+(?:[.,]\d+)*)(?:-|\s*)(°\s*[cf]|%|[a-z]+2?\b)?", re.IGNORECASE)


def _norm(text: str) -> str:
    """Text compared loosely: lower case, LaTeX and superscript squares as a plain 2,
    thousands separators dropped, runs of space as one."""
    t = text.lower().replace("$", "").replace("\\ ", " ").replace("\\,", " ")
    t = t.replace("^2", "2").replace("²", "2").replace("\\%", "%")
    t = re.sub(r"(?<=\d),(?=\d{3}\b)", "", t)
    return re.sub(r"\s+", " ", t).strip()


@dataclass(frozen=True, slots=True)
class Source:
    """A section's text, split at its clause designations: ``parts`` in reading order, each
    a designation and the text up to the next one. The second time a designation appears it is
    kept apart as ``4.2.1#2``."""

    parts: tuple[tuple[str, str], ...]

    def clauses(self) -> list[str]:
        """The designations found, in reading order."""
        return [c for c, _ in self.parts]

    def repeated(self) -> list[str]:
        """The designations the text gives more than once, in reading order."""
        return [c.removesuffix("#2") for c, _ in self.parts if c.endswith("#2")]

    def has(self, clause: str) -> bool:
        """Whether the text has a clause (``4.2.1``, ``4.2.1#2``)."""
        return any(c == clause.removesuffix("#1") for c, _ in self.parts)

    def text(self, clause: str) -> str:
        """A clause's text with its sub-clauses' (``6.6.4`` holds ``6.6.4.1``; ``(g)(1)``
        holds ``(g)(1)(i)``), or ``""`` when the text has no such clause. When the text gives
        the designation twice, each holds the sub-clauses up to the next one.

        Parameters
        ----------
        clause
            The designation; ``4.2.1#2`` for the second of two, ``4.2.1`` or ``4.2.1#1`` for
            the first.

        Returns
        -------
        str
            The text.
        """
        clause = clause.removesuffix("#1")
        base = _base_clause(clause)
        own = [i for i, (c, _) in enumerate(self.parts) if _base_clause(c) == base]
        start, stop = 0, len(self.parts)
        if len(own) > 1:
            at = [i for i in own if self.parts[i][0] == clause]
            if not at:
                return ""
            start = at[0]
            stop = min((i for i in own if i > start), default=stop)
        return "\n".join(t for c, t in self.parts[start:stop]
                         if c == clause or c.startswith((base + ".", base + "(")))  # fmt: skip


def _base_clause(clause: str) -> str:
    """The designation as printed, without the ``#2`` that keeps a repeated one apart."""
    return clause.partition("#")[0]


def read_source(text: str) -> Source:
    """A section's text split at each line that starts with a clause designation.

    Parameters
    ----------
    text
        The text, plain or Markdown, read from a file on your own machine.

    Returns
    -------
    Source
        The clauses. Text before the first designation is kept under ``""``; a designation
        given again is kept apart, as ``4.2.1#2``.
    """
    parts: list[list[str]] = [["", ""]]
    seen: Counter = Counter()
    for line in text.splitlines():
        body = _LEAD.sub("", line)
        m = _DESIGNATION.match(body)
        if m:
            seen[m.group(1)] += 1
            n = seen[m.group(1)]
            parts.append([m.group(1) if n == 1 else f"{m.group(1)}#{n}", line])
        else:
            parts[-1][1] += "\n" + line
    return Source(tuple((c, t) for c, t in parts if c or t.strip()))


def stated_mm(stated: str) -> list[tuple[float, str, str]]:
    """The quantities a stated value writes, each as ``(number in the base unit, dimension,
    unit as written)``: ``1.2 m (4 ft)`` gives two lengths in mm. Feet and inches written
    together (``4 ft 3 in``) are one length.

    Parameters
    ----------
    stated
        The value as the document writes it.

    Returns
    -------
    list[tuple[float, str, str]]
        One entry per number with a known unit; a temperature keeps its own number.

    >>> [round(v) for v, _, _ in stated_mm("0.9 m (3 ft)")]
    [900, 914]
    """
    out: list[tuple[float, str, str]] = []
    text = _norm(stated)
    end = 0  # where the last quantity kept ends
    for m in _QUANTITY.finditer(text):
        unit = (m.group(2) or "").replace(" ", "")
        if unit not in _STATED:
            continue
        dim, factor = _STATED[unit]
        number = float(m.group(1).replace(",", ""))
        together = out and not text[end : m.start()].strip(" -")
        if together and unit in _INCHES and out[-1][2] in _FEET and number < 12:
            feet = out.pop()
            out.append((feet[0] + number * 25.4, dim, feet[2]))
        else:
            out.append((number * factor if factor else number, dim, unit))
        end = m.end()
    return out


def stated_value(name: str, stated: str) -> int | float | None:
    """The number a value row holds, worked out from the value as the document writes it.

    Parameters
    ----------
    name
        The quantity's name, unit last (``width_mm``).
    stated
        The value as written (``1.2 m (4 ft)``); its first quantity counts.

    Returns
    -------
    int | float | None
        The number in the name's unit, or None when nothing stated is of that unit's kind.

    >>> stated_value("load_kg", "1,200 kg"), stated_value("width_mm", "30 in")
    (1200, 762)
    """
    known = UNITS.get(unit_of(name))
    if known is None or not (found := stated_mm(stated)):
        return None
    (dim, factor), (number, stated_dim, unit) = known, found[0]
    if dim != stated_dim or (factor is None and unit != "°c"):
        return None
    out = round(number / factor if factor else number, 6)
    return int(out) if float(out).is_integer() else out


def _base(v: Value) -> tuple[str, float | None] | None:
    u = v.unit
    if "_per_" in u:
        return None
    return UNITS.get(u)


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+(?:\.[0-9]+)?", _norm(text))


def _longest_run(a: list[str], b: list[str]) -> int:
    best, prev = 0, [0] * (len(b) + 1)
    for x in a:
        cur = [0] * (len(b) + 1)
        for j, y in enumerate(b, 1):
            if x == y:
                cur[j] = prev[j - 1] + 1
                best = max(best, cur[j])
        prev = cur
    return best


def _cited(clause: str) -> list[str]:
    return [c.strip() for c in clause.split(",") if c.strip() and c.strip() != "pending"]


def _clauses(clause: str) -> list[str]:
    """The clauses cited, each as ``Source.parts`` names it."""
    return [c.removesuffix("#1") for c in _cited(clause)]


def verify(doc: Document, source: Source | None = None, *, quote_words: int = 8,
           tolerance: float = 0.03) -> list[Problem]:  # fmt: skip
    """Check a drafted document against the section's text, by machine.

    Parameters
    ----------
    doc
        The draft.
    source
        The section's text (``read_source``). Without it, only what the rows say themselves
        is checked: what is stated against the value, its unit and its second unit, and
        thresholds.
    quote_words
        A summary, exception or note that repeats this many of the text's words in a row quotes it.
    tolerance
        How far a stated value may sit from the row's value, or its two units from each
        other, as a fraction (dual units are rounded: 762 mm is written 30 in).

    Returns
    -------
    list[Problem]
        Errors for what is wrong (a clause or stated value the text doesn't have, a value
        that doesn't convert); warnings for what a person should look at (a quote, a value
        found only glued to a footnote marker, a row with nothing stated).
    """
    out: list[Problem] = []
    if source is None:
        for p in doc.walk():
            for v in p.values:
                out += _verify_value(p, v, None, _cited(p.clause), tolerance)
        return out
    norm = {c: _norm(t) for c, t in source.parts}
    repeated = source.repeated()

    def text_of(cites: list[str]) -> str:
        return " ".join(_norm(source.text(c)) for c in cites)

    for p in doc.walk():
        cites = _cited(p.clause)
        missing = [c for c in cites if not source.has(c)]
        if missing and len(missing) == len(cites):
            out.append(Problem("clause", f"{p.id}: the text has no clause {', '.join(missing)}.",
                               (p.id,), "error", p.id))  # fmt: skip
        cited = dict.fromkeys(cites + [c for v in p.values for c in _cited(v.clause)])
        for c in cited:
            if c in repeated:
                out.append(Problem("repeated", f"{p.id}: the text gives {c} more than once; cite "
                                   f"{c}#1 or {c}#2 to say which.", (p.id,), "warning",
                                   p.id))  # fmt: skip
        own = text_of(cites) or " ".join(norm.values())
        exact = " ".join(_norm(t) for c, t in source.parts
                         if c in [x.removesuffix("#1") for x in cites])  # fmt: skip
        if exact:
            out += _kind_cue(p, exact)
        for label, said in (("summary", p.summary), ("exceptions", p.exceptions),
                            ("note", p.note)):  # fmt: skip
            run = _longest_run(_words(said), _words(own)) if said else 0
            if run >= quote_words:
                out.append(Problem("quote", f"{p.id}: the {label} repeats {run} words of "
                                   f"{', '.join(cites) or 'the text'} in a row; say it in your "
                                   "own words.", (p.id,), "warning", p.id))  # fmt: skip
        for v in p.values:
            out += _verify_value(p, v, source, cites, tolerance)
    out += _unclaimed(doc, source)
    return out


def _unclaimed(doc: Document, source: Source) -> list[Problem]:
    """A number with a unit in a cited clause's own text that no value row states: a value
    the draft may have left out, or a definition a person should look at."""
    claimed: dict[str, set[tuple[float, str]]] = {}
    for p in doc.provisions:
        for c in _clauses(p.clause):
            claimed.setdefault(c, set())
        for v in p.values:
            got = {(round(q[0], 6), q[1]) for q in stated_mm(v.stated)}
            for c in _clauses(v.clause) or _clauses(p.clause):
                claimed.setdefault(c, set()).update(got)
    out = []
    for clause, have in claimed.items():
        own = " ".join(t for c, t in source.parts if c == clause)
        body = own.split(None, 1)[1] if " " in own.strip() else ""
        body = re.sub(
            r"\([^()]*\)", " ", body.removeprefix(_base_clause(clause))
        )  # (4 ft) restates
        for number, dim, unit in stated_mm(body):
            if (round(number, 6), dim) in have or dim in ("ratio",):
                continue
            have.add((round(number, 6), dim))
            f = _STATED[unit][1]
            shown = number / f if f else number
            out.append(Problem("unclaimed", f"{clause}: “{_fmt(shown)} {unit}” is in the text, "
                               "but no value row states it; add one, or leave it if it only "
                               "defines a term.", (clause,), "warning", doc.id))  # fmt: skip
    return out


_ORDER = re.compile(r"\b(shall|must|may not|(?:is|are) required|should)\b", re.IGNORECASE)


def uncited(doc: Document, source: Source) -> dict[str, str]:
    """The clauses of a text that no row cites, so that a person can say of each whether it was
    left out on purpose.

    A row on a clause doesn't cover the clauses below it: each needs a row of its own. Headings
    are left out. A table or a clause with no such word is listed too, since a specification gives
    orders without one (*Provide two feeds.*).

    Parameters
    ----------
    doc
        The draft.
    source
        The text (``read_source``).

    Returns
    -------
    dict[str, str]
        The first word or words in each clause that give an order or advice (``shall``, ``must``,
        ``may not``, ``is required``, ``should``), or ``""`` when it has none, by clause in reading
        order. A clause given twice is listed as ``4.2.1#2``. Text before the first clause
        number is listed under ``""``, only when it gives an order.
    """
    cited = set()
    for p in doc.walk():
        for clause in (p.clause, *(v.clause for v in p.values)):
            cited.update(_clauses(clause))
    out = {}
    for clause, text in source.parts:
        if clause in cited:
            continue
        body = _LEAD.sub("", text.strip()).removeprefix(_base_clause(clause)).strip(" *_")
        order = _ORDER.search(body)
        if order:
            out[clause] = " ".join(order[1].lower().split())
        elif clause and ("\n" in body or body.endswith((".", ";", ":"))):  # not only a heading
            out[clause] = ""
    return out


def _verify_value(p: Provision, v: Value, source: Source | None, cites: list[str],
                  tolerance: float) -> list[Problem]:  # fmt: skip
    where = f"{p.id} {v.name}"
    vc = _cited(v.clause) or cites

    def problem(kind: str, message: str, severity="error") -> Problem:
        return Problem(kind, f"{where}: {message}", (p.id, v.name), severity, p.id)

    if not v.stated:
        if isinstance(v.value, str) and not re.search(r"\d", v.value):
            return []  # an expression over the subject's fields alone states no number
        return [problem("stated", "nothing stated; give the value as the document writes it, "
                        "so a reviewer can find it.", "warning")]  # fmt: skip
    out = []
    missing = [c for c in vc if source and not source.has(c)]
    if vc and len(missing) == len(vc):
        out.append(problem("clause", f"the text has no clause {', '.join(missing)}."))
    text = " ".join(_norm(source.text(c)) for c in vc) if source else ""
    said = _norm(v.stated)
    first = said.split(" (")[0]
    number = (re.findall(r"\d+(?:\.\d+)?", first) or [""])[0]
    alone = number and re.search(rf"(?<![\d.]){re.escape(number)}(?![\d])", text)
    table = any(c.startswith(("Table", "Figure")) for c in vc)
    if text and said not in text and first not in text and not (table and alone):
        glued = number and re.search(rf"\d{re.escape(number)}(?![\d])", text)
        if glued:
            out.append(problem("footnote", f"“{v.stated}” is in the text only as "
                               f"“{glued.group(0)}”, likely a footnote marker joined to the "
                               "number; check the document.", "warning"))  # fmt: skip
        else:
            out.append(problem("stated", f"“{v.stated}” isn't in {', '.join(vc)}."))
    if v.role == "threshold":
        nums = {float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", p.applies_when)}
        if isinstance(v.value, str) or float(v.value) not in nums:
            out.append(problem("threshold", f"a threshold, but applies_when “{p.applies_when}” "
                               f"doesn't test {_cell(v.value)}.", "warning"))  # fmt: skip
    else:
        out += _op_cue(v, text, first, number, problem)
    quantities = stated_mm(v.stated)
    base = _base(v)
    if base and quantities:
        dim, factor = base
        number, sdim, unit = quantities[0]
        if sdim != dim:
            out.append(problem("unit", f"“{v.stated}” is in {unit}, a unit of {sdim}, but "
                               f"{v.name} is a {dim}."))  # fmt: skip
        else:
            want = number / factor if factor else number
            got = v.value if not isinstance(v.value, str) else None
            literals = ([float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", v.value)]
                        if isinstance(v.value, str) else [])  # fmt: skip
            if got is not None and not _close(float(got), want, tolerance):
                out.append(problem("conversion", f"“{v.stated}” is {_fmt(want)} {v.unit}, but "
                                   f"the value is {_fmt(float(got))}."))  # fmt: skip
            elif got is None and not any(_close(n, want, tolerance) for n in literals):
                out.append(problem("conversion", f"“{v.stated}” is {_fmt(want)} {v.unit}, which "
                                   f"the expression “{v.value}” doesn't hold."))  # fmt: skip
        same = [q for q in quantities[1:] if q[1] == sdim and _STATED[q[2]][1]]
        for other, _, ounit in same:
            if _STATED[unit][1] and not _close(other, number, tolerance):
                out.append(problem("dual", f"“{v.stated}”: its {unit} and {ounit} disagree "
                                   f"({_fmt(number)} and {_fmt(other)} in the same unit).",
                                   "warning"))  # fmt: skip
    return out


_AT_LEAST = re.compile(
    r"\b(?:not less than|no less than|at least|minimum|min\.|or more|or greater|"
    r"whichever is greater|shall be not less)\b"
)
_AT_MOST = re.compile(
    r"\b(?:not more than|no more than|not exceed|shall not exceed|at most|"
    r"maximum|max\.|or less|whichever is lower|whichever is less)\b"
)


def _op_cue(v: Value, text: str, first: str, number: str, problem) -> list[Problem]:
    """A warning when the words around a stated value point the other way from its op:
    *at least* or *minimum* for a ``<=`` row, *not more than* or *maximum* for ``>=``."""
    if not text or v.op == "==":
        return []
    at = text.find(first) if first in text else (text.find(number) if number else -1)
    if at < 0:
        return []
    near = text[max(0, at - 140) : at + len(first) + 60]
    low, high = bool(_AT_LEAST.search(near)), bool(_AT_MOST.search(near))
    if v.op in ("<=", "<") and low and not high:
        return [problem("op", f"the text near “{v.stated}” reads as a minimum, but the op is "
                        f"{v.op}.", "warning")]  # fmt: skip
    if v.op in (">=", ">") and high and not low:
        return [problem("op", f"the text near “{v.stated}” reads as a maximum, but the op is "
                        f"{v.op}.", "warning")]  # fmt: skip
    return []


def _kind_cue(p: Provision, own: str) -> list[Problem]:
    """A warning when a clause's verbs point to another kind: only *shall* (or *may not*,
    *must*) for a recommendation, only *should* for a requirement."""
    must = bool(re.search(r"\b(?:shall|must|may not|is required)\b", own))
    should = bool(re.search(r"\bshould\b", own))
    if p.kind == "recommendation" and must and not should:
        return [Problem("kind", f"{p.id}: its clause says shall or must, not should; is it a "
                        "requirement?", (p.id,), "warning", p.id)]  # fmt: skip
    if p.kind == "requirement" and should and not must:
        return [Problem("kind", f"{p.id}: its clause says should, not shall; is it a "
                        "recommendation?", (p.id,), "warning", p.id)]  # fmt: skip
    return []


def _close(a: float, b: float, tolerance: float) -> bool:
    return abs(a - b) <= tolerance * max(abs(a), abs(b), EPS)


def _fmt(x: float) -> str:
    return f"{x:g}"


_COLUMNS = ("id", "name", "op", "value", "when", "clause", "page", "stated", "extracted_by",
            "verdict", "error", "correct_value", "note")  # fmt: skip
_VERDICTS = ("ok", "wrong", "missing")


def review_rows(doc: Document) -> list[dict[str, str]]:
    """One row per value for a person to check against the document, in file order, with
    the verdict columns empty.

    Parameters
    ----------
    doc
        The draft.

    Returns
    -------
    list[dict[str, str]]
        The rows, by column.
    """
    return [{"id": p.id, "name": v.name, "op": v.op, "value": _cell(v.value), "when": v.when,
             "clause": v.clause or p.clause, "page": v.page or p.page, "stated": v.stated,
             "extracted_by": v.extracted_by or p.extracted_by, "verdict": "", "error": "",
             "correct_value": "", "note": ""}
            for p in doc.walk() for v in p.values]  # fmt: skip


def _cell(x: float | str) -> str:
    return x if isinstance(x, str) else _fmt(float(x))


def review_csv(doc: Document) -> str:
    """The review sheet as CSV, to fill in a spreadsheet: ``verdict`` is ``ok``, ``wrong``
    or ``missing``; ``error`` says what was wrong; ``correct_value`` gives the right value.

    Parameters
    ----------
    doc
        The draft.

    Returns
    -------
    str
        The CSV text.
    """
    buf = io.StringIO()
    w = csv.DictWriter(buf, _COLUMNS, lineterminator="\n")
    w.writeheader()
    w.writerows(review_rows(doc))
    return buf.getvalue()


@dataclass(frozen=True, slots=True)
class Review:
    """A review applied: the ``document`` with its verdicts written back, how many values were
    found right, wrong (by kind of error) and missing, and the ``notes`` reviewers left."""

    document: Document
    right: int = 0
    wrong: int = 0
    missing: int = 0
    errors: Counter = field(default_factory=Counter)
    notes: tuple[str, ...] = ()

    @property
    def reviewed(self) -> int:
        """The drafted values given a verdict."""
        return self.right + self.wrong

    @property
    def error_rate(self) -> float:
        """Wrong and missing values over all the values there should have been."""
        total = self.reviewed + self.missing
        return (self.wrong + self.missing) / total if total else 0.0

    def __str__(self) -> str:
        kinds = ", ".join(f"{k} {n}" for k, n in sorted(self.errors.items()))
        return (f"{self.reviewed} values reviewed: {self.right} right, {self.wrong} wrong"
                f"{f' ({kinds})' if kinds else ''}, {self.missing} missing; error rate "
                f"{self.error_rate:.0%}")  # fmt: skip


def apply_review(doc: Document, sheet: str, *, reviewer: str) -> Review:
    """Write a filled review sheet back: values found ``ok`` become ``validated`` by the
    reviewer; a ``wrong`` value with a ``correct_value`` takes it and is validated, since the
    reviewer checked it, and one without stays ``proposed`` with the reviewer's note;
    ``missing`` lines are counted. Lines with no verdict are left as they were.

    Parameters
    ----------
    doc
        The draft the sheet was made from.
    sheet
        The filled CSV (``review_csv``).
    reviewer
        Who reviewed it, written to ``validated_by``.

    Returns
    -------
    Review
        The document and the counts.

    Raises
    ------
    DataError
        A verdict that isn't ok, wrong or missing, or a line naming a value the draft
        doesn't have.
    """
    rows = list(csv.DictReader(io.StringIO(sheet)))
    by_value: dict[tuple[str, str], list[dict]] = {}
    right = wrong = missing = 0
    errors: Counter = Counter()
    notes = []
    for i, row in enumerate(rows, 2):
        verdict = (row.get("verdict") or "").strip().lower()
        if verdict and verdict not in _VERDICTS:
            raise DataError(f"review line {i}: the verdict is ok, wrong or missing, not "
                            f"“{verdict}”.")  # fmt: skip
        if verdict == "missing":
            missing += 1
            errors["missing"] += 0
            notes.append(f"missing: {row.get('id', '')} {row.get('name', '')} "
                         f"{row.get('note', '')}".strip())  # fmt: skip
            continue
        by_value.setdefault((row["id"], row["name"]), []).append({**row, "verdict": verdict,
                                                                  "line": i})  # fmt: skip
    provisions = []
    for p in doc.provisions:
        values = []
        for v in p.values:
            queue = by_value.get((p.id, v.name), [])
            entry = queue.pop(0) if queue else None
            if entry is None or not entry["verdict"]:
                values.append(v)
                continue
            if entry["verdict"] == "ok":
                right += 1
                values.append(replace(v, status="validated", validated_by=reviewer))
                continue
            wrong += 1
            errors[(entry.get("error") or "unspecified").strip()] += 1
            note = "; ".join(x for x in (v.note, (entry.get("note") or "").strip()) if x)
            fix = (entry.get("correct_value") or "").strip()
            if fix:
                values.append(replace(v, value=_parse_value(fix), status="validated",
                                      validated_by=reviewer, note=note))  # fmt: skip
            else:
                values.append(replace(v, status="proposed", note=note))
        provisions.append(replace(p, values=tuple(values)))
    left = [r for q in by_value.values() for r in q]
    if left:
        r = left[0]
        raise DataError(f"review line {r['line']}: {r['id']} has no value {r['name']} to "
                        "review.")  # fmt: skip
    del errors["missing"]
    return Review(replace(doc, provisions=tuple(provisions)), right, wrong, missing, errors,
                  tuple(notes))  # fmt: skip


def _parse_value(text: str) -> float | str:
    try:
        return float(text)
    except ValueError:
        return text


@dataclass(frozen=True, slots=True)
class Tried:
    """One ``case`` of a ``provision`` worked out (``got``); ``number`` is its place, from 1."""

    provision: Provision
    case: Case
    number: int
    got: Judgment

    @property
    def ok(self) -> bool:
        """Whether it came out as the person expected."""
        return self.got.outcome == self.case.expect

    @property
    def label(self) -> str:
        """The case's name, or its number."""
        return f"case “{self.case.name}”" if self.case.name else f"case {self.number}"

    @property
    def says(self) -> str:
        """The result in a sentence."""
        got = f"{self.got.outcome.replace('-', ' ')}: {self.got.why}."
        return got if self.ok else f"expected {self.case.expect.replace('-', ' ')}, but got {got}"


def try_cases(doc: Document) -> list[Tried]:
    """Work out every case of a document's provisions (``provisions.judge``).

    Parameters
    ----------
    doc
        The document.

    Returns
    -------
    list[Tried]
        The results, in walk order; each says whether it came out as expected (``ok``).
    """
    return [Tried(p, c, i, judge(doc, p.point, c.given))
            for p in doc.walk() for i, c in enumerate(p.cases, 1)]  # fmt: skip


def untried(doc: Document) -> dict[str, tuple[str, ...]]:
    """Which kinds of case each row with a limit still lacks: one ``met``, one ``missed``, one
    ``at the limit`` of each quantity, and one ``not applicable`` when the row, its
    only number or a row above it has a condition. Only a case that comes out as expected counts.

    Parameters
    ----------
    doc
        The document.

    Returns
    -------
    dict[str, tuple[str, ...]]
        The kinds lacking, by point, in walk order; rows that lack none are left out.
    """
    tried: dict[str, set[str]] = {}
    for t in try_cases(doc):
        if t.ok:
            kinds = tried.setdefault(t.provision.point, set())
            kinds.add(t.got.outcome.replace("-", " "))
            kinds.update(f"at {name}" for name in t.got.at_limit)
    out = {}
    for p in doc.walk():
        limits = [v for v in p.values if v.role == "limit"]
        if not limits:
            continue
        parts = p.point.split("/")
        above = [doc["/".join(parts[:i])] for i in range(1, len(parts) + 1)]
        bound = any(a.applies_when or a.except_when for a in above) or (
            len(limits) == 1 and bool(limits[0].when)
        )
        want = ("met", "missed", "at the limit", *(("not applicable",) if bound else ()))
        kinds = tried.get(p.point, set())
        if {f"at {v.name}" for v in limits} <= kinds:
            kinds = kinds | {"at the limit"}
        if left := tuple(k for k in want if k not in kinds):
            out[p.point] = left
    return out


UNCHECKED = {
    "check": "No check in the library tests it on a design",
    "part": "Checked only in part",
    "input": "Needs an input the design doesn't hold",
    "engineer": "For an engineer to judge",
    "outside": "For the specification or an inspection",
    "review": "Not yet compared with the document by a person",
}  # the groups of ``unchecked``, in the order a report gives them


@dataclass(frozen=True, slots=True)
class Unchecked:
    """One reason a provision isn't decided by a check: its ``group`` (a key of ``UNCHECKED``)
    and ``why``."""

    provision: Provision
    group: str
    why: str

    @property
    def point(self) -> str:
        """The provision's point."""
        return self.provision.point


def unchecked(doc: Document) -> list[Unchecked]:
    """What a check of a design against these rows doesn't decide, so that a clean result isn't
    read as full compliance. A row is listed once for each reason. Permissions, information and
    clauses that aren't rules are left out, and so is any clause of the document that no row
    cites: only a person with the document can say what those are.

    Parameters
    ----------
    doc
        The document.

    Returns
    -------
    list[Unchecked]
        The reasons, by group in the order of ``UNCHECKED``, then in walk order.
    """
    out = []
    for p in doc.walk():
        if p.severity is None or p.clause_type == "not-a-rule":
            continue
        leaf = not doc.children(p.point)
        coverage = doc.coverage_of(p.point) if leaf else ""
        if p.clause_type == "judgment":
            out.append(Unchecked(p, "engineer", p.note or "The clause calls for judgment."))
        elif p.clause_type == "outside-design" or coverage == "out-of-scope":
            out.append(Unchecked(p, "outside", p.note or "A design doesn't show it."))
        elif p.clause_type == "needs-data":
            out.append(Unchecked(p, "input", p.note or "The input it needs isn't named yet."))
        elif (leaf or p.values) and (coverage == "not-covered" or not p.check):
            out.append(Unchecked(p, "check", "Compare it by hand."))
        elif coverage == "partial":
            out.append(Unchecked(p, "part", p.note or "The part left out isn't named."))
        if p.exceptions and not p.except_when:
            out.append(Unchecked(p, "part", f"An exception no condition covers: {p.exceptions}"))
        if p.status != "validated" or any(v.status != "validated" for v in p.values):
            out.append(Unchecked(p, "review", "Its clause, meaning and numbers are a draft."))
    order = list(UNCHECKED)
    return sorted(out, key=lambda u: order.index(u.group))


def unchecked_csv(doc: Document) -> str:
    """The report of ``unchecked`` as CSV, with each row's id, clause, page, kind and summary.

    Parameters
    ----------
    doc
        The document.

    Returns
    -------
    str
        The CSV text.
    """
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(("group", "id", "clause", "page", "kind", "summary", "why"))
    for u in unchecked(doc):
        p = u.provision
        w.writerow((UNCHECKED[u.group], p.id, p.clause, p.page, p.kind, p.summary, u.why))
    return out.getvalue()


def unready(doc: Document) -> list[Problem]:
    """What keeps a draft from being released: rows no person has validated, clauses still
    ``pending``, a case that comes out otherwise than expected (``try_cases``), and every error
    ``verify`` finds without the text or ``provisions.check`` finds.

    Parameters
    ----------
    doc
        The draft.

    Returns
    -------
    list[Problem]
        The problems, all errors, each naming the provision's id in ``source``.
    """
    out = []
    for p in doc.walk():
        left = [v.name for v in p.values if v.status != "validated"]
        if p.status != "validated" or left:
            what = f" ({', '.join(dict.fromkeys(left))})" if left else ""
            out.append(Problem("review", f"{p.id}{what} is not reviewed yet.", (p.id,), "error",
                               p.id))  # fmt: skip
        if not _cited(p.clause):
            out.append(Problem("clause", f"{p.id} cites no clause.", (p.id,), "error", p.id))
    if not doc.provisions:
        out.append(Problem("empty", f"{doc.id} has no provisions.", (doc.id,), "error", doc.id))
    for t in try_cases(doc):
        if not t.ok:
            out.append(Problem("case", f"{t.provision.id} {t.label}: {t.says}", (t.provision.id,),
                               "error", t.provision.id))  # fmt: skip
    return out + [p for p in (*verify(doc), *check_rows(doc)) if p.severity == "error"]


def release(doc: Document, previous: Document | None = None) -> Document:
    """The draft as the next release of its edition's rows, for a design to be pinned to
    (``references.pin``). Save it as a file of its own and never change it.

    Parameters
    ----------
    doc
        The draft.
    previous
        The newest release of the same edition, if there is one.

    Returns
    -------
    Document
        The document with its ``release`` number: 1, or one more than the last.

    Raises
    ------
    DataError
        Something is left to do (``unready``), ``previous`` is another document or edition,
        or nothing has changed since it.
    """
    if left := unready(doc):
        raise DataError(f"{doc.id} can't be released:\n" + "\n".join(f"- {p}" for p in left))
    if previous is None:
        return replace(doc, release=1)
    if previous.id != doc.id:
        raise DataError(f"{previous.id} is not an earlier release of {doc.id}.")
    if replace(doc, release=previous.release).fingerprint == previous.fingerprint:
        raise DataError(f"Nothing has changed since {doc.id} release {previous.release}.")
    return replace(doc, release=previous.release + 1)
