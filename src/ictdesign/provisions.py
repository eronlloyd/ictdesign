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
requirement: 1 of 1 covered
recommendation: 0 of 1 covered, 1 not covered

``check(doc)`` reports what a reviewer should look at as ``Problem``s, and ``coverage_rows``
gives the coverage matrix as table rows. When a design is checked against a provision, a
failed requirement is an error and a missed recommendation a warning (``Provision.severity``),
each naming the provision's ``id`` in its ``source``.
"""

import tomllib
from collections import Counter
from dataclasses import dataclass, field
from functools import cache
from importlib import resources
from pathlib import Path
from typing import Literal

from .data import DataError
from .problems import Problem

KINDS = ("requirement", "recommendation", "permission", "information")
AUTHORITIES = ("code", "standard", "owner", "practice")
COMBINES = ("all", "any", "n_of")
COVERAGES = ("covered", "partial", "not-covered", "out-of-scope")
STATUSES = ("proposed", "approved", "validated")
VERBS = {"requirement": "shall", "recommendation": "should", "permission": "may",
         "information": ""}  # fmt: skip
SEVERITIES: dict[str, Literal["error", "warning"]] = {"requirement": "error",
                                                      "recommendation": "warning"}  # fmt: skip

_DOCUMENT_KEYS = {"slug", "name", "edition", "authority", "source", "url", "note"}
_PROVISION_KEYS = {"point", "clause", "kind", "summary", "source", "authority",
                   "applies_when", "combine", "n", "check", "coverage", "status",
                   "validated_by", "note"}  # fmt: skip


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
        return VERBS[self.kind]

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
            lines.append(f"{kind}: " + ", ".join(parts))
        return "\n".join(lines)


@dataclass(frozen=True, slots=True)
class Document:
    """One edition of one code, standard or design standard, and its provisions in file
    order."""

    slug: str
    name: str
    edition: str
    authority: str
    source: str
    provisions: tuple[Provision, ...] = ()
    url: str = ""
    note: str = ""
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


def _choice(where: str, key: str, value: object, allowed: tuple[str, ...]) -> list[str]:
    if value in allowed:
        return []
    return [f"{where}: {key} is one of {', '.join(allowed)}, not “{value}”."]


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
    try:
        data = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise DataError(f"{name} is not TOML: {e}.") from None
    faults: list[str] = []
    head = data.get("document")
    if not isinstance(head, dict):
        raise DataError(f"{name} has no [document] table.")
    faults += [f"[document]: unknown key “{k}”." for k in sorted(set(head) - _DOCUMENT_KEYS)]
    faults += [f"[document] has no {k}." for k in ("slug", "name", "edition", "source")
               if not str(head.get(k, "")).strip()]  # fmt: skip
    authority = head.get("authority", "standard")
    faults += _choice("[document]", "authority", authority, AUTHORITIES)
    extra = sorted(set(data) - {"document", "provision"})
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
        Provision(document=slug, edition=edition, **{"authority": authority, **row})
        for row in provisions
    )
    meta = {k: head[k] for k in ("url", "note") if k in head}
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


def _folder():
    return resources.files("ictdesign.data").joinpath("provisions")


def documents() -> list[str]:
    """The slugs of the library's documents, in ``data/provisions/``.

    Returns
    -------
    list[str]
        The slugs, sorted.
    """
    return sorted(p.name.removesuffix(".toml") for p in _folder().iterdir()
                  if p.name.endswith(".toml"))  # fmt: skip


@cache
def document(slug: str) -> Document:
    """One of the library's documents, by its file name in ``data/provisions/``.

    Parameters
    ----------
    slug
        The file name without ``.toml``.

    Returns
    -------
    Document
        The document.

    Raises
    ------
    DataError
        There is no such document.
    """
    if slug not in documents():
        raise DataError(f"No provisions document “{slug}”; there are {', '.join(documents())}.")
    text = _folder().joinpath(f"{slug}.toml").read_text(encoding="utf-8")
    return loads(text, f"provisions/{slug}.toml")


def check(doc: Document) -> list[Problem]:
    """What a reviewer should look at in a document: an ``n_of`` parent without enough
    children (error); a parent that gives its own coverage, which its children decide
    (warning); a discrete point marked covered or partial with no ``check`` named (warning);
    a permission or information row with a check (warning).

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
        if p.check and p.severity is None:
            out.append(problem("check", f"{p.id} is {p.kind}, which a design can't fail, but "
                               "names a check."))  # fmt: skip
    return out


__all__ = ["AUTHORITIES", "COMBINES", "COVERAGES", "KINDS", "STATUSES", "Coverage", "Document",
           "Provision", "check", "document", "documents", "load", "loads"]  # fmt: skip
