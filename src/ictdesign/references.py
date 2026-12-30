"""Editions of the codes and standards a design is held to, and the pins that say which one
(#298, #639).

A standard's values change from one edition to the next, and a design is often held to an
older one: the code its authority having jurisdiction adopted, or the edition its owner's
contract names. Three things keep that straight:

- **The list of editions**, ``data/references.toml``: which editions of each document exist,
  which is current and when each was published. Facts about the documents only, nothing they
  say. ``references()`` reads it; a team's own list loads with ``load`` or ``loads``.
- **One provisions file per edition** (``ictdesign.provisions``), so a new edition never
  changes the rows of the one before. ``release`` numbers each issue of an edition's rows.
- **A design's basis**: one ``Basis`` per document, which names the edition, the release of the
  rows the design was checked against, their fingerprint, and why that edition.

>>> nec = references()["nfpa-70"]
>>> nec.current.edition, [e.edition for e in nec.editions]
('2026', ['2026', '2023'])

**Pinning.** ``pin`` writes the current edition down as a pin, so a design keeps it when a newer
one comes out. Name an edition to stay on it, and say why:

>>> pin("osha-1910-303").edition
'2007'
>>> b = pin("nfpa-70", "2023", reason="The edition the state has adopted")
>>> b.reference, b.edition, b.release, b.fingerprint[:7]
('nfpa-70', '2023', 0, 'sha256:')

``design.add_basis`` puts a pin in a design, and ``pinned`` gives the documents it names, for
``provisions.assess`` and ``Document.limit`` to read:

>>> [d.id for d in pinned([b])]
['nfpa-70:2023']

**Checking the pins.** ``check`` says what to look at: an edition that has been superseded with
no reason given for staying on it, rows that changed since the design was pinned, a newer
release of them:

>>> for p in check([pin("nfpa-70", "2023")]):
...     print(p.message)
nfpa-70:2023 has been superseded by 2026; pin that, or say why the design stays (reason).
>>> check([b])
[]

A project's own documents, or an edition that must stay off a shared machine, live in a folder
of provisions files: pass ``provisions.load_all(folder)`` as ``documents``.
"""

import re
import tomllib
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import date
from functools import cache
from importlib import resources
from pathlib import Path

from ._reading import toml
from .data import DataError
from .problems import Problem
from .provisions import Document, documents, editions
from .provisions import document as _library_document

__all__ = ["ACCESS", "STATUSES", "Basis", "Edition", "Reference", "ReferenceList", "check", "load",
           "loads", "pin", "pinned", "references"]  # fmt: skip

STATUSES = ("announced", "current", "superseded", "withdrawn")
ACCESS = ("open", "licensed", "restricted")
_REFERENCE_KEYS = {"slug", "title", "publisher", "access", "url", "last_checked", "review_by",
                   "source", "note", "edition"}  # fmt: skip
_EDITION_KEYS = {"edition", "status", "published", "source", "note"}


@dataclass(frozen=True, slots=True)
class Edition:
    """One edition of a document: whether it is ``announced`` (in ballot or preparation),
    ``current``, ``superseded`` or ``withdrawn``, and when it was ``published`` (``YYYY``,
    ``YYYY-MM`` or ``YYYY-MM-DD``; empty when not known)."""

    edition: str
    status: str
    source: str
    published: str = ""
    note: str = ""


@dataclass(frozen=True, slots=True)
class Reference:
    """A document and its editions, in file order. ``access`` says who may read the document:
    ``open`` to all, ``licensed`` (anyone with a licensed copy) or ``restricted`` (its terms
    keep it out of AI tools, so only people read it). ``last_checked`` is when someone last
    looked for a new edition and ``review_by`` when to look again."""

    slug: str
    title: str
    publisher: str
    access: str
    source: str
    editions: tuple[Edition, ...] = ()
    url: str = ""
    last_checked: str = ""
    review_by: str = ""
    note: str = ""

    @property
    def current(self) -> Edition | None:
        """The current edition, or None when the document has been withdrawn."""
        return next((e for e in self.editions if e.status == "current"), None)

    def get(self, edition: str) -> Edition | None:
        """An edition by its name, in either case, or None.

        Parameters
        ----------
        edition
            The edition (``2023``, ``E``).

        Returns
        -------
        Edition | None
            The edition, or None when it isn't listed.
        """
        return next((e for e in self.editions if e.edition.lower() == edition.lower()), None)


@dataclass(frozen=True, slots=True)
class ReferenceList(Mapping[str, Reference]):
    """A list of references by slug, in file order."""

    rows: tuple[Reference, ...]
    _by_slug: dict[str, Reference] = field(init=False, repr=False, compare=False)

    def __post_init__(self):
        object.__setattr__(self, "_by_slug", {r.slug: r for r in self.rows})

    def __getitem__(self, slug: str) -> Reference:
        return self._by_slug[slug]

    def __iter__(self):
        return iter(self._by_slug)

    def __len__(self) -> int:
        return len(self.rows)

    def due(self, on: date) -> list[Reference]:
        """The references whose ``review_by`` has come: look for a new edition of each.

        Parameters
        ----------
        on
            The day to count from.

        Returns
        -------
        list[Reference]
            The references, in file order.
        """
        return [r for r in self.rows if r.review_by and date.fromisoformat(r.review_by) <= on]


@dataclass(frozen=True, slots=True)
class Basis:
    """A design's pin to one edition of one document: the ``reference``'s slug, the
    ``edition``, the ``release`` of its provisions the design was checked against (0 for rows
    not issued yet, or none), their ``fingerprint``, and the ``reason`` for that edition (the
    edition the authority having jurisdiction adopted, or the owner's contract names)."""

    reference: str
    edition: str
    release: int = 0
    fingerprint: str = ""
    reason: str = ""

    @property
    def id(self) -> str:
        """The document's key, as its provisions have it: ``<reference>:<edition>``."""
        return f"{self.reference}:{self.edition.lower()}"


# --- the list ----------------------------------------------------------------------------------


def _dated(text: object, *, whole: bool = False) -> bool:
    """Whether a value is a date: ``YYYY-MM-DD``, or unless ``whole`` its year or month."""
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}(-\d\d(-\d\d)?)?", text):
        return False
    if whole and len(text) != 10:
        return False
    try:
        date.fromisoformat(text + "-01-01"[len(text) - 4 :])
    except ValueError:
        return False
    return True


def _faults(where: str, row: dict, keys: set[str], needs: tuple[str, ...]) -> list[str]:
    out = [f"{where}: unknown key “{k}”." for k in sorted(set(row) - keys)]
    out += [f"{where} has no {k}." for k in needs if not str(row.get(k, "")).strip()]
    out += [f"{where}: {k} is text, not {v!r}." for k, v in row.items()
            if k in keys and k != "edition" and not isinstance(v, str)]  # fmt: skip
    return out


def _edition_faults(where: str, rows: object) -> list[str]:
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        return [f"{where} has no [[reference.edition]] rows."]
    out: list[str] = []
    seen: set[str] = set()
    for i, row in enumerate(rows, 1):
        name = row.get("edition", "")
        at = f"{where} edition {name or i}"
        out += _faults(at, row, _EDITION_KEYS, ("edition", "status", "source"))
        if not isinstance(name, str):
            out.append(f'{at}: edition is text, as "{name}".')
        if row.get("status") not in STATUSES:
            out.append(f"{at}: status is one of {', '.join(STATUSES)}, not “{row.get('status')}”.")
        if "published" in row and not _dated(row["published"]):
            out.append(f"{at}: published is YYYY, YYYY-MM or YYYY-MM-DD.")
        if str(name).lower() in seen:
            out.append(f"{at} is given twice.")
        seen.add(str(name).lower())
    if sum(r.get("status") == "current" for r in rows) > 1:
        out.append(f"{where} has more than one current edition.")
    return out


def loads(text: str, name: str = "the references file") -> ReferenceList:
    """A list of references read from TOML text: ``[[reference]]`` rows, each with its
    ``[[reference.edition]]`` rows.

    Parameters
    ----------
    text
        The TOML text.
    name
        What to call the file in errors.

    Returns
    -------
    ReferenceList
        The references.

    Raises
    ------
    DataError
        The text is not a list of references: every fault is listed at once.
    """
    try:
        data = toml(text)
    except tomllib.TOMLDecodeError as e:
        raise DataError(f"{name} is not TOML: {e}.") from None
    rows = data.get("reference")
    if not isinstance(rows, list) or not rows or not all(isinstance(r, dict) for r in rows):
        raise DataError(f"{name} has no [[reference]] rows.")
    faults = [f"{name}: unknown table “{k}”." for k in sorted(set(data) - {"reference"})]
    seen: set[str] = set()
    for i, row in enumerate(rows, 1):
        where = f"[[reference]] {row.get('slug') or i}"
        faults += _faults(where, row, _REFERENCE_KEYS,
                          ("slug", "title", "publisher", "access", "source"))  # fmt: skip
        if row.get("access") not in ACCESS:
            faults.append(f"{where}: access is one of {', '.join(ACCESS)}, not "
                          f"“{row.get('access')}”.")  # fmt: skip
        faults += [f"{where}: {k} is a day, YYYY-MM-DD." for k in ("last_checked", "review_by")
                   if k in row and not _dated(row[k], whole=True)]  # fmt: skip
        if str(row.get("slug")) in seen:
            faults.append(f"{where} is given twice.")
        seen.add(str(row.get("slug")))
        faults += _edition_faults(where, row.get("edition"))
    if faults:
        raise DataError(f"{name} can't be read:\n" + "\n".join(f"- {f}" for f in faults))
    return ReferenceList(tuple(
        Reference(**{k: v for k, v in row.items() if k != "edition"},
                  editions=tuple(Edition(**e) for e in row["edition"]))
        for row in rows
    ))  # fmt: skip


def load(path: str | Path) -> ReferenceList:
    """A list of references read from a TOML file, such as a team's own.

    Parameters
    ----------
    path
        The file.

    Returns
    -------
    ReferenceList
        The references.

    Raises
    ------
    DataError
        The file is not a list of references.
    """
    path = Path(path)
    return loads(path.read_text(encoding="utf-8"), path.name)


@cache
def references() -> ReferenceList:
    """The library's list, ``data/references.toml``.

    Returns
    -------
    ReferenceList
        The references by slug.
    """
    file = resources.files("ictdesign.data").joinpath("references.toml")
    return loads(file.read_text(encoding="utf-8"), "references.toml")


# --- pins --------------------------------------------------------------------------------------


def _library() -> list[Document]:
    return [_library_document(slug, e) for slug in documents() for e in editions(slug)]


def _held(slug: str, edition: str, docs: Iterable[Document]) -> list[Document]:
    """The documents of one edition, newest release last."""
    return sorted((d for d in docs if d.slug == slug and d.edition.lower() == edition.lower()),
                  key=lambda d: d.release)  # fmt: skip


def pin(reference: str, edition: str = "", *, reason: str = "",
        documents: Iterable[Document] | None = None,
        editions: Mapping[str, Reference] | None = None) -> Basis:  # fmt: skip
    """A pin to one edition of a document and the newest release of its provisions.

    Parameters
    ----------
    reference
        The document's slug.
    edition
        The edition; the current one by default.
    reason
        Why that edition.
    documents
        The provisions to pin to (``provisions.load_all``); the library's by default.
    editions
        The list of editions; ``references()`` by default.

    Returns
    -------
    Basis
        The pin. When there are no provisions for the edition it has release 0 and no
        fingerprint: it names the edition only.

    Raises
    ------
    DataError
        No edition was given and the list has no current one, or neither the list nor the
        documents know the edition.
    """
    docs = _library() if documents is None else list(documents)
    ref = (references() if editions is None else editions).get(reference)
    if not edition:
        if ref is None or ref.current is None:
            raise DataError(f"No current edition of “{reference}” is listed; name the edition.")
        edition = ref.current.edition
    held = _held(reference, edition, docs)
    listed = ref.get(edition) if ref else None
    if listed is None and not held:
        known = ", ".join(e.edition for e in ref.editions) if ref else "none"
        raise DataError(f"No edition “{edition}” of “{reference}”; those listed: {known}.")
    name = listed.edition if listed else held[-1].edition
    if not held:
        return Basis(reference, name, reason=reason)
    return Basis(reference, name, held[-1].release, held[-1].fingerprint, reason)


def pinned(basis: Iterable[Basis], documents: Iterable[Document] | None = None) -> list[Document]:
    """The documents a design's pins name, each at its pinned edition and release.

    Parameters
    ----------
    basis
        The pins.
    documents
        The provisions to look in (``provisions.load_all``); the library's by default.

    Returns
    -------
    list[Document]
        One document per pin, in order.

    Raises
    ------
    DataError
        A pinned release isn't there, or its rows are not the ones pinned.
    """
    docs = _library() if documents is None else list(documents)
    out = []
    for b in basis:
        doc = next((d for d in _held(b.reference, b.edition, docs) if d.release == b.release), None)
        if doc is None:
            raise DataError(f"There are no provisions for {b.id} release {b.release}.")
        if b.fingerprint and doc.fingerprint != b.fingerprint:
            raise DataError(f"The provisions of {b.id} release {b.release} are not the ones "
                            "pinned: they have changed since.")  # fmt: skip
        out.append(doc)
    return out


def check(basis: Iterable[Basis], documents: Iterable[Document] | None = None,
          editions: Mapping[str, Reference] | None = None) -> list[Problem]:  # fmt: skip
    """What to look at in a design's pins.

    Parameters
    ----------
    basis
        The pins.
    documents
        The provisions the design is checked with (``provisions.load_all``); the library's by
        default. With your own, a pin that none of them serves is reported too.
    editions
        The list of editions; ``references()`` by default.

    Returns
    -------
    list[Problem]
        Errors: a release that isn't there, or whose rows changed since it was pinned.
        Warnings: a document pinned twice; an edition not listed, not published yet, or
        superseded or withdrawn with no ``reason`` to stay on it; provisions for other
        editions only; a newer release. Each names the pin's place (``basis[0]``) in ``refs``
        and the document in ``source``.
    """
    own = documents is not None
    docs = _library() if documents is None else list(documents)
    known = references() if editions is None else editions
    out: list[Problem] = []
    seen: set[str] = set()
    for i, b in enumerate(basis):
        found = _edition_status(b, known.get(b.reference), docs)
        if b.reference in seen:
            found.append(("twice", f"{b.reference} is pinned more than once; keep one edition.",
                          "warning"))  # fmt: skip
        seen.add(b.reference)
        found += _rows_status(b, docs, own)
        out += [Problem(kind, message, (f"basis[{i}]",), severity, b.id)
                for kind, message, severity in found]  # fmt: skip
    return out


def _edition_status(b: Basis, ref: Reference | None, docs: list[Document]) -> list[tuple]:
    if ref is None:
        if any(d.slug == b.reference for d in docs):
            return []  # a project's own standard, which no list needs to hold
        return [("edition", f"{b.reference} is not in the list of references.", "warning")]
    listed = ref.get(b.edition)
    if listed is None:
        return [("edition", f"{b.id} is not a listed edition; those listed: "
                 f"{', '.join(e.edition for e in ref.editions)}.", "warning")]  # fmt: skip
    if listed.status == "announced":
        return [("announced", f"{b.id} is announced, not published.", "warning")]
    if listed.status == "current" or b.reason.strip():
        return []
    if listed.status == "superseded" and ref.current:
        return [("superseded", f"{b.id} has been superseded by {ref.current.edition}; pin that, "
                 "or say why the design stays (reason).", "warning")]  # fmt: skip
    return [(listed.status, f"{b.id} has been {listed.status}; say why the design stays on it "
             "(reason).", "warning")]  # fmt: skip


def _rows_status(b: Basis, docs: list[Document], own: bool) -> list[tuple]:
    held = _held(b.reference, b.edition, docs)
    if not held:
        others = sorted({d.edition for d in docs if d.slug == b.reference})
        if others:
            return [("provisions", f"There are no provisions for {b.id}, only for "
                     f"{', '.join(others)}, so no check reads the edition pinned.",
                     "warning")]  # fmt: skip
        if own:
            return [("provisions", f"There are no provisions for {b.id}.", "warning")]
        return []
    if not b.release and not b.fingerprint:
        return [("unpinned", f"{b.id} names no release of its provisions; pin it again to "
                 "record the rows used.", "warning")]  # fmt: skip
    doc = next((d for d in held if d.release == b.release), None)
    if doc is None:
        return [("release", f"{b.id} release {b.release} isn't there; the newest is release "
                 f"{held[-1].release}.", "error")]  # fmt: skip
    if b.fingerprint and doc.fingerprint != b.fingerprint:
        return [("changed", f"The rows of {b.id} release {b.release} have changed since the "
                 "design was pinned to them.", "error")]  # fmt: skip
    if held[-1].release > b.release:
        return [("release", f"{b.id} has a newer release, {held[-1].release}; the design is "
                 f"pinned to {b.release}.", "warning")]  # fmt: skip
    return []
