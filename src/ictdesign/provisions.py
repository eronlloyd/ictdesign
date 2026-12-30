"""Provisions: the requirements and recommendations of codes, standards and owner design
standards, one discrete point per record (#639).

A code says what a design must do; a standard says what it must do and what it should do, and
often packs several points into one clause. A ``Provision`` is one such point. Its ``kind``
says how strongly it binds: a ``requirement`` (*shall*), a ``recommendation`` (*should*), a
``permission`` (*may*) or ``information``. Its ``authority`` says who stands behind it: a
``code`` adopted by the authority having jurisdiction, a ``standard``, an ``owner``'s design
standard or ``practice``. Codes and standards use the same records; only the authority differs.

Provisions are never a standard's text. Each cites its document and clause and says in a few
words of our own what it asks (``summary``). Rows start ``proposed`` and are approved and then
validated against the document by a person (``validated_by``).

**A document.** A ``Document`` is one edition of one code or standard: a TOML file with a
``[document]`` table and its ``[[provision]]`` rows. The library's files are in
``data/provisions/`` (``document(slug)``); a project's own, such as a client's design standard,
load from a path (``load``) or text (``loads``):

>>> doc = loads('''
... [document]
... slug = "owner-std"
... name = "Owner data center design standard"
... edition = "2026"
... authority = "owner"
... source = "The owner's design standard, issued for the project"
...
... [[provision]]
... point = "power"
... kind = "requirement"
... summary = "Two utility feeds"
... source = "Owner standard, section 4"
...
... [[provision]]
... point = "power/separate-routes"
... kind = "requirement"
... summary = "Feeds enter on separate routes"
... check = "manual"
... coverage = "covered"
... source = "Owner standard, section 4"
...
... [[provision]]
... point = "power/separate-substations"
... kind = "recommendation"
... summary = "Feeds come from separate substations"
... source = "Owner standard, section 4"
... ''')
>>> p = doc["power/separate-routes"]
>>> p.id, p.parent, p.severity, p.authority
('owner-std:2026/power/separate-routes', 'power', 'error', 'owner')

**Points and subsections.** A provision's ``point`` is its path in the document, with ``/``
between levels, so a clause that holds several points breaks out into sub-provisions as deep
as it needs. The parent is the path without its last part, and it must be a provision of the
same document. ``combine`` says how a parent's children add up when a design is checked:
``all`` of them (the default), ``any`` one, or ``n_of`` them (with ``n``):

>>> [c.point for c in doc.children("power")]
['power/separate-routes', 'power/separate-substations']
>>> [(p.point, doc.depth(p)) for p in doc.walk()]
[('power', 0), ('power/separate-routes', 1), ('power/separate-substations', 1)]

**Coverage.** Each discrete point (a provision without children) says whether the library
checks it: ``covered``, ``partial``, ``not-covered`` (the default) or ``out-of-scope``, and
``check`` names the check that tests it, or ``manual``. A parent's coverage comes from its
children: covered when every child is, not covered when none is, and partial between:

>>> doc.coverage_of("power")
'partial'
>>> print(doc.coverage())
requirements: 1 of 1 covered
recommendations: 0 of 1 covered, 1 not covered

``check(doc)`` reports what a reviewer should look at as ``Problem``s, and ``coverage_rows``
gives the coverage matrix as table rows. When a design is checked against a provision, a
failed requirement is an error and a missed recommendation a warning (``Provision.severity``),
each naming the provision's ``id`` in its ``source``.

**Checking a design.** ``assess`` takes whether a design meets each provision checked (a
check's findings or a reviewer's answers), what the design is (``context``, for each
provision's ``applies_when``) and the provisions set aside on purpose (``Deviation``s). Each
parent then takes its outcome from its children, and the assessment says what is met, missed
and set aside:

>>> a = assess(doc, {"power/separate-routes": True}, deviations=[
...     Deviation("power/separate-substations", "one substation serves the site", "Owner")])
>>> a.outcome("power"), a.outcome("power/separate-substations")
('deviation', 'deviation')
>>> print(a)
requirements: 1 of 1 met
recommendations: 0 of 1 met, 1 deviation recorded
>>> a.problems()
[]

A missed requirement is an error and a missed recommendation a warning; a requirement set
aside is a ``variance`` warning, since it needs the approval of the authority having
jurisdiction or the owner. ``applies_when`` is a condition in the style engine's expression
language (``draw.expressions``), so a provision can apply only to some designs:

>>> p = Provision("owner-std", "2026", "cooling/n-plus-1", "requirement", "N+1 cooling units",
...               "Owner standard, section 6", applies_when="availability_class >= 2")
>>> applies(p, {"availability_class": 3}), applies(p, {"availability_class": 1})
(True, False)

**Values.** A provision that fixes a number carries it as a ``[[provision.value]]`` row
(``Value``): the quantity with its unit last, the comparison a design must meet, the number
or an expression over the subject's fields, the condition under which the row applies, the
finer clause and the value as the document writes it (``stated``), each ``proposed`` until a
person validates it. ``Document.limit`` gives the row that applies, so a drawing test reads
its limit from the provision it reports against. ``ictdesign.distill`` checks drafted rows
against a section's text and runs the review (#744):

>>> osha = document("osha-1910-303")
>>> v = osha.limit("working-space/depth", "depth_mm",
...                {"voltage_to_ground_v": 277, "condition": "B", "built": "2020-06-01"})
>>> v.value, v.stated, v.meets(950)
(1000, '1.0 m (3.5 ft)', False)

**Exceptions and clause types.** ``exceptions`` says in our own words what a clause leaves out,
and ``except_when`` is the same as a condition, so a provision applies when ``applies_when``
holds and ``except_when`` doesn't. ``clause_type`` sorts the clause by what can be done with it
(``CLAUSE_TYPES``): ``checkable``, ``needs-data``, ``judgment``, ``outside-design`` or
``not-a-rule``; ``distill.unchecked`` lists what no check decides, by type.

**Cases.** A ``[[provision.case]]`` row (``Case``) is a design made up to try a provision on: its
fields and measured quantities (``given``) and the outcome a person ``expect``s. ``judge`` works
out the outcome from the provision's numbers, and ``distill.try_cases`` compares the two:

>>> panel = {"voltage_to_ground_v": 277, "equipment_width_mm": 900, "door_opening_deg": 90}
>>> j = judge(osha, "working-space/width", panel | {"width_mm": 762})
>>> j.outcome, j.why
('missed', 'width_mm is 762, and must be at least 900')
>>> j = judge(osha, "working-space/width", panel)
>>> j.outcome, j.why
('unknown', 'width_mm is not given')

**The record.** A provisions file is a profile of the ictdesign format: TOML with the header
``format = "ictdesign.provisions"`` and ``schema = 1`` (a file without it reads as schema 1),
and as JSON ``Document.to_dict()`` gives the same tables under the same header, which
``from_dict`` reads back; ``dumps`` writes the TOML. One file can hold many documents, each a
``[[document]]`` with its ``[[document.provision]]`` rows: ``dumps_all`` writes it and
``loads_all`` or ``load_all`` reads it.

**Editions and releases.** Each edition is a document of its own, so a new edition never changes
the rows of the one before (``editions(slug)``, ``document(slug, edition)``). How documents are
split among files changes nothing: ``load_all`` reads a project's folder, or one file, whether
each file holds one document or all of them do. Within an edition,
``release`` numbers each issue of its rows (0 until the first), and ``Document.fingerprint``
changes with any change to them, so a design can say which rows it was checked against
(``ictdesign.references``):

>>> document("osha-1910-303").release, doc.fingerprint[:7]
(0, 'sha256:')
"""

import hashlib
import json
import re
import tomllib
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, fields
from functools import cache
from importlib import resources
from pathlib import Path
from typing import TYPE_CHECKING, Literal

from ._reading import toml
from .data import DataError
from .problems import Problem

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .draw.sheets import SheetSet, Table


KINDS = ("requirement", "recommendation", "permission", "information")
AUTHORITIES = ("code", "standard", "owner", "practice")
COMBINES = ("all", "any", "n_of")
COVERAGES = ("covered", "partial", "not-covered", "out-of-scope")
STATUSES = ("proposed", "approved", "validated")
# What can be done with a clause: write a rule; write one and add the input it lacks; leave it to
# an engineer; send it to the specification or an inspection; use it to define terms.
CLAUSE_TYPES = ("checkable", "needs-data", "judgment", "outside-design", "not-a-rule")
EXPECTS = ("met", "missed", "not-applicable", "unknown")  # what a case can expect
_VERBS = {"requirement": "shall", "recommendation": "should", "permission": "may",
         "information": ""}  # fmt: skip
SEVERITIES: dict[str, Literal["error", "warning"]] = {"requirement": "error",
                                                      "recommendation": "warning"}  # fmt: skip

_DOCUMENT_KEYS = {"slug", "name", "edition", "release", "authority", "source", "url",
                  "note"}  # fmt: skip
_PROVISION_KEYS = {"point", "clause", "page", "kind", "summary", "source", "authority",
                   "applies_when", "combine", "n", "check", "coverage", "status",
                   "validated_by", "extracted_by", "note", "value", "clause_type",
                   "exceptions", "except_when", "case"}  # fmt: skip


FORMAT = "ictdesign.provisions"  # the header a provisions file carries
SCHEMA = 1  # the layout of a provisions file this library reads and writes
OPS = (">=", "<=", ">", "<", "==")
ROLES = ("limit", "threshold")  # a limit a design must meet; a threshold in applies_when
# The units a value's name may end in: the dimension and the factor to its base unit (mm for
# lengths, mm2 for areas, V, A, W, kg, s, Pa). Temperature has no factor: it is never scaled.
UNITS: dict[str, tuple[str, float | None]] = {
    "mm": ("length", 1.0), "m": ("length", 1000.0), "km": ("length", 1e6),
    "mm2": ("area", 1.0), "m2": ("area", 1e6),
    "v": ("voltage", 1.0), "kv": ("voltage", 1000.0), "a": ("current", 1.0),
    "w": ("power", 1.0), "kw": ("power", 1000.0), "kg": ("mass", 1.0),
    "s": ("time", 1.0), "min": ("time", 60.0), "h": ("time", 3600.0),
    "pa": ("pressure", 1.0), "kpa": ("pressure", 1000.0), "c": ("temperature", None),
    "pct": ("ratio", 1.0), "db": ("level", 1.0), "lux": ("illuminance", 1.0),
    "count": ("count", 1.0), "u": ("rack-unit", 1.0), "deg": ("angle", 1.0),
}  # fmt: skip

_CASE_KEYS = {"name", "given", "expect", "note"}
_VALUE_KEYS = {"name", "op", "value", "role", "when", "clause", "page", "stated",
               "status", "extracted_by", "validated_by", "note"}  # fmt: skip


def unit_of(name: str) -> str:
    """The unit a quantity's name ends in: ``mm`` for ``depth_mm``, ``kg_per_m2`` for
    ``load_kg_per_m2``, or ``""`` when the name carries none the library knows.

    Parameters
    ----------
    name
        A quantity's name, unit last.

    Returns
    -------
    str
        The unit, or ``""``.

    >>> unit_of("depth_mm"), unit_of("load_kg_per_m2"), unit_of("depth")
    ('mm', 'kg_per_m2', '')
    """
    parts = name.lower().split("_")
    if len(parts) >= 4 and parts[-2] == "per" and {parts[-3], parts[-1]} <= set(UNITS):
        return "_".join(parts[-3:])
    return parts[-1] if len(parts) >= 2 and parts[-1] in UNITS else ""


@dataclass(frozen=True, slots=True)
class Value:
    """One number a provision fixes: the quantity (``name``, unit last), how a design's value
    must compare with it (``op``), the limit itself (``value``: a number in the name's unit,
    or an expression over the subject's fields such as ``max(762, equipment_width_mm)``) and
    the condition under which this row is the one that applies (``when``). A ``threshold``
    (``role``) is not a limit but a number the provision's ``applies_when`` tests, kept as a
    row so its clause and stated form are checked too. ``clause``, ``page`` and
    ``stated`` say where the document gives it and how it writes it (``0.9 m``: a number and
    unit, never its text), so a reviewer can find it; ``status`` says whether a person has
    checked it against the document (``validated_by``) and ``extracted_by`` who drafted it."""

    name: str
    op: str
    value: float | str
    role: str = "limit"  # limit, or threshold: a number in the provision's applies_when
    when: str = ""
    clause: str = ""
    stated: str = ""
    status: str = "proposed"
    extracted_by: str = ""
    validated_by: str = ""
    note: str = ""
    page: str = ""  # the printed page, when it isn't the provision's

    @property
    def unit(self) -> str:
        """The unit the name ends in (``mm`` for ``depth_mm``)."""
        return unit_of(self.name)

    def applies(self, context: Mapping[str, object] | None = None) -> bool:
        """Whether this row is the one that applies to a subject: its ``when`` condition,
        with a field the context lacks read as ``null``.

        Parameters
        ----------
        context
            The subject's fields.

        Returns
        -------
        bool
            True when it applies (always, with no condition).
        """
        if not self.when.strip():
            return True
        from .draw.expressions import parse

        return parse(self.when).test(context or {})

    def limit(self, context: Mapping[str, object] | None = None) -> float | None:
        """The limit for a subject: the number, or the expression worked out over its fields.

        Parameters
        ----------
        context
            The subject's fields, for an expression.

        Returns
        -------
        float | None
            The limit in the name's unit, or None when the expression needs a field the
            context lacks.

        >>> v = Value("width_mm", ">=", "max(762, equipment_width_mm)")
        >>> v.limit({"equipment_width_mm": 900}), v.limit({})
        (900.0, None)
        """
        if not isinstance(self.value, str):
            return float(self.value)
        from .draw.expressions import parse

        expr, context = parse(self.value), context or {}
        if not expr.fields <= set(context):
            return None
        got = expr.evaluate(context)
        return float(got) if isinstance(got, int | float) and not isinstance(got, bool) else None

    def meets(self, value: float | None,
              context: Mapping[str, object] | None = None) -> bool | None:  # fmt: skip
        """Whether a measured value meets the limit.

        Parameters
        ----------
        value
            The design's measured value, in the name's unit, or None when it isn't known.
        context
            The subject's fields, for an expression.

        Returns
        -------
        bool | None
            True or False, or None when the value or the limit can't be known.

        >>> Value("depth_mm", ">=", 900).meets(700)
        False
        """
        limit = self.limit(context)
        if value is None or limit is None:
            return None
        from .precision import at_least, close, within

        return {">=": at_least(value, limit), "<=": within(value, limit),
                ">": value > limit and not close(value, limit),
                "<": value < limit and not close(value, limit),
                "==": close(value, limit)}[self.op]  # fmt: skip


def _page_faults(where: str, row: Mapping[str, object]) -> list[str]:
    if isinstance(row.get("page", ""), str):
        return []
    return [f'{where}: page is text, as "88" or "88-89", not {row["page"]!r}.']


def _value_faults(where: str, row: object) -> list[str]:
    if not isinstance(row, dict):
        return [f"{where}: a value is a table."]
    out = [f"{where}: unknown key “{k}”." for k in sorted(set(row) - _VALUE_KEYS)]
    out += [f"{where} has no {k}." for k in ("name", "op", "value") if k not in row]
    name = str(row.get("name", ""))
    if name and not unit_of(name):
        out.append(f"{where}: the name “{name}” ends in no unit the library knows "
                   f"({', '.join(UNITS)}), as depth_mm does.")  # fmt: skip
    if "op" in row:
        out += _choice(where, "op", row["op"], OPS)
    out += _choice(where, "status", row.get("status", "proposed"), STATUSES)
    out += _choice(where, "role", row.get("role", "limit"), ROLES)
    if row.get("status") == "validated" and not str(row.get("validated_by", "")).strip():
        out.append(f"{where} is validated but doesn't say by whom (validated_by).")
    out += _page_faults(where, row)
    value = row.get("value")
    if isinstance(value, str):
        out += _expression(where, "value", value)
    elif "value" in row and (isinstance(value, bool) or not isinstance(value, int | float)):
        out.append(f"{where}: value is a number or an expression, not “{value}”.")
    if str(row.get("when", "")).strip():
        out += _expression(where, "when", str(row["when"]))
    return out


@dataclass(frozen=True, slots=True)
class Case:
    """A design made up to try a provision on. ``given`` holds the fields its conditions read and
    the quantities measured, by name (``{"raised_floor": True, "width_mm": 1200}``), and
    ``expect`` the outcome a person says it should have: one of ``EXPECTS``."""

    given: Mapping[str, object] = field(hash=False)
    expect: str
    name: str = ""
    note: str = ""


def _case_faults(where: str, row: object) -> list[str]:
    if not isinstance(row, dict):
        return [f"{where}: a case is a table."]
    out = [f"{where}: unknown key “{k}”." for k in sorted(set(row) - _CASE_KEYS)]
    out += _choice(where, "expect", row.get("expect"), EXPECTS)
    given = row.get("given")
    if not isinstance(given, dict) or not given:
        return [*out, f"{where} has no given: the design's fields, by name."]
    odd = {k: v for k, v in given.items() if not isinstance(v, bool | int | float | str)}
    return out + [f"{where}: {k} is a number, text, true or false, not {odd[k]!r}." for k in odd]


@dataclass(frozen=True, slots=True)
class Provision:
    """One discrete point of a document: what kind it is, who stands behind it, a short summary
    in our own words, the clause it comes from, and whether the library checks it."""

    document: str
    edition: str
    point: str
    kind: str  # requirement, recommendation, permission or information
    summary: str
    source: str
    authority: str = "standard"  # code, standard, owner or practice
    clause: str = "pending"  # the clause cited, never its text; pending until confirmed
    applies_when: str = ""  # a condition in the style engine's expression language
    combine: str = "all"  # how the children add up: all, any or n_of
    n: int = 0  # for n_of: how many children must be met
    check: str = ""  # the library check that tests it, or "manual"
    coverage: str = ""  # covered, partial, not-covered or out-of-scope; "" = from children
    status: str = "proposed"  # proposed, approved or validated
    validated_by: str = ""
    note: str = ""
    values: tuple[Value, ...] = ()  # the numbers it fixes, [[provision.value]] rows
    extracted_by: str = ""  # who drafted the row: a person, or "agent"
    page: str = ""  # the page the clause is printed on, "88" or "88-89"
    clause_type: str = ""  # one of CLAUSE_TYPES, or "" when not sorted yet
    exceptions: str = ""  # what the clause leaves out, in our own words
    except_when: str = (
        ""  # the exceptions as a condition: the provision doesn't apply when it holds
    )
    cases: tuple[Case, ...] = ()  # designs to try it on, [[provision.case]] rows

    @property
    def id(self) -> str:
        """The provision's key: ``<document>:<edition>/<point>``, the edition in lower case."""
        return f"{self.document}:{self.edition.lower()}/{self.point}"

    @property
    def parent(self) -> str:
        """The point of the provision this one breaks out of, or ``""`` for a top-level one."""
        return self.point.rpartition("/")[0]

    @property
    def verb(self) -> str:
        """The verb a document states this kind with: *shall*, *should*, *may*, or none."""
        return _VERBS[self.kind]

    @property
    def severity(self) -> Literal["error", "warning"] | None:
        """How a design that misses it is reported: ``"error"`` for a requirement,
        ``"warning"`` for a recommendation, None for a permission or information."""
        return SEVERITIES.get(self.kind)


@dataclass(frozen=True, slots=True)
class Coverage:
    """How many discrete points of each kind the library covers: ``counts`` by
    ``(kind, coverage)``."""

    counts: dict[tuple[str, str], int] = field(default_factory=dict)

    def total(self, kind: str) -> int:
        """The discrete points of one kind.

        Parameters
        ----------
        kind
            A provision kind.

        Returns
        -------
        int
            How many there are.
        """
        return sum(n for (k, _), n in self.counts.items() if k == kind)

    def count(self, kind: str, coverage: str) -> int:
        """The discrete points of one kind with one coverage.

        Parameters
        ----------
        kind
            A provision kind.
        coverage
            A coverage.

        Returns
        -------
        int
            How many there are.
        """
        return self.counts.get((kind, coverage), 0)

    def __str__(self) -> str:
        lines = []
        for kind in KINDS:
            total = self.total(kind)
            if not total:
                continue
            parts = [f"{self.count(kind, 'covered')} of {total} covered"]
            parts += [f"{self.count(kind, c)} {c.replace('-', ' ')}" for c in COVERAGES[1:]
                      if self.count(kind, c)]  # fmt: skip
            lines.append(f"{kind}s: " + ", ".join(parts))
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class Document:
    """One edition of one code, standard or design standard, and its provisions in file
    order. ``release`` numbers the issues of this edition's rows, 0 before the first."""

    slug: str
    name: str
    edition: str
    authority: str
    source: str
    provisions: tuple[Provision, ...] = ()
    url: str = ""
    note: str = ""
    release: int = 0
    _by_point: dict[str, Provision] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "_by_point", {p.point: p for p in self.provisions})

    def __getitem__(self, point_or_id: str) -> Provision:
        found = self.get(point_or_id)
        if found is None:
            raise DataError(f"{self.slug} has no provision “{point_or_id}”.")
        return found

    def __contains__(self, point_or_id: object) -> bool:
        return isinstance(point_or_id, str) and self.get(point_or_id) is not None

    def __iter__(self):
        return iter(self.provisions)

    def __len__(self) -> int:
        return len(self.provisions)

    @property
    def id(self) -> str:
        """The document's key: ``<slug>:<edition>``, the edition in lower case."""
        return f"{self.slug}:{self.edition.lower()}"

    @property
    def fingerprint(self) -> str:
        """A hash of the whole record (``to_dict``), ``sha256:…``: the same for the same rows
        however the file is laid out or commented, and different after any change to them."""
        text = json.dumps(_plain(self.to_dict()), sort_keys=True, ensure_ascii=False,
                          separators=(",", ":"))  # fmt: skip
        return "sha256:" + hashlib.sha256(text.encode()).hexdigest()

    def get(self, point_or_id: str) -> Provision | None:
        """A provision by its point or its full id, or None.

        Parameters
        ----------
        point_or_id
            A point (``power/separate-routes``) or id (``owner-std:2026/power``).

        Returns
        -------
        Provision | None
            The provision, or None when there is none.
        """
        prefix = self.id + "/"
        point = point_or_id.removeprefix(prefix)
        return self._by_point.get(point)

    def roots(self) -> list[Provision]:
        """The top-level provisions, in file order.

        Returns
        -------
        list[Provision]
            The provisions with no parent.
        """
        return [p for p in self.provisions if not p.parent]

    def children(self, point: str) -> list[Provision]:
        """The provisions one point breaks out into, in file order.

        Parameters
        ----------
        point
            A point or id.

        Returns
        -------
        list[Provision]
            Its sub-provisions, one level down.
        """
        parent = self[point].point
        return [p for p in self.provisions if p.parent == parent]

    def depth(self, provision: Provision) -> int:
        """How many levels down a provision sits: 0 for a top-level one.

        Parameters
        ----------
        provision
            A provision of this document.

        Returns
        -------
        int
            Its depth.
        """
        return provision.point.count("/")

    def walk(self) -> list[Provision]:
        """Every provision, each parent before its children, siblings in file order.

        Returns
        -------
        list[Provision]
            The provisions.
        """
        out: list[Provision] = []

        def visit(p: Provision) -> None:
            out.append(p)
            for c in self.children(p.point):
                visit(c)

        for r in self.roots():
            visit(r)
        return out

    def leaves(self) -> list[Provision]:
        """The discrete points: provisions with no sub-provisions, in walk order.

        Returns
        -------
        list[Provision]
            The provisions without children.
        """
        parents = {p.parent for p in self.provisions}
        return [p for p in self.walk() if p.point not in parents]

    def coverage_of(self, point: str) -> str:
        """A provision's coverage: its own for a discrete point (``not-covered`` when it gives
        none), else from its children: the one they share, or ``partial`` when they differ
        (children out of scope are left out unless all are).

        Parameters
        ----------
        point
            A point or id.

        Returns
        -------
        str
            One of ``COVERAGES``.
        """
        p = self[point]
        kids = self.children(p.point)
        if not kids:
            return p.coverage or "not-covered"
        found = {self.coverage_of(c.point) for c in kids}
        if found == {"out-of-scope"}:
            return "out-of-scope"
        found.discard("out-of-scope")
        return found.pop() if len(found) == 1 else "partial"

    def coverage(self) -> Coverage:
        """How many discrete points of each kind the library covers.

        Returns
        -------
        Coverage
            Counts by kind and coverage.
        """
        counts = Counter((p.kind, self.coverage_of(p.point)) for p in self.leaves())
        return Coverage(dict(counts))

    def coverage_rows(self) -> list[dict[str, str]]:
        """The coverage matrix, one row per provision in walk order: ``id``, ``clause``,
        ``kind``, ``authority``, ``summary``, ``check``, ``coverage``, ``status``, and
        ``depth`` (as text) for indenting.

        Returns
        -------
        list[dict[str, str]]
            The rows.
        """
        return [{"id": p.id, "depth": str(self.depth(p)), "clause": p.clause, "kind": p.kind,
                 "authority": p.authority, "summary": p.summary, "check": p.check,
                 "coverage": self.coverage_of(p.point), "status": p.status}
                for p in self.walk()]  # fmt: skip

    def values(self, point: str, name: str = "",
               context: Mapping[str, object] | None = None) -> list[Value]:  # fmt: skip
        """The value rows of one provision that apply to a subject.

        Parameters
        ----------
        point
            The provision's point or id.
        name
            Only the rows of this quantity; all of them when empty.
        context
            The subject's fields, for each row's ``when``; every row when None.

        Returns
        -------
        list[Value]
            The rows, in file order.
        """
        rows = [v for v in self[point].values if not name or v.name == name]
        return rows if context is None else [v for v in rows if v.applies(context)]

    def limit(self, point: str, name: str,
              context: Mapping[str, object] | None = None) -> Value:  # fmt: skip
        """The one limit row of a quantity that applies to a subject, for a drawing test or a
        check to read its limit from the provision it reports against.

        Parameters
        ----------
        point
            The provision's point or id.
        name
            The quantity, as ``depth_mm``.
        context
            The subject's fields, for each row's ``when``.

        Returns
        -------
        Value
            The row.

        Raises
        ------
        DataError
            No row applies, or more than one does (its conditions overlap, or the context
            lacks a field they need).
        """
        rows = [v for v in self.values(point, name, context or {}) if v.role == "limit"]
        if len(rows) != 1:
            got = "none" if not rows else f"{len(rows)} ({', '.join(v.when for v in rows)})"
            raise DataError(f"{self[point].id} {name}: one value row applies to a subject, "
                            f"but {got} do for {dict(context or {})}.")  # fmt: skip
        return rows[0]

    def to_dict(self) -> dict:
        """The document as a JSON record of the ictdesign format: the header
        (``ictdesign.provisions``, schema 1), then ``document`` and ``provision`` as in the
        TOML file, fields at their defaults left out.

        Returns
        -------
        dict
            Plain data, ready for ``json.dumps``.
        """
        head = {"slug": self.slug, "name": self.name, "edition": self.edition,
                "release": self.release,
                "authority": self.authority, "source": self.source, "url": self.url,
                "note": self.note}  # fmt: skip
        return {"format": FORMAT, "schema": SCHEMA,
                "document": {k: v for k, v in head.items() if v},
                "provision": [_provision_data(p, self.authority)
                              for p in self.provisions]}  # fmt: skip


def _plain(x):
    """Data with whole floats as integers, so 1200 and 1200.0 read as the same number."""
    if isinstance(x, dict):
        return {k: _plain(v) for k, v in x.items()}
    if isinstance(x, list):
        return [_plain(v) for v in x]
    return int(x) if isinstance(x, float) and x.is_integer() else x


def _choice(where: str, key: str, value: object, allowed: tuple[str, ...]) -> list[str]:
    if value in allowed:
        return []
    return [f"{where}: {key} is one of {', '.join(allowed)}, not “{value}”."]


def _expression(where: str, key: str, text: str) -> list[str]:
    from .draw.expressions import ExpressionError, parse

    try:
        parse(text)
    except ExpressionError as e:
        return [f"{where}: {key} can't be read: {e}"]
    return []


def _condition(where: str, text: str) -> list[str]:
    return _expression(where, "applies_when", text)


def loads(text: str, name: str = "the provisions file") -> Document:
    """A document read from TOML text: a ``[document]`` table and its ``[[provision]]`` rows.

    Parameters
    ----------
    text
        The TOML text.
    name
        What to call the file in errors.

    Returns
    -------
    Document
        The document.

    Raises
    ------
    DataError
        The text is not a document: every fault is listed at once.
    """
    data = _parsed(text, name)
    if isinstance(data.get("document"), list):
        raise DataError(f"{name} holds a list of documents; read it with load_all or loads_all.")
    return _build(data, name)


def loads_all(text: str, name: str = "the provisions file") -> list[Document]:
    """Every document in TOML text that may hold several, so that many standards can share one
    file: each is a ``[[document]]`` with its ``[[document.provision]]`` rows below it. Text with
    one ``[document]`` table, as ``loads`` reads, gives a list of one.

    Parameters
    ----------
    text
        The TOML text.
    name
        What to call the file in errors.

    Returns
    -------
    list[Document]
        The documents, in file order.

    Raises
    ------
    DataError
        The text is not a file of documents, one of them has faults, or two are the same release
        of the same edition.

    >>> osha = document("osha-1910-303")
    >>> [d.id for d in loads_all(dumps_all([osha, document("nesc")]))]
    ['osha-1910-303:2007', 'nesc:2023']
    """
    return _build_all(_parsed(text, name), name)


def _build_all(data: dict, name: str) -> list[Document]:
    heads = data.get("document")
    if not isinstance(heads, list):
        return [_build(data, name)]
    if not heads:
        raise DataError(f"{name} has no documents.")
    if extra := sorted(set(data) - {"format", "schema", "document"}):
        raise DataError(f"{name}: unknown table “{extra[0]}”; in a file of several documents each "
                        "row is a [[document.provision]].")  # fmt: skip
    top = {k: data[k] for k in ("format", "schema") if k in data}
    found: dict[tuple[str, str, int], Document] = {}
    for i, head in enumerate(heads, 1):
        if not isinstance(head, dict):
            raise DataError(f"{name}: document {i} is not a [[document]] table.")
        one = {k: v for k, v in head.items() if k != "provision"}
        doc = _build({**top, "document": one, "provision": head.get("provision", [])},
                     f"{name}, document {head.get('slug') or i}")  # fmt: skip
        if _release(doc) in found:
            raise DataError(f"{name} holds {doc.id} release {doc.release} twice; give one of "
                            "them another release.")  # fmt: skip
        found[_release(doc)] = doc
    return list(found.values())


def _release(doc: Document) -> tuple[str, str, int]:
    return doc.slug, doc.edition.lower(), doc.release


def _parsed(text: str, name: str) -> dict:
    try:
        return toml(text)
    except tomllib.TOMLDecodeError as e:
        raise DataError(f"{name} is not TOML: {e}.") from None


def _build(data: dict, name: str) -> Document:
    """A document from its data, as read from TOML or a JSON record: every fault at once."""
    faults: list[str] = []
    fmt, schema = data.get("format", FORMAT), data.get("schema", SCHEMA)
    if fmt != FORMAT:
        raise DataError(f"{name} is “{fmt}”, not a provisions file ({FORMAT}).")
    if isinstance(schema, bool) or not isinstance(schema, int) or not 1 <= schema <= SCHEMA:
        raise DataError(f"{name} has schema {schema!r}; this library reads provisions files "
                        f"of schema 1 to {SCHEMA}.")  # fmt: skip
    head = data.get("document")
    if not isinstance(head, dict):
        raise DataError(f"{name} has no [document] table.")
    faults += [f"[document]: unknown key “{k}”." for k in sorted(set(head) - _DOCUMENT_KEYS)]
    faults += [f"[document] has no {k}." for k in ("slug", "name", "edition", "source")
               if not str(head.get(k, "")).strip()]  # fmt: skip
    release = head.get("release", 0)
    if isinstance(release, bool) or not isinstance(release, int) or release < 0:
        faults.append(f"[document]: release is a whole number from 0, not {release!r}.")
    authority = head.get("authority", "standard")
    faults += _choice("[document]", "authority", authority, AUTHORITIES)
    extra = sorted(set(data) - {"format", "schema", "document", "provision"})
    faults += [f"{name}: unknown table “{k}”." for k in extra]
    rows = data.get("provision", [])
    if not isinstance(rows, list) or not rows:
        faults.append(f"{name} has no [[provision]] rows.")
        rows = []
    slug, edition = str(head.get("slug", "")), str(head.get("edition", ""))
    provisions, seen = [], set()
    for i, row in enumerate(rows, 1):
        where = f"[[provision]] {row.get('point') or i}"
        faults += [f"{where}: unknown key “{k}”." for k in sorted(set(row) - _PROVISION_KEYS)]
        faults += [f"{where} has no {k}." for k in ("point", "kind", "summary", "source")
                   if not str(row.get(k, "")).strip()]  # fmt: skip
        faults += _choice(where, "kind", row.get("kind"), KINDS)
        faults += _choice(where, "combine", row.get("combine", "all"), COMBINES)
        faults += _choice(where, "status", row.get("status", "proposed"), STATUSES)
        if "authority" in row:
            faults += _choice(where, "authority", row["authority"], AUTHORITIES)
        if "coverage" in row:
            faults += _choice(where, "coverage", row["coverage"], COVERAGES)
        if str(row.get("applies_when", "")).strip():
            faults += _condition(where, str(row["applies_when"]))
        if str(row.get("except_when", "")).strip():
            faults += _expression(where, "except_when", str(row["except_when"]))
        if row.get("clause_type", "") != "":
            faults += _choice(where, "clause_type", row["clause_type"], CLAUSE_TYPES)
        cases = row.get("case", [])
        if not isinstance(cases, list):
            faults.append(f"{where}: case is a list of [[provision.case]] tables.")
            cases = []
        for j, c in enumerate(cases, 1):
            label = c.get("name") or j if isinstance(c, dict) else j
            faults += _case_faults(f"{where} case {label}", c)
        faults += _page_faults(where, row)
        values = row.get("value", [])
        if not isinstance(values, list):
            faults.append(f"{where}: value is a list of [[provision.value]] tables.")
            values = []
        for j, v in enumerate(values, 1):
            label = v.get("name", j) if isinstance(v, dict) else j
            faults += _value_faults(f"{where} value {label}", v)
        point = str(row.get("point", ""))
        if point in seen:
            faults.append(f"{where}: the point is given twice.")
        if point and (point.startswith("/") or point.endswith("/") or "//" in point):
            faults.append(f"{where}: a point is parts joined by single slashes.")
        seen.add(point)
        provisions.append(row)
    for row in provisions:
        parent = str(row.get("point", "")).rpartition("/")[0]
        if parent and parent not in seen:
            faults.append(f"[[provision]] {row['point']}: its parent “{parent}” is not a "
                          "provision of the document.")  # fmt: skip
    if faults:
        raise DataError(f"{name} can't be read:\n" + "\n".join(f"- {f}" for f in faults))
    built = tuple(
        Provision(document=slug, edition=edition,
                  **{"authority": authority,
                     **{k: v for k, v in row.items() if k not in ("value", "case")}},
                  values=tuple(Value(**v) for v in row.get("value", [])),
                  cases=tuple(Case(**{**c, "given": dict(c["given"])})
                              for c in row.get("case", [])))
        for row in provisions
    )  # fmt: skip
    meta = {k: head[k] for k in ("url", "note", "release") if k in head}
    return Document(slug=slug, name=head["name"], edition=edition, authority=authority,
                    source=head["source"], provisions=built, **meta)  # fmt: skip


def load(path: str | Path) -> Document:
    """A document read from a TOML file, such as a project's own design standard.

    Parameters
    ----------
    path
        The file.

    Returns
    -------
    Document
        The document.

    Raises
    ------
    DataError
        The file is not a document.
    """
    path = Path(path)
    return loads(path.read_text(encoding="utf-8"), path.name)


_PROVISION_DEFAULTS = {f.name: f.default for f in fields(Provision)
                       if f.name not in ("document", "edition", "values", "cases")}  # fmt: skip
_VALUE_DEFAULTS = {f.name: f.default for f in fields(Value)}
_PROVISION_ORDER = ("point", "clause", "page", "kind", "authority", "summary", "applies_when",
                    "exceptions", "except_when", "clause_type", "combine", "n", "check",
                    "coverage", "status", "extracted_by", "validated_by", "note",
                    "source")  # fmt: skip


def _provision_data(p: Provision, authority: str) -> dict:
    out = {}
    for k in _PROVISION_ORDER:
        v = getattr(p, k)
        if k in ("point", "kind", "summary", "source") or (
            v != _PROVISION_DEFAULTS[k] and not (k == "authority" and v == authority)
        ):
            out[k] = v
    if p.values:
        out["value"] = [{k: getattr(v, k) for k in _VALUE_DEFAULTS
                         if k in ("name", "op", "value") or getattr(v, k) != _VALUE_DEFAULTS[k]}
                        for v in p.values]  # fmt: skip
    if p.cases:
        out["case"] = [
            {k: v for k in ("name", "given", "expect", "note") if (v := getattr(c, k)) != ""}
            for c in p.cases
        ]
    return out


def from_dict(data: Mapping[str, object], name: str = "the provisions record") -> Document:
    """A document from its JSON record (``Document.to_dict``), checked as a file is.

    Parameters
    ----------
    data
        The record.
    name
        What to call it in errors.

    Returns
    -------
    Document
        The document.

    Raises
    ------
    DataError
        The record is not a document.
    """
    return _build(dict(data), name)


def _toml(v: object) -> str:
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, dict):
        return "{ " + ", ".join(f"{_key(k)} = {_toml(x)}" for k, x in v.items()) + " }"
    return repr(v)


def _key(k: str) -> str:
    return k if re.fullmatch(r"[A-Za-z0-9_-]+", k) else json.dumps(k, ensure_ascii=False)


def dumps(doc: Document) -> str:
    """A document as TOML text, the form ``loads`` reads: the header, ``[document]``, then
    each ``[[provision]]`` with its ``[[provision.value]]`` and ``[[provision.case]]`` rows.
    Comments are not kept, so write a reviewed document to a new file and compare.

    Parameters
    ----------
    doc
        The document.

    Returns
    -------
    str
        The TOML text.
    """
    data = doc.to_dict()
    lines = [*_TOP, "", "[document]", *_pairs(data["document"])]
    return "\n".join(lines + _rows(data["provision"], "provision")) + "\n"


def dumps_all(docs: Iterable[Document]) -> str:
    """Several documents as the TOML text of one file, the form ``loads_all`` reads: each
    ``[[document]]``, then its ``[[document.provision]]`` rows. Comments are not kept.

    Parameters
    ----------
    docs
        The documents, in the order to write them.

    Returns
    -------
    str
        The TOML text.

    Raises
    ------
    DataError
        There are no documents.
    """
    lines = list(_TOP)
    for doc in docs:
        data = doc.to_dict()
        lines += ["", "[[document]]", *_pairs(data["document"])]
        lines += _rows(data["provision"], "document.provision")
    if len(lines) == len(_TOP):
        raise DataError("There are no documents to write.")
    return "\n".join(lines) + "\n"


_TOP = (f"format = {_toml(FORMAT)}", f"schema = {SCHEMA}")


def _pairs(row: Mapping[str, object]) -> list[str]:
    return [f"{k} = {_toml(v)}" for k, v in row.items() if k not in ("value", "case")]


def _rows(provisions: list[dict], table: str) -> list[str]:
    lines = []
    for row in provisions:
        lines += ["", f"[[{table}]]", *_pairs(row)]
        for kind in ("value", "case"):
            for item in row.get(kind, []):
                lines += ["", f"[[{table}.{kind}]]"]
                lines += [f"{k} = {_toml(v)}" for k, v in item.items()]
    return lines


def load_all(folder: str | Path) -> list[Document]:
    """Every document in a folder of TOML files, or in one file, such as a project's own
    standards. A file holds one document (``dumps``) or several (``dumps_all``); each edition is
    a document, and so is each release when earlier ones are kept.

    Parameters
    ----------
    folder
        The folder, whose ``*.toml`` files are read but not its subfolders', or one file.

    Returns
    -------
    list[Document]
        The documents, by slug, then edition, then release.

    Raises
    ------
    DataError
        The folder isn't there, a file has faults, or the same release of the same edition is
        there twice.
    """
    folder = Path(folder)
    if folder.is_file():
        docs = loads_all(folder.read_text(encoding="utf-8"), folder.name)
        return sorted(docs, key=_release)
    if not folder.is_dir():
        raise DataError(f"There is no folder {folder}.")
    found: dict[tuple[str, str, int], tuple[str, Document]] = {}
    for path in sorted(folder.glob("*.toml")):
        for doc in loads_all(path.read_text(encoding="utf-8"), path.name):
            key = _release(doc)
            if key in found:
                raise DataError(f"{found[key][0]} and {path.name} both hold {doc.id} release "
                                f"{doc.release}; give one of them another release.")  # fmt: skip
            found[key] = (path.name, doc)
    return [found[k][1] for k in sorted(found)]


def _folder():
    return resources.files("ictdesign.data").joinpath("provisions")


@cache
def _data(name: str) -> dict:
    text = _folder().joinpath(name).read_text(encoding="utf-8")
    return _parsed(text, f"provisions/{name}")


@cache
def _read(name: str) -> list[Document]:
    return _build_all(_data(name), f"provisions/{name}")


def _files() -> dict[str, list[str]]:
    """The library's files that hold each document, by its slug. Only their headers are looked
    at, so that asking for one document doesn't build and check the others."""
    out: dict[str, list[str]] = {}
    for name in sorted(p.name for p in _folder().iterdir() if p.name.endswith(".toml")):
        heads = _data(name)["document"]
        slugs = [h["slug"] for h in (heads if isinstance(heads, list) else [heads])]
        for slug in dict.fromkeys(slugs):
            out.setdefault(slug, []).append(name)
    return out


def documents() -> list[str]:
    """The slugs of the library's documents, in ``data/provisions/``.

    Returns
    -------
    list[str]
        The slugs, sorted.
    """
    return sorted(_files())


def editions(slug: str) -> list[str]:
    """The editions of a document whose provisions the library has.

    Parameters
    ----------
    slug
        The document's slug.

    Returns
    -------
    list[str]
        The editions, in the order of their files' names, then within each file.

    Raises
    ------
    DataError
        There is no such document.

    >>> editions("nfpa-70")
    ['2023']
    """
    return [doc.edition for doc in _editions(slug)]


def _editions(slug: str) -> list[Document]:
    files = _files()
    if slug not in files:
        raise DataError(f"No provisions document “{slug}”; there are {', '.join(sorted(files))}.")
    return [doc for name in files[slug] for doc in _read(name) if doc.slug == slug]


def document(slug: str, edition: str = "") -> Document:
    """One of the library's documents, by its slug and edition.

    Parameters
    ----------
    slug
        The document's slug, as its ``[document]`` table in ``data/provisions/`` gives it.
    edition
        The edition, in either case. Without one: the only edition the library has, or the
        one ``data/references.toml`` lists as current.

    Returns
    -------
    Document
        The document.

    Raises
    ------
    DataError
        There is no such document or edition, or there are several editions and none of them
        is the current one, so the call must name one.
    """
    docs = _editions(slug)
    if not edition and len(docs) == 1:
        return docs[0]
    want = edition
    if not want:
        from .references import references

        ref = references().get(slug)
        want = ref.current.edition if ref and ref.current else ""
    for doc in docs:
        if want and doc.edition.lower() == want.lower():
            return doc
    have = ", ".join(d.edition for d in docs)
    if edition:
        raise DataError(f"No edition “{edition}” of {slug}; there are {have}.")
    raise DataError(f"{slug} has provisions for {have}, and none is the current edition; "
                    "name one.")  # fmt: skip


def check(doc: Document) -> list[Problem]:
    """What a reviewer should look at in a document: an ``n_of`` parent without enough
    children (error); a parent that gives its own coverage, which its children decide
    (warning); a discrete point marked covered or partial with no ``check`` named (warning);
    a permission or information row with a check (warning); a check the library doesn't have
    (error, see ``resolves``).

    Parameters
    ----------
    doc
        The document.

    Returns
    -------
    list[Problem]
        The problems, each naming the provision's id in ``refs`` and ``source``.
    """
    out = []
    for p in doc.walk():
        kids = doc.children(p.point)

        def problem(kind: str, message: str, severity: Literal["error", "warning"] = "warning",
                    p: Provision = p) -> Problem:  # fmt: skip
            return Problem(kind, message, (p.id,), severity, p.id)

        if p.combine == "n_of" and not 0 < p.n <= len(kids):
            out.append(problem("combine", f"{p.id} needs {p.n} of its children, but it has "
                               f"{len(kids)}; n is between 1 and the number of children.",
                               "error"))  # fmt: skip
        if kids and p.coverage:
            out.append(problem("coverage", f"{p.id} gives its own coverage; a parent's "
                               "coverage comes from its children, so leave it out."))  # fmt: skip
        if not kids and p.coverage in ("covered", "partial") and not p.check:
            out.append(problem("check", f"{p.id} is {p.coverage} but names no check; name "
                               "the library check that tests it, or manual."))  # fmt: skip
        if p.check and not resolves(p.check):
            out.append(problem("check", f"{p.id} names the check “{p.check}”, which the library "
                               "doesn't have.", "error"))  # fmt: skip
        if p.check and p.severity is None:
            out.append(problem("check", f"{p.id} is {p.kind}, which a design can't fail, but "
                               "names a check."))  # fmt: skip
    return out


OUTCOMES = ("met", "missed", "deviation", "unknown", "not-applicable", "no-outcome")


@dataclass(frozen=True, slots=True)
class Deviation:
    """A provision set aside on purpose: which one (its point or id), why, and who accepted it.
    A requirement set aside is a variance, which the authority having jurisdiction or the owner
    approves; a recommendation set aside is a recorded design choice."""

    provision: str
    reason: str
    accepted_by: str = ""
    note: str = ""


def applies(provision: Provision, context: Mapping[str, object] | None = None) -> bool:
    """Whether a provision applies to a design: its ``applies_when`` condition holds and its
    ``except_when`` condition doesn't, read with the style engine's expressions
    (``draw.expressions``) over the design's ``context``. A provision with no condition always
    applies, and a field the context lacks is ``null``.

    Parameters
    ----------
    provision
        The provision.
    context
        What the design is, by field: ``{"availability_class": 3, "space": "computer-room"}``.

    Returns
    -------
    bool
        True when it applies.
    """
    given = context or {}
    if provision.applies_when.strip() and not _holds(provision.applies_when, given):
        return False
    return not (provision.except_when.strip() and _holds(provision.except_when, given))


def _holds(condition: str, given: Mapping[str, object]) -> bool | None:
    """Whether a condition holds: None when it turns on a field that isn't given."""
    from .draw.expressions import parse, truthy

    got = parse(condition).evaluate(given)
    return None if got is None else truthy(got)


@dataclass(frozen=True, slots=True)
class Judgment:
    """What a provision's own numbers say of one design: the ``outcome`` (one of ``EXPECTS``),
    ``why``, and the quantities behind it that sit exactly ``at_limit``."""

    outcome: str
    why: str = ""
    at_limit: tuple[str, ...] = ()


_SAYS = {">=": "at least", "<=": "at most", ">": "more than", "<": "less than",
         "==": "exactly"}  # fmt: skip


def judge(doc: Document, point: str, given: Mapping[str, object]) -> Judgment:
    """Try one provision on a design described by plain fields: whether it applies, and whether
    each quantity measured meets the number that applies to it.

    Nothing is assumed about a field that isn't given: when the answer turns on one, the outcome
    is ``unknown``, never ``met``. Two rows of the same quantity and comparison that apply at once
    with different limits are ``unknown`` too, since the rows then don't say which one governs.
    The provisions above this one must apply as well; those below it are not looked at.

    Parameters
    ----------
    doc
        The document.
    point
        The provision's point or id.
    given
        The design: the fields the conditions read and the quantities measured, by name.

    Returns
    -------
    Judgment
        The outcome and why.

    Raises
    ------
    DataError
        The document has no such provision.
    """
    p = doc[point]
    parts = p.point.split("/")
    for i in range(1, len(parts) + 1):
        above = doc["/".join(parts[:i])]
        for text, stops in ((above.applies_when, False), (above.except_when, True)):
            if not text.strip():
                continue
            holds = _holds(text, given)
            if holds is None:
                return Judgment("unknown", _lacks([text], given))
            if holds is stops:
                why = "excepted when" if stops else "applies only when"
                return Judgment("not-applicable", f"{why} {text}")
    limits = [v for v in p.values if v.role == "limit"]
    if not limits:
        return Judgment("unknown", "the row fixes no number to compare")
    found = [_judged(name, [v for v in limits if v.name == name], given)
             for name in dict.fromkeys(v.name for v in limits)]  # fmt: skip
    for outcome in ("missed", "unknown", "met"):
        if here := [j for j in found if j.outcome == outcome]:
            return Judgment(outcome, "; ".join(j.why for j in here),
                            tuple(n for j in here for n in j.at_limit))  # fmt: skip
    return Judgment("not-applicable", "no number applies to it")


def _lacks(texts: Iterable[str], given: Mapping[str, object]) -> str:
    """Which fields of some expressions a design doesn't give."""
    from .draw.expressions import parse

    names = sorted({f for t in texts for f in parse(t).fields if given.get(f) is None})
    if not names:
        return "its condition can't be worked out from what is given"
    return f"{' and '.join(names)} {'is' if len(names) == 1 else 'are'} not given"


def _judged(name: str, rows: list[Value], given: Mapping[str, object]) -> Judgment:
    """One quantity against the rows that apply to it."""
    from .precision import close

    holds = [(v, _holds(v.when, given) if v.when.strip() else True) for v in rows]
    here = [v for v, h in holds if h]
    unsure = [v.when for v, h in holds if h is None]
    if not here:
        return Judgment("unknown", _lacks(unsure, given)) if unsure else Judgment("not-applicable")
    got = given.get(name)
    if got is None:
        return Judgment("unknown", f"{name} is not given")
    if isinstance(got, bool) or not isinstance(got, int | float):
        return Judgment("unknown", f"{name} is not a number")
    limits = [(v, v.limit(given)) for v in here]
    if lost := [str(v.value) for v, limit in limits if limit is None]:
        return Judgment("unknown", _lacks(lost, given))
    for op in OPS:
        same = [x for v, x in limits if v.op == op and x is not None]
        if any(not close(x, same[0]) for x in same):
            return Judgment("unknown", f"{len(same)} different limits for {name} apply at once: "
                            f"{', '.join(f'{x:g}' for x in same)}")  # fmt: skip
    missed = [(v, x) for v, x in limits if not v.meets(got, given)]
    at = (name,) if any(x is not None and close(got, x) for _, x in limits) else ()
    must = " and ".join(dict.fromkeys(f"{_SAYS[v.op]} {x:.10g}" for v, x in missed or limits))
    if missed:
        return Judgment("missed", f"{name} is {got:.10g}, and must be {must}", at)
    if unsure:
        return Judgment("unknown", _lacks(unsure, given))
    return Judgment("met", f"{name} is {got:.10g}, and must be {must}", at)


def _combine(p: Provision, outs: list[str]) -> str:
    relevant = [o for o in outs if o not in ("not-applicable", "no-outcome")]
    if not relevant:
        return "no-outcome" if "no-outcome" in outs else "not-applicable"
    need = {"all": len(relevant), "any": 1}.get(p.combine, min(p.n, len(relevant)))
    met, dev, unk = (relevant.count(o) for o in ("met", "deviation", "unknown"))
    if met >= need:
        return "met"
    if met + dev >= need:
        return "deviation"
    return "unknown" if met + dev + unk >= need else "missed"


@dataclass(frozen=True, slots=True)
class Assessment:
    """A design checked against a document: each provision's outcome by point (``met``,
    ``missed``, ``deviation``, ``unknown`` when nothing says, ``not-applicable``, or
    ``no-outcome`` for a permission or information), the results it was given, and the
    deviations recorded."""

    document: Document
    outcomes: dict[str, str]
    results: dict[str, bool | None] = field(default_factory=dict)
    deviations: dict[str, Deviation] = field(default_factory=dict)

    def outcome(self, point: str) -> str:
        """One provision's outcome.

        Parameters
        ----------
        point
            A point or id.

        Returns
        -------
        str
            One of ``OUTCOMES``.
        """
        return self.outcomes[self.document[point].point]

    def assessed(self) -> list[Provision]:
        """The points the design is counted on, in walk order: each discrete point; a parent
        given a result of its own, in place of its children; and a parent that is a choice
        (``any`` or ``n_of``), since an alternative not taken is not a miss. Those that don't
        apply or have no outcome are left out.

        Returns
        -------
        list[Provision]
            The provisions.
        """
        out: list[Provision] = []

        def visit(p: Provision) -> None:
            kids = self.document.children(p.point)
            if p.point in self.results or not kids or p.combine != "all":
                if self.outcomes[p.point] not in ("not-applicable", "no-outcome"):
                    out.append(p)
                return
            for k in kids:
                visit(k)

        for r in self.document.roots():
            visit(r)
        return out

    def count(self, kind: str, outcome: str) -> int:
        """How many assessed points of one kind have one outcome.

        Parameters
        ----------
        kind
            A provision kind.
        outcome
            One of ``OUTCOMES``.

        Returns
        -------
        int
            How many there are.
        """
        return sum(1 for p in self.assessed()
                   if p.kind == kind and self.outcomes[p.point] == outcome)  # fmt: skip

    def problems(self) -> list[Problem]:
        """What the design misses, as ``Problem``s naming each provision's id in ``refs`` and
        ``source``: an error for a requirement, a warning for a recommendation. A missed
        parent that needs all its children is reported through the children it misses; one
        that needs any or some of them is reported itself, as is one given a result of its
        own. Each requirement set aside is reported as a ``variance`` warning.

        Returns
        -------
        list[Problem]
            The problems, in walk order.
        """
        doc, out = self.document, []

        def severity(p: Provision) -> Literal["error", "warning"] | None:
            found = {p.severity} | {severity(c) for c in doc.children(p.point)}
            return "error" if "error" in found else "warning" if "warning" in found else None

        def report(p: Provision) -> None:
            outcome = self.outcomes[p.point]
            kids = [c for c in doc.children(p.point) if self.outcomes[c.point] == "missed"]
            if outcome == "missed":
                if kids and p.combine == "all" and p.point not in self.results:
                    for c in kids:
                        report(c)
                elif (level := severity(p)) is not None:
                    clause = f" ({p.clause})" if p.clause != "pending" else ""
                    out.append(Problem("provision", f"{p.id}{clause} is not met: {p.summary}.",
                                       (p.id,), level, p.id))  # fmt: skip

        for r in doc.roots():
            report(r)
        for p in doc.walk():
            d = self.deviations.get(p.point)
            if d is None or self.outcomes[p.point] != "deviation" or severity(p) != "error":
                continue
            by = f", accepted by {d.accepted_by}" if d.accepted_by else ""
            out.append(Problem("variance", f"{p.id} is a requirement set aside ({d.reason}{by}): "
                               "a variance, which the authority having jurisdiction or the "
                               "owner approves.", (p.id,), "warning", p.id))  # fmt: skip
        return out

    def rows(self) -> list[dict[str, str]]:
        """Every provision with its outcome, in walk order: ``id``, ``depth``, ``kind``,
        ``summary``, ``outcome`` and ``deviation`` (the reason, when one is recorded).

        Returns
        -------
        list[dict[str, str]]
            The rows.
        """
        doc = self.document
        return [{"id": p.id, "depth": str(doc.depth(p)), "kind": p.kind, "summary": p.summary,
                 "outcome": self.outcomes[p.point],
                 "deviation": d.reason if (d := self.deviations.get(p.point)) else ""}
                for p in doc.walk()]  # fmt: skip

    def __str__(self) -> str:
        lines = []
        for kind in ("requirement", "recommendation"):
            total = sum(1 for p in self.assessed() if p.kind == kind)
            if not total:
                continue
            parts = [f"{self.count(kind, 'met')} of {total} met"]
            for o, one, many in (("missed", "missed", "missed"),
                                 ("deviation", "deviation recorded", "deviations recorded"),
                                 ("unknown", "not yet known", "not yet known")):  # fmt: skip
                if n := self.count(kind, o):
                    parts.append(f"{n} {one if n == 1 else many}")
            lines.append(f"{kind}s: " + ", ".join(parts))
        return "\n".join(lines)


def assess(doc: Document, results: Mapping[str, bool | None] | None = None,
           context: Mapping[str, object] | None = None,
           deviations: Iterable[Deviation] = (), *,
           not_applicable: Iterable[str] = ()) -> Assessment:  # fmt: skip
    """Check a design against a document: which provisions it meets, misses or sets aside.

    ``results`` says, by point or id, whether the design meets a provision (``True``), misses
    it (``False``) or is not yet known (``None``); a check's findings or a reviewer's answers.
    A provision applies when its ``applies_when`` holds for ``context``, its parent applies
    and it isn't named in ``not_applicable``. A parent with no result of its own takes its
    outcome from its applicable children through ``combine``: met when enough are met, a
    deviation when the rest are set aside, unknown while some are not known, else missed. A
    provision missed or not known with a ``Deviation`` recorded is a deviation.

    Parameters
    ----------
    doc
        The document.
    results
        Whether the design meets each provision checked, by point or id.
    context
        What the design is, for ``applies_when``.
    deviations
        The provisions set aside on purpose.
    not_applicable
        Points or ids that don't apply to this design, whatever their ``applies_when`` says
        (a completeness test with nothing to test, ``ictdesign.audit``).

    Returns
    -------
    Assessment
        Each provision's outcome.

    Raises
    ------
    DataError
        A result or deviation names a provision the document lacks.

    Examples
    --------
    >>> doc = document("nfpa-70")
    >>> a = assess(doc, {"working-space/depth": True, "working-space/width": True,
    ...                  "working-space/height": False},
    ...            deviations=[Deviation("communications/entrance-length", "no OSP cable")])
    >>> a.outcome("working-space"), a.outcome("communications/entrance-length")
    ('missed', 'deviation')
    """
    given = {doc[k].point: v for k, v in (results or {}).items()}
    set_aside = {doc[d.provision].point: d for d in deviations}
    skip = {doc[k].point for k in not_applicable}
    outcomes: dict[str, str] = {}

    def visit(p: Provision, parent_applies: bool) -> str:
        here = parent_applies and p.point not in skip and applies(p, context)
        kids = [visit(c, here) for c in doc.children(p.point)]
        if not here:
            outcome = "not-applicable"
        elif p.point in given:
            outcome = {True: "met", False: "missed", None: "unknown"}[given[p.point]]
        elif kids:
            outcome = _combine(p, kids)
        else:
            outcome = "unknown" if p.severity else "no-outcome"
        if outcome in ("missed", "unknown") and p.point in set_aside:
            outcome = "deviation"
        outcomes[p.point] = outcome
        return outcome

    for r in doc.roots():
        visit(r, True)
    return Assessment(doc, outcomes, given, set_aside)


# ---------------------------------------------------------------- checks (phase 3)

RULE_PREFIX = "routing.rules:"


def resolves(check_name: str) -> bool:
    """Whether a provision's ``check`` names something in the library: ``manual``; a routing
    rule (``routing.rules:<slug>``, a row of ``data/routing_rules.toml``); a completeness
    test (``audit: count busbar per telecommunications-room >= 1``, ``ictdesign.audit``); a
    duct bank test (``ductbank: spacing_m <= 150``, ``ictdesign.underlay.review``); or a
    module's attribute (``spaces.clearances.working_space``).

    Parameters
    ----------
    check_name
        The ``check`` of a provision.

    Returns
    -------
    bool
        True when the check exists.
    """
    import importlib

    if check_name == "manual":
        return True
    if check_name.startswith("audit:"):  # a completeness test (ictdesign.audit)
        from .audit import AuditError, parse_test

        try:
            parse_test(check_name)
        except AuditError:
            return False
        return True
    if check_name.startswith("ductbank:"):  # a duct bank test (ictdesign.underlay.review)
        from .underlay.review import ReviewError
        from .underlay.review import parse_test as parse_ductbank

        try:
            parse_ductbank(check_name)
        except ReviewError:
            return False
        return True
    if check_name.startswith(RULE_PREFIX):
        from .routing.rules import rule_rows

        return check_name.removeprefix(RULE_PREFIX) in rule_rows()
    module, _, attr = check_name.rpartition(".")
    if not module or not attr:
        return False
    try:
        found = importlib.import_module(f"ictdesign.{module}")
    except ImportError:
        return False
    return hasattr(found, attr)


def provision(provision_id: str) -> Provision:
    """One of the library's provisions by its id, ``<document>:<edition>/<point>``.

    Parameters
    ----------
    provision_id
        The id, such as ``nfpa-70:2023/working-space/depth``.

    Returns
    -------
    Provision
        The provision.

    Raises
    ------
    DataError
        No library document has that edition and point.

    Examples
    --------
    >>> provision("nfpa-70:2023/working-space/depth").clause
    '110.26(A)(1)'
    """
    slug, _, rest = provision_id.partition(":")
    edition, _, point = rest.partition("/")
    held = [doc.id for doc in _editions(slug)]
    if f"{slug}:{edition}" not in held:
        raise DataError(f"No provision “{provision_id}”; the library has {', '.join(held)}.")
    doc = document(slug, edition)
    if point not in doc:
        raise DataError(f"No provision “{provision_id}” in {doc.id}.")
    return doc[point]


def covering(check_name: str) -> list[Provision]:
    """The library's provisions that a check tests, in document and walk order, from the
    edition of each document that ``document(slug)`` gives.

    Parameters
    ----------
    check_name
        A check, as provisions name it (``routing.rules:keepout``).

    Returns
    -------
    list[Provision]
        The provisions whose ``check`` it is.

    Examples
    --------
    >>> [p.clause for p in covering("routing.rules:shared-with-power")]
    ['800.133(A)', '770.133(A)']
    """
    return [p for slug in documents() for p in document(slug).walk() if p.check == check_name]


def results_from_findings(doc: Document, findings: Iterable[object],
                          rules: Iterable[str] | None = None) -> dict[str, bool]:  # fmt: skip
    """What a routed design's rule findings (``routing.rules.Finding``) say about a document's
    provisions, as ``assess`` takes it: each provision checked by a routing rule that was
    applied is missed when the rule found a problem or charged a penalty (a soft rule kept
    only at a cost), and met otherwise, including where a hard rule took an element out of
    the search.

    Parameters
    ----------
    doc
        The document.
    findings
        The findings, from ``Rules.check``, ``Rules.judge`` or a narrative.
    rules
        The rule slugs that were applied; all of ``data/routing_rules.toml`` by default.

    Returns
    -------
    dict[str, bool]
        Met or missed, by point.
    """
    from .routing.rules import rule_rows

    applied = set(rule_rows() if rules is None else rules)
    broken = {f.rule for f in findings  # type: ignore[attr-defined]  # a Finding
              if f.action in ("problem", "penalty")}  # type: ignore[attr-defined]  # fmt: skip
    out = {}
    for p in doc.walk():
        slug = p.check.removeprefix(RULE_PREFIX)
        if p.check.startswith(RULE_PREFIX) and slug in applied:
            out[p.point] = slug not in broken
    return out


# ---------------------------------------------------------------- sheets (phase 4)


def _matches(value: str, wanted: str | Iterable[str] | None) -> bool:
    if wanted is None:
        return True
    return value == wanted if isinstance(wanted, str) else value in set(wanted)


def _filtered(rows: list[dict[str, str]], kind, authority, coverage) -> list:
    return [r for r in rows if _matches(r["kind"], kind)
            and _matches(r["authority"], authority)
            and _matches(r["coverage"], coverage)]  # fmt: skip


def coverage_table(doc: Document, *, kind: str | Iterable[str] | None = None,
                   authority: str | Iterable[str] | None = None,
                   coverage: str | Iterable[str] | None = None, title: str = "",
                   size_mm: float = 2.0) -> "Table":  # fmt: skip
    """The coverage matrix of a document as a schedule (``draw.sheets.Table``): each
    provision's point, clause, kind, summary, check, coverage and status, in walk order, with
    the coverage summary as its notes. ``kind``, ``authority`` and ``coverage`` keep only the
    rows with that value, or one of those values. ``Table.csv`` writes it as CSV.

    Parameters
    ----------
    doc
        The document.
    kind
        Keep only provisions of this kind or kinds.
    authority
        Keep only provisions of this authority or authorities.
    coverage
        Keep only provisions with this coverage or coverages.
    title
        The table's title; ``"<document name>, <edition>: coverage"`` by default.
    size_mm
        The text height.

    Returns
    -------
    Table
        The schedule.

    Examples
    --------
    >>> t = coverage_table(document("tia-569"), coverage="partial")
    >>> [r[0] for r in t.rows]
    ['pathways', 'pathways/firestop']
    >>> t.title.endswith(", E: coverage")
    True
    >>> print(t.csv().splitlines()[0])
    Point,Clause,Kind,Summary,Check,Coverage,Status
    """
    from .draw.sheets import Column, Table

    cols = [Column("Point", 60, key="point"), Column("Clause", 24, key="clause"),
            Column("Kind", 26, key="kind"), Column("Summary", 80, key="summary"),
            Column("Check", 52, key="check"), Column("Coverage", 22, key="coverage"),
            Column("Status", 20, key="status")]  # fmt: skip
    rows = _filtered(doc.coverage_rows(), kind, authority, coverage)
    for r in rows:
        r["point"] = doc[r["id"]].point
    notes = [*str(doc.coverage()).splitlines(),
             "Clauses are cited, never quoted; each summary is a paraphrase. Rows marked "
             "proposed await review against the document."]  # fmt: skip
    return Table.from_records(title or f"{doc.name}, {doc.edition}: coverage", cols, rows,
                              size=size_mm, notes=notes)  # fmt: skip


def assessment_table(a: Assessment, *, title: str = "", size_mm: float = 2.0) -> "Table":
    """An assessment as a schedule (``draw.sheets.Table``): each provision's point, clause,
    kind, summary, outcome and the deviation recorded, in walk order, with the summary of
    outcomes as its notes.

    Parameters
    ----------
    a
        The assessment.
    title
        The table's title; ``"<document name>, <edition>: assessment"`` by default.
    size_mm
        The text height.

    Returns
    -------
    Table
        The schedule.
    """
    from .draw.sheets import Column, Table

    doc = a.document
    cols = [Column("Point", 60, key="point"), Column("Clause", 24, key="clause"),
            Column("Kind", 26, key="kind"), Column("Summary", 80, key="summary"),
            Column("Outcome", 26, key="outcome"),
            Column("Deviation", 60, key="deviation")]  # fmt: skip
    rows = a.rows()
    for r in rows:
        p = doc[r["id"]]
        r["point"], r["clause"] = p.point, p.clause
    return Table.from_records(title or f"{doc.name}, {doc.edition}: assessment", cols, rows,
                              size=size_mm, notes=str(a).splitlines())  # fmt: skip


def coverage_sheets(sheets: "SheetSet", doc: Document, number: str, *, title: str = "",
                    kind: str | Iterable[str] | None = None,
                    authority: str | Iterable[str] | None = None,
                    coverage: str | Iterable[str] | None = None) -> list:  # fmt: skip
    """A document's coverage matrix on as many sheets as it takes: the table split to the
    drawing area's height, one sheet after another from ``number`` (``T-901``, ``T-902``…).

    Parameters
    ----------
    sheets
        The ``draw.sheets.SheetSet`` the sheets go in, for their paper and drawing area.
    doc
        The document.
    number
        The first sheet's number.
    title
        The sheets' title; ``"<document name>: coverage"`` by default.
    kind
        Keep only provisions of this kind or kinds.
    authority
        Keep only provisions of this authority or authorities.
    coverage
        Keep only provisions with this coverage or coverages.

    Returns
    -------
    list[Sheet]
        The sheets.
    """
    from .draw.sheets import Sheet, parse_number, sheet_number

    first = parse_number(number)
    x, y, _w, h = sheets.area
    table = coverage_table(doc, kind=kind, authority=authority, coverage=coverage)
    out = []
    for n, part in enumerate(table.split(h)):
        num = sheet_number(first.discipline, first.type, first.sequence + n,
                           modifier=first.modifier)  # fmt: skip
        out.append(Sheet(num, title or f"{doc.name}: coverage", tables=[(part, x, y)]))
    return out


__all__ = ["AUTHORITIES", "CLAUSE_TYPES", "COMBINES", "COVERAGES", "EXPECTS", "KINDS", "OUTCOMES",
           "RULE_PREFIX", "STATUSES", "Assessment", "Case", "Coverage", "Deviation", "Document",
           "Judgment", "Provision", "applies", "assess", "assessment_table", "check",
           "coverage_sheets", "coverage_table", "covering", "document", "documents", "judge",
           "load", "loads", "provision", "resolves", "results_from_findings"]  # fmt: skip
