"""Design conventions: the rules a reviewer gave while designs were refined, kept where an agent
or a person meets them, with what enforces each and how a project can change it.

A convention is a row of ``data/conventions.toml``: its rule in one sentence, its ``basis``
(``"standard"`` when a code or standard backs it, ``"convention"`` when it is a practice the
project chose), the ``kinds`` of ``Problem`` its checks raise, the designs it ``applies_to`` and
its ``exceptions``, and ``enforced_by``: the checks and tests that keep it. Every convention is
enforced by something that exists; the tests fail otherwise. The
[design conventions](../topics/conventions.md) page lists them all.

Conventions are defaults a project can change on the record, never walls. ``apply`` takes the
problems a check found and a ``Profile`` (a named ruleset: each convention as an error, a
warning or off) and ``Override``s (one rule waived for a design or a part of it, each with its
reason), and returns what is left with what was waived and why:

>>> from ictdesign.conventions import Override, apply, convention
>>> from ictdesign.problems import Problem
>>> convention("waterfall-front").basis
'convention'
>>> found = [Problem("waterfall-front", "R1: the waterfall's lip is 60 mm off.", ("R1",),
...                  "warning"),
...          Problem("fitting-overlap", "T2 is 300 mm long.", ("T2",), "warning")]
>>> r = apply(found, profile="strict",
...           overrides=[Override("swept-fittings", "Existing tray, kept as built.", ("T2",))])
>>> [(p.kind, p.severity) for p in r.problems]
[('waterfall-front', 'error')]
>>> print(r.waived[0])
swept-fittings waived for T2: Existing tray, kept as built.

Provisional: the registry, its fields and ``apply`` may change or go before 1.0, without the
usual deprecation period.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, replace
from functools import cache
from typing import Literal

from . import data
from .errors import ICTDesignError
from .problems import Problem, Severity

__all__ = [
    "AREAS", "BASES", "LEVELS",
    "Convention", "ConventionError", "convention", "conventions", "rules",
    "Profile", "profile", "profiles",
    "Override", "Waived", "Applied", "apply",
    "Term", "glossary",
]  # fmt: skip

AREAS = ("drawings", "spaces", "pathways", "routing", "outside-plant", "cabling", "security",
         "terms")  # fmt: skip
BASES = ("standard", "convention")
LEVELS = ("error", "warning", "off")
Level = Literal["error", "warning", "off"]


class ConventionError(ICTDesignError, ValueError):
    """An unknown convention or profile, or an override without a reason."""


@dataclass(frozen=True, slots=True)
class Convention:
    """One design rule: its ``slug``, ``area`` and ``rule``, its ``basis`` (``"standard"`` or
    ``"convention"``), the ``severity`` it reports at by default, the Problem ``kinds`` its
    checks raise, the designs it ``applies_to`` (empty: all) and its ``exceptions``, what
    enforces it (``enforced_by``: function paths and ``tests/...::test`` ids), the ``data`` files
    that hold its values, when it was ``captured``, and its ``source``."""

    slug: str
    area: str
    rule: str
    basis: str
    severity: str
    kinds: tuple[str, ...]
    applies_to: tuple[str, ...]
    exceptions: str
    enforced_by: tuple[str, ...]
    data: tuple[str, ...]
    captured: str
    source: str

    def applies(self, context: str = "") -> bool:
        """Whether the convention is for a design of this kind.

        Parameters
        ----------
        context
            The kind of design (``"data-hall"``, ``"outside-plant"``); empty matches every
            convention.

        Returns
        -------
        bool
            True when ``context`` is empty, the convention is for every design, or it names
            ``context``.

        Examples
        --------
        >>> convention("waterfall-front").applies("outside-plant")
        False
        >>> convention("swept-fittings").applies("outside-plant")
        True
        """
        return not context or not self.applies_to or context in self.applies_to

    def checks(self) -> tuple[str, ...]:
        """The functions that enforce it, as dotted paths."""
        return tuple(e for e in self.enforced_by if not e.startswith("tests/"))

    def tests(self) -> tuple[str, ...]:
        """The tests that enforce it, as ``tests/file.py::name`` ids."""
        return tuple(e for e in self.enforced_by if e.startswith("tests/"))


@cache
def _conventions() -> dict[str, Convention]:
    out = {}
    for r in data.rows("conventions", "convention"):
        c = Convention(r["slug"], r["area"], r["rule"], r["basis"], r["severity"],
                       tuple(r.get("kinds", ())), tuple(r.get("applies_to", ())),
                       r.get("exceptions", ""), tuple(r["enforced_by"]), tuple(r.get("data", ())),
                       r["captured"], r["source"])  # fmt: skip
        if c.area not in AREAS or c.basis not in BASES or c.severity not in LEVELS[:2]:
            raise data.DataError(f"conventions.toml: {c.slug} has an unknown area, basis or "
                                 "severity.")  # fmt: skip
        out[c.slug] = c
    return out


def conventions(area: str = "") -> tuple[Convention, ...]:
    """Every convention, or those of one area, in file order.

    Parameters
    ----------
    area
        One of ``AREAS``; empty for all.

    Returns
    -------
    tuple[Convention, ...]
        The conventions.

    Raises
    ------
    ConventionError
        If ``area`` is not one of ``AREAS``.

    Examples
    --------
    >>> [c.slug for c in conventions("routing")]
    ['no-square-turns', 'deterministic-routes', 'rules-name-validation', 'tray-dressing']
    """
    if area and area not in AREAS:
        raise ConventionError(f"Unknown area {area!r}; one of {', '.join(AREAS)}.")
    return tuple(c for c in _conventions().values() if not area or c.area == area)


def convention(slug: str) -> Convention:
    """A convention by its slug.

    Parameters
    ----------
    slug
        The convention's slug.

    Returns
    -------
    Convention
        The convention.

    Raises
    ------
    ConventionError
        If there is none of that slug.
    """
    try:
        return _conventions()[slug]
    except KeyError:
        raise ConventionError(f"Unknown convention {slug!r}; see conventions().") from None


def _for_kind(kind: str) -> Convention | None:
    return next((c for c in _conventions().values() if kind in c.kinds), None)


@dataclass(frozen=True, slots=True)
class Profile:
    """A named ruleset: its ``slug`` and ``label``, the level of every ``"convention"``-basis
    rule (``conventions``: ``"error"``, ``"warning"``, ``"off"``, or empty to keep each check's
    own), the ``levels`` of single rules by slug, the kind of design it checks (``context``)
    and its ``source``."""

    slug: str
    label: str
    conventions: str = ""
    levels: tuple[tuple[str, str], ...] = ()
    context: str = ""
    source: str = ""

    def level(self, c: Convention) -> str:
        """The level the profile gives a convention: ``"error"``, ``"warning"``, ``"off"``, or
        empty to keep what the check reported.

        Parameters
        ----------
        c
            The convention.

        Returns
        -------
        str
            The level.

        Examples
        --------
        >>> profile("standards-only").level(convention("swept-fittings"))
        'off'
        >>> profile("standards-only").level(convention("no-square-turns"))
        ''
        """
        named = dict(self.levels)
        if c.slug in named:
            return named[c.slug]
        return self.conventions if c.basis == "convention" else ""


@cache
def _profiles() -> dict[str, Profile]:
    out = {}
    for r in data.rows("conventions", "profile"):
        p = Profile(r["slug"], r["label"], r.get("conventions", ""),
                    tuple(sorted(r.get("levels", {}).items())), r.get("context", ""),
                    r["source"])  # fmt: skip
        out[p.slug] = p
    return out


def profiles() -> tuple[Profile, ...]:
    """The profiles of ``data/conventions.toml``, in file order.

    Returns
    -------
    tuple[Profile, ...]
        The profiles.

    Examples
    --------
    >>> [p.slug for p in profiles()]
    ['default', 'advisory', 'strict', 'standards-only']
    """
    return tuple(_profiles().values())


def profile(slug: str) -> Profile:
    """A profile by its slug.

    Parameters
    ----------
    slug
        The profile's slug.

    Returns
    -------
    Profile
        The profile.

    Raises
    ------
    ConventionError
        If there is none of that slug.
    """
    try:
        return _profiles()[slug]
    except KeyError:
        raise ConventionError(f"Unknown profile {slug!r}; one of "
                              f"{', '.join(_profiles())}.") from None  # fmt: skip


_profile = profile  # apply() takes a parameter of that name


@dataclass(frozen=True, slots=True)
class Override:
    """One convention waived for a design: the convention's ``slug``, the ``reason`` (required,
    and printed with the report) and the ``refs`` it covers (empty: the whole design)."""

    slug: str
    reason: str
    refs: tuple[int | str, ...] = ()

    def __post_init__(self) -> None:
        convention(self.slug)
        if not self.reason.strip():
            raise ConventionError(f"An override of {self.slug} needs a reason.")

    def covers(self, p: Problem) -> bool:
        """Whether the override waives this problem: it names the problem's convention and
        covers its refs."""
        c = _for_kind(p.kind)
        if c is None or c.slug != self.slug:
            return False
        return not self.refs or bool(set(p.refs) & set(self.refs))


@dataclass(frozen=True, slots=True)
class Waived:
    """A problem an override waived, with the override."""

    problem: Problem
    override: Override

    def __str__(self) -> str:
        refs = ", ".join(map(str, self.problem.refs)) or "the design"
        return f"{self.override.slug} waived for {refs}: {self.override.reason}"


@dataclass(frozen=True, slots=True)
class Applied:
    """What ``apply`` left: the ``problems`` to act on, the ones ``waived`` by an override,
    and the convention slugs the profile turned ``off`` or that do not apply."""

    problems: tuple[Problem, ...]
    waived: tuple[Waived, ...]
    off: tuple[str, ...]

    def report(self) -> list[str]:
        """The problems, then every waiver with its reason, as lines.

        Returns
        -------
        list[str]
            One line each.
        """
        return [str(p) for p in self.problems] + [f"waived: {w}" for w in self.waived]


def apply(problems: Iterable[Problem], *, profile: str | Profile = "default",
          overrides: Sequence[Override] = (), context: str = "") -> Applied:  # fmt: skip
    """The problems a design still has under a profile and its overrides.

    A problem whose kind belongs to a convention takes the level the profile gives it; one the
    profile turns off, or whose convention doesn't apply to ``context``, is dropped; one an
    override covers is moved to ``waived`` with the override's reason. A problem of no
    convention passes as it is. Each kept problem's ``source`` names its convention.

    Parameters
    ----------
    problems
        What a check found.
    profile
        A ``Profile`` or a profile's slug.
    overrides
        Conventions waived for this design, each with its reason.
    context
        The kind of design; the profile's own when empty.

    Returns
    -------
    Applied
        The problems left, the waivers and the conventions turned off.

    Raises
    ------
    ConventionError
        If the profile is unknown.

    Examples
    --------
    >>> from ictdesign.problems import Problem
    >>> p = Problem("waterfall-front", "R1's waterfall is off the face.", ("R1",), "warning")
    >>> apply([p], context="outside-plant").off
    ('waterfall-front',)
    """
    prof = _profile(profile) if isinstance(profile, str) else profile
    context = context or prof.context
    kept: list[Problem] = []
    waived: list[Waived] = []
    off: list[str] = []
    for p in problems:
        c = _for_kind(p.kind)
        if c is None:
            kept.append(p)
            continue
        level = prof.level(c)
        if level == "off" or not c.applies(context):
            if c.slug not in off:
                off.append(c.slug)
            continue
        cover = next((o for o in overrides if o.covers(p)), None)
        if cover is not None:
            waived.append(Waived(p, cover))
            continue
        source = p.source if c.slug in p.source else "; ".join(
            s for s in (p.source, f"convention {c.slug}") if s)  # fmt: skip
        severity: Severity = "error" if level == "error" else (
            "warning" if level == "warning" else p.severity)  # fmt: skip
        kept.append(replace(p, severity=severity, source=source))
    return Applied(tuple(kept), tuple(waived), tuple(off))


@dataclass(frozen=True, slots=True)
class Term:
    """A word ictdesign uses in one sense only: its ``slug`` and ``term``, what it ``means``,
    what it is ``not``, the wordings to ``avoid`` (regular expressions), what to say
    ``instead``, its ``basis`` and ``source``."""

    slug: str
    term: str
    means: str
    not_: str
    avoid: tuple[str, ...]
    instead: str
    basis: str
    source: str


@cache
def glossary() -> tuple[Term, ...]:
    """The terms of ``data/glossary.toml``, in file order.

    Returns
    -------
    tuple[Term, ...]
        The terms.

    Examples
    --------
    >>> [t for t in glossary() if t.slug == "switch-tier"][0].means
    'A layer of switches in a network fabric (leaf, spine, core), each with its own links.'
    """
    return tuple(Term(r["slug"], r["term"], r["means"], r.get("not", ""), tuple(r.get("avoid", ())),
                      r.get("instead", ""), r["basis"], r["source"])
                 for r in data.rows("glossary", "term"))  # fmt: skip


def rules() -> dict:
    """Every convention and profile as plain JSON data, for an agent: the ``conventions`` rule
    topic of ``ictdesign.api.rules`` and the MCP server.

    Returns
    -------
    dict
        ``conventions`` (by area) and ``profiles``.

    Examples
    --------
    >>> r = rules()
    >>> r["conventions"]["routing"][0]["slug"]
    'no-square-turns'
    """
    by_area: dict[str, list[dict]] = {}
    for c in conventions():
        by_area.setdefault(c.area, []).append({
            "slug": c.slug, "rule": c.rule, "basis": c.basis, "severity": c.severity,
            "kinds": list(c.kinds), "applies_to": list(c.applies_to),
            "exceptions": c.exceptions, "enforced_by": list(c.enforced_by),
            "data": list(c.data), "source": c.source,
        })  # fmt: skip
    return {
        "about": "Design rules the checks apply. basis 'standard' rules are backed by a code or "
                 "standard; 'convention' rules are design practice and warn by default. Change "
                 "them per project with a profile or an override that gives a reason "
                 "(ictdesign.conventions.apply).",
        "conventions": by_area,
        "glossary": [{"term": t.term, "means": t.means, "not": t.not_, "instead": t.instead,
                      "basis": t.basis} for t in glossary()],
        "profiles": [{"slug": p.slug, "label": p.label, "conventions": p.conventions,
                      "context": p.context} for p in profiles()],
    }  # fmt: skip
