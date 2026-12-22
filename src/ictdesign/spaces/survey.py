"""Is a hall ready for a high-power rack? What to measure on a site survey, with each limit
worked out from the rack, and a check of what was found (#925, step 6). The questions are in
``data/hall_survey.toml``.

>>> rack = SurveyRack(kw=120, weight_kg=1400, height_mm=2300, width_mm=600, depth_mm=1100,
...                   liquid_fraction=0.85)
>>> todo = survey(rack)
>>> len(todo), todo[0].slug, todo[0].limit_text
(15, 'door-width', 'at least 600 mm')
>>> next(q.limit_text for q in todo if q.slug == "coolant-flow")
'at least 146.9 L/min'

``check`` takes the answers by slug. What falls short is a problem, and so is what nobody
asked: a hall isn't ready until every question has an answer.

>>> found = check(rack, {"door-width": 900, "feed-a": 90, "lockout": True})
>>> [p.message for p in found if p.kind == "short"]
['Power to the rack from feed A, with feed B down: 90 kW, and it needs at least 120 kW.']
>>> sum(p.kind == "unanswered" for p in found)
12

The rack's figures are its maker's. This is a survey aid: the structural, electrical and
mechanical engineers of record decide what the hall can take.
"""

from collections.abc import Mapping
from dataclasses import dataclass

from ..data import by_slug
from ..errors import ICTDesignError
from ..precision import at_least, within
from ..problems import Problem
from ..units import in_to_mm
from .clearances import clearance
from .cooling import limit, split

__all__ = ["SurveyError", "SurveyRack", "Question", "survey", "check"]

Answer = float | bool


class SurveyError(ICTDesignError):
    """A rack or an answer the survey can't use."""


@dataclass(frozen=True, slots=True)
class SurveyRack:
    """The rack to be placed: its power, its shipped weight and size, the share of its heat
    its cold plates take, and the coolant's temperature rise through it."""

    kw: float
    weight_kg: float
    height_mm: float
    width_mm: float
    depth_mm: float
    liquid_fraction: float = 0.0
    coolant_rise_c: float = 10.0

    def __post_init__(self):
        if min(self.kw, self.weight_kg, self.height_mm, self.width_mm, self.depth_mm) <= 0:
            raise SurveyError("Give the rack's power, weight and size, all above 0.")


@dataclass(frozen=True, slots=True)
class Question:
    """One thing to find out: its ``group``, the ``question``, and the least (``low``) and
    most (``high``) the answer may be. Both are None for a yes or no question."""

    slug: str
    group: str
    question: str
    kind: str
    unit: str
    severity: str
    source: str
    low: float | None = None
    high: float | None = None

    @property
    def limit_text(self) -> str:
        """What the answer must be, in words."""
        if self.kind == "yes":
            return "yes"
        if self.high is not None:
            return f"{self.low:g} to {self.high:g} {self.unit}"
        return f"at least {self.low:g} {self.unit}"


def survey(rack: SurveyRack) -> list[Question]:
    """The questions for ``rack``, each with its limit, in the order to walk them. A rack with
    no liquid cooling has none about coolant.

    Parameters
    ----------
    rack
        The rack to be placed.

    Returns
    -------
    list[Question]
        The questions.
    """
    heat = split(rack.kw, rack.liquid_fraction, liquid_rise_c=rack.coolant_rise_c)
    footprint_m2 = rack.width_mm * rack.depth_mm / 1e6
    tray = by_slug("clearances", "overhead")["tray-access"]
    low = {
        "door-width": min(rack.width_mm, rack.depth_mm),
        "door-height": rack.height_mm,
        "path-load": rack.weight_kg,
        "floor-load": round(rack.weight_kg / footprint_m2),
        "feed-a": rack.kw,
        "feed-b": rack.kw,
        "coolant-flow": heat.flow_lpm,
        "air-cooling": heat.air_kw,
        "intake": limit("intake-low-c"),
        "front-clear": clearance("tia-569-equipment-room").front_mm,
        "tray-headroom": round(in_to_mm(tray["distance_in"]), 1),
    }
    high = {"intake": limit("intake-high-c")}
    wet = {"coolant-flow", "leak-detection"}
    return [Question(**row, low=low.get(slug), high=high.get(slug))
            for slug, row in by_slug("hall_survey", "item").items()
            if rack.liquid_fraction or slug not in wet]  # fmt: skip


def check(rack: SurveyRack, answers: Mapping[str, Answer]) -> list[Problem]:
    """What stands between the hall and ``rack``.

    Parameters
    ----------
    rack
        The rack to be placed.
    answers
        What the survey found, by question slug: a number in the question's unit, or True or
        False.

    Returns
    -------
    list[Problem]
        Problems of kind ``"short"`` (an answer outside its limit) and ``"unanswered"``, in
        the order of ``survey``; empty when the hall is ready.

    Raises
    ------
    SurveyError
        An answer is to no question, or is the wrong kind.
    """
    todo = survey(rack)
    unknown = sorted(set(answers) - {q.slug for q in todo})
    if unknown:
        raise SurveyError(f"No question {', '.join(unknown)} for this rack.")
    out: list[Problem] = []
    for q in todo:
        severity = "warning" if q.severity == "warning" else "error"
        if q.slug not in answers:
            out.append(Problem("unanswered", f"{q.question}: not answered. It must be "
                               f"{q.limit_text}.", (q.slug,), severity, q.source))  # fmt: skip
            continue
        got = answers[q.slug]
        if isinstance(got, bool) != (q.kind == "yes"):
            raise SurveyError(f"{q.slug} takes {'yes or no' if q.kind == 'yes' else 'a number'}.")
        if q.kind == "yes":
            if not got:
                out.append(Problem("short", f"{q.question} No.", (q.slug,), severity, q.source))
            continue
        ok = (q.low is None or at_least(got, q.low)) and (q.high is None or within(got, q.high))
        if not ok:
            out.append(Problem("short", f"{q.question}: {got:g} {q.unit}, and it needs "
                               f"{q.limit_text}.", (q.slug,), severity, q.source))  # fmt: skip
    return out
