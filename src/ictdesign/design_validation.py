"""Validate a whole design: every check and checklist that applies, in one list of results.

``validate`` takes a design (``package.Package``, a floor layout or another record) and runs two
kinds of rule on it. The library's checks look at what is there (``spaces.review``,
``design.check``, ``spaces.placing.check``). Checklists say what should be there (``audit``), and
an owner's own can be added. They go together because neither is enough: a room with no busbar
has no bonding for a check to look at, so only the checklist reports it missing.

Each result has one ``outcome``, one of ``OUTCOMES``:

* ``passed`` and ``failed``. A failure is an error or a warning;
* ``not-known``: a rule the design doesn't say enough to answer. It is never counted as passed;
* ``not-run``: a check that needs something a layout doesn't hold, such as the weight of the
  cables. The message names the function to call;
* ``not-applicable``: the design has nothing the rule is about.

>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> layout = Layout(Floor("L1", rect(0, 0, 9000, 6000)))
>>> layout.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 4000, 3000)))
>>> found = validate(layout)
>>> found.ok
False
>>> for r in found.errors:
...     print(r.message)
Each telecommunications room has at least one rack or cabinet: not TR-1.
Each telecommunications room has a telecommunications busbar: not TR-1.

A design that passes met the rules that ran. It isn't proof that the design is right.
``ictutils validate`` is the same from the command line.
"""

import csv
import io
from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import asdict, dataclass
from typing import TYPE_CHECKING, Any, Literal

from .errors import ICTDesignError
from .problems import Problem

if TYPE_CHECKING:
    from .package import Package
    from .provisions import Document
    from .spaces.floor import Layout


__all__ = ["CHECKLISTS", "OUTCOMES", "Outcome", "Result", "Validation", "ValidationError",
           "validate"]  # fmt: skip

Outcome = Literal["passed", "failed", "not-known", "not-run", "not-applicable"]
OUTCOMES: tuple[Outcome, ...] = ("failed", "not-known", "not-run", "passed", "not-applicable")
CHECKLISTS = ("telecom-room",)  # the library's checklists for a floor layout

_AUDITED: dict[str, Outcome] = {"met": "passed", "missed": "failed", "unknown": "not-known",
                                "not-applicable": "not-applicable"}  # fmt: skip


class ValidationError(ICTDesignError):
    """A design with nothing in it that can be validated."""


@dataclass(frozen=True, slots=True)
class Result:
    """What one rule came to: the ``part`` of the design it was run on (a record's path, or
    ``""`` for the design as a whole), the ``rule`` (a check's name or a provision's id), its
    ``outcome``, and a ``message``. One that failed has a ``severity``. ``where`` names what it
    is about, ``kind`` is the problem's and ``source`` is what stands behind the rule."""

    part: str
    rule: str
    outcome: Outcome
    message: str = ""
    severity: Literal["error", "warning", ""] = ""
    where: tuple[str, ...] = ()
    kind: str = ""
    source: str = ""

    def __str__(self) -> str:
        return f"{self.severity or self.outcome.replace('-', ' ')} ({self.rule}): {self.message}"


@dataclass(frozen=True, slots=True)
class Validation:
    """The ``results`` of every rule run on the design called ``name``, and what in it was left
    ``unchecked``: the path of each record that no rule here reads."""

    name: str
    results: tuple[Result, ...]
    unchecked: tuple[str, ...] = ()

    def of(self, outcome: Outcome) -> list[Result]:
        """The results with one outcome, in the order they were found.

        Parameters
        ----------
        outcome
            One of ``OUTCOMES``.

        Returns
        -------
        list[Result]
            The results.
        """
        return [r for r in self.results if r.outcome == outcome]

    @property
    def errors(self) -> list[Result]:
        """What failed and has to be put right."""
        return [r for r in self.results if r.severity == "error"]

    @property
    def warnings(self) -> list[Result]:
        """What failed and is worth a look."""
        return [r for r in self.results if r.severity == "warning"]

    @property
    def ok(self) -> bool:
        """True when there are no errors. Look at ``of("not-known")`` too."""
        return not self.errors

    @property
    def summary(self) -> str:
        """The first line of a report: the errors, the warnings, and what isn't known."""
        n = self.count()
        said = (f"{_n(len(self.errors), 'error')}, {_n(len(self.warnings), 'warning')}, "
                f"{n['not-known']} not known, {n['passed']} passed")  # fmt: skip
        if n["not-run"]:
            said += f", {n['not-run']} not run"
        return f"{self.name or 'Design'}: {said}"

    def count(self) -> dict[str, int]:
        """How many results have each outcome.

        Returns
        -------
        dict[str, int]
            The count for each of ``OUTCOMES``.
        """
        found = Counter(r.outcome for r in self.results)
        return {o: found[o] for o in OUTCOMES}

    def to_dict(self) -> dict[str, Any]:
        """The validation as plain JSON data.

        Returns
        -------
        dict
            ``name``, ``ok``, the ``count`` of each outcome with the ``errors`` and
            ``warnings``, the ``results`` and what is ``unchecked``.
        """
        return {
            "name": self.name,
            "ok": self.ok,
            "count": {**self.count(), "errors": len(self.errors), "warnings": len(self.warnings)},
            "results": [{**asdict(r), "where": list(r.where)} for r in self.results],
            "unchecked": list(self.unchecked),
        }

    def csv(self) -> str:
        """Every result as CSV, a row each.

        Returns
        -------
        str
            The CSV, with a header.
        """
        buf = io.StringIO()
        fields = ("part", "rule", "outcome", "severity", "message", "where", "kind", "source")
        w = csv.DictWriter(buf, fieldnames=fields, lineterminator="\n")
        w.writeheader()
        for r in self.results:
            w.writerow({**asdict(r), "where": ", ".join(r.where)})
        return buf.getvalue()

    def __str__(self) -> str:
        lines = [self.summary]
        several = len({r.part for r in self.results}) > 1
        for title, found in (("Errors", self.errors), ("Warnings", self.warnings),
                             ("Not known", self.of("not-known")),
                             ("Not run", self.of("not-run"))):  # fmt: skip
            if found:
                lines += ["", f"{title}:"]
            for r in found:
                part = f"{r.part}: " if several and r.part else ""
                lines.append(f"  {part}{r.rule}: {r.message}")
        if self.unchecked:
            lines += [
                "",
                f"Not checked, since no rule here reads them: {', '.join(self.unchecked)}",
            ]
        return "\n".join(lines)


def _n(count: int, word: str) -> str:
    return f"{count} {word}{'' if count == 1 else 's'}"


def _checked(part: str, name: str, problems: Iterable[Problem]) -> list[Result]:
    """A check's results: one for each problem, or one that says it passed."""
    out = [Result(part, name, "failed", p.message, p.severity,
                  tuple(r for r in p.refs if isinstance(r, str)) or getattr(p, "keys", ()),
                  p.kind, p.source)
           for p in problems]  # fmt: skip
    return out or [Result(part, name, "passed")]


def _reviewed(part: str, layout: "Layout") -> list[Result]:
    from .spaces.review import review

    found, seen, out = review(layout), set(), []
    for r in found.ran:
        for result in _checked(part, r.name, r.problems):
            told = (result.kind, result.message)  # two checks can find the same thing
            if result.outcome == "passed" or told not in seen:
                out.append(result)
            seen.add(told)
    for s in found.skipped:
        out.append(Result(part, s.name, "not-run" if s.needs else "not-applicable", s.why))
    return out


def _listed(part: str, layout: "Layout", document: "Document",
            context: Mapping[str, object] | None) -> list[Result]:  # fmt: skip
    """What a checklist's provisions came to on a layout."""
    from .audit import audit, scene_from_layout

    a = audit(scene_from_layout(layout), document, context=context)
    rows = {r.provision.point: r for r in a.rows}
    told = {p.point for p in a.assessment.assessed()}
    out = []
    for p in document.walk():
        outcome = _AUDITED.get(a.assessment.outcome(p.point))
        leaf = p.severity and not document.children(p.point)
        if outcome is None or not (p.point in told or (outcome == "not-applicable" and leaf)):
            continue
        row = rows.get(p.point)
        message, where = p.summary.rstrip("."), row.where if row else ()
        if outcome == "failed":
            message += f": not {', '.join(where)}." if where else ": not met."
        elif outcome == "not-known":
            why = row.detail if row else "no test here answers it"
            message += f": {why}."
        elif outcome == "not-applicable":
            message += f": {row.detail}." if row else ": it doesn't apply to this design."
        else:
            message += "."
        out.append(Result(part, p.id, outcome, message,
                          (p.severity or "") if outcome == "failed" else "", where,
                          "provision", p.source))  # fmt: skip
    return out


def validate(design: "Package | Layout | Any", *, rules: Iterable["Document"] = (),
             context: Mapping[str, object] | None = None,
             name: str = "") -> Validation:  # fmt: skip
    """Run every rule that applies to a design.

    A floor layout gets ``Layout.review``, the library's ``CHECKLISTS`` and ``rules``. The racks
    and cables of a design document get ``design.check``, and a room plan ``spaces.placing.check``.
    A package gets these for each record it holds, and ``package.check`` for whether they agree.

    Parameters
    ----------
    design
        The design: a package, or one record.
    rules
        Checklists to add, such as an owner's design standard (``provisions.load``). Each
        provision's ``check`` names an audit test (``ictdesign.audit``). One that names no test is
        reported as not known.
    context
        What the design is, for each provision's ``applies_when``.
    name
        What to call the design; a package's own name by default.

    Returns
    -------
    Validation
        The results.

    Raises
    ------
    ValidationError
        There is nothing in the design to validate, or there are rules and no layout to run
        them on.
    AuditError
        A provision's test can't be read.

    Examples
    --------
    >>> from ictdesign.design import Design, add_rack
    >>> found = validate(add_rack(Design(), "R1", "generic-4-post-42u"), name="One rack")
    >>> print(found.summary)
    One rack: 0 errors, 0 warnings, 0 not known, 1 passed
    """
    from . import package as pk
    from .audit import checklist
    from .design import Design
    from .design import check as check_design
    from .markups.design import DesignMarkups
    from .spaces.floor import Layout
    from .spaces.placing import RoomPlan
    from .spaces.placing import check as check_room
    from .tracking import Tracker
    from .versions import Version

    whole = design if isinstance(design, pk.Package) else None
    records: dict[str, Any] = dict(whole.records) if whole else {"": design}
    documents = [*(checklist(slug) for slug in CHECKLISTS), *rules]
    out: list[Result] = []
    unchecked = []
    for part, record in records.items():
        if isinstance(record, Layout):
            out += _reviewed(part, record)
            for d in documents:
                out += _listed(part, record, d, context)
        elif isinstance(record, Design):
            out += _checked(part, "design", check_design(record))
        elif isinstance(record, RoomPlan):
            out += _checked(part, "room", check_room(record))
        elif not isinstance(record, Version | DesignMarkups | Tracker):  # kept beside it
            unchecked.append(part or type(record).__name__)
    if not out:
        raise ValidationError("There is nothing here to validate: it needs a floor layout, a room "
                              "plan, or a design's racks and cables.")  # fmt: skip
    if len(documents) > len(CHECKLISTS) and not any(
        isinstance(r, Layout) for r in records.values()
    ):
        raise ValidationError("The rules need a floor layout to run on, and there is none here.")
    if whole:
        unchecked += whole.unknown
        if len(records) > 1:
            out += _checked("", "package", pk.check(whole))
    return Validation(name or (whole.name if whole else ""), tuple(out), tuple(unchecked))
