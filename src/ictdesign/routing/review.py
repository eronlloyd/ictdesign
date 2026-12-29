"""A log of people's reviews of routes (#605, R14).

A designer who approves or rejects a route says why, in one of a fixed set of ``REASONS``, and
the review is kept with the route's ``stamp`` and its narrative (``routing.explain``), one
JSON object to a line. The log changes nothing the engine does: it is the record that later
work (#606, R19) can learn its weights from offline, each change then shipped as data rows a
person approves, so the same inputs still give the same routes.

>>> from ictdesign.routing import build, explain
>>> from ictdesign.routing.catalog import hall
>>> g = build(hall(1, 3))
>>> said = explain(g, "rack:R000", "rack:R002", alternatives=0)
>>> r = review(said, "reject", "access", reviewer="EL", at="2026-12-16T01:00:00Z",
...            note="the tray over R001 is behind a duct")
>>> r.decision, r.reason, r.stamp == said.route.stamp
('reject', 'access', True)
>>> import tempfile, pathlib
>>> path = pathlib.Path(tempfile.mkdtemp()) / "reviews.jsonl"
>>> log(path, r)
>>> read(path) == [r], summary(read(path))
(True, {'reject': {'access': 1}})
"""

import json
from collections.abc import Iterable
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING

from .._reading import json_data
from ..errors import ICTDesignError

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from .explain import Narrative


DECISIONS: tuple[str, ...] = ("approve", "reject")
"""What a reviewer can decide about a route."""

REASONS: tuple[str, ...] = (
    "as_designed",  # the route is the one a designer would draw
    "shorter_exists",  # a shorter or cheaper route the engine should have found
    "fill",  # the tray it takes is fuller than the designer wants
    "separation",  # too close to power, or to the other path of a diverse pair
    "constructability",  # hard to install: a pull, a bend, a support the crew can't reach
    "access",  # blocked or hard to reach: ducts, ceilings, a room it should not cross
    "code",  # a rule the engine does not model
    "preference",  # the owner's or the designer's standard
    "other",  # anything else, said in the note
)
"""Why a reviewer decided as they did: a fixed set, so reviews can be counted and learned
from."""


@dataclass(frozen=True)
class Review:
    """A person's review of one route: the route's ``stamp``, the ``decision`` (``DECISIONS``)
    and ``reason`` (``REASONS``), who reviewed it (``reviewer``), when (``at``, as the caller
    gives it, so a log never depends on the clock), a free ``note`` and the route's
    ``narrative`` as data (``Narrative.data``)."""

    stamp: str
    decision: str
    reason: str
    reviewer: str
    at: str
    note: str = ""
    narrative: dict = field(default_factory=dict)

    def __post_init__(self):
        if self.decision not in DECISIONS:
            raise ICTDesignError(f"decision {self.decision!r} is not one of {DECISIONS}")
        if self.reason not in REASONS:
            raise ICTDesignError(f"reason {self.reason!r} is not one of {REASONS}")
        if not self.reviewer:
            raise ICTDesignError("a review names its reviewer")


def review(narrative: "Narrative", decision: str, reason: str, *, reviewer: str, at: str,
           note: str = "") -> Review:  # fmt: skip
    """A review of the route a narrative (``routing.explain``) explains."""
    return Review(narrative.route.stamp, decision, reason, reviewer, at, note, narrative.data())


def log(path: str | Path, entry: Review) -> None:
    """Add a review to the end of the log at ``path`` (JSON lines; made if missing)."""
    with Path(path).open("a", encoding="utf-8") as f:
        f.write(json.dumps(asdict(entry), sort_keys=True, separators=(",", ":")) + "\n")


def read(path: str | Path) -> list[Review]:
    """Every review in the log at ``path``, in the order they were logged."""
    text = Path(path).read_text(encoding="utf-8")
    rows = [
        json_data(x, "Not a review log", ICTDesignError) for x in text.splitlines() if x.strip()
    ]
    return [Review(**r) for r in rows]


def summary(reviews: Iterable[Review]) -> dict[str, dict[str, int]]:
    """How many reviews gave each decision for each reason, in ``DECISIONS`` and
    ``REASONS`` order, leaving out what none gave."""
    out: dict[str, dict[str, int]] = {}
    for d in DECISIONS:
        counts = {r: n for r in REASONS
                  if (n := sum(x.decision == d and x.reason == r for x in reviews))}  # fmt: skip
        if counts:
            out[d] = counts
    return out


__all__ = ["DECISIONS", "REASONS", "Review", "log", "read", "review", "summary"]
