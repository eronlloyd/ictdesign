"""Questions answered on a drawing: a person picks parts of it, and the library says if they are
the right ones.

A ``Question`` has its words and its answer, which names parts by id, kind, style or layer as the
``Action`` of a sequence does, so it holds when the drawing changes. An answer that depends on the
design is worked out from it and given as ids. ``answer`` compares what a person picked, and
``check`` finds a question that nobody can answer.

>>> from ictdesign.draw import Drawing, Meta, Rect
>>> d = Drawing(view=(0, 0, 60, 20)).add(
...     Rect(2, 5, 10, 10, meta=Meta("rack:A1", kind="rack")),
...     Rect(22, 5, 10, 10, meta=Meta("rack:A2", kind="rack")),
...     Rect(48, 5, 10, 10, meta=Meta("cooler:1", kind="cooler")))
>>> q = Question("racks", "Which of these hold equipment?", kind="rack")
>>> answer(q, d, ["rack:A1", "rack:A2"]).right
True
>>> given = answer(q, d, ["rack:A1", "cooler:1"])
>>> given.right, given.missed, given.wrong
(False, ('rack:A2',), ('cooler:1',))

With ``any_one`` one part of the answer is enough:

>>> answer(Question("rack", "Pick a rack", kind="rack", any_one=True), d, ["rack:A2"]).right
True

Whoever asks keeps the lesson and the marks; nothing here is stored in the drawing or its file. A
page shows ``name``, ``text`` and ``among``, and keeps the rest on the server, where it checks.

This module is provisional: names may change before it is stable.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from ..errors import ICTDesignError
from ..problems import Problem
from .animate import Timeline, TimelineError
from .drawing import Drawing

__all__ = ["Answer", "Question", "QuestionError", "answer", "check"]


class QuestionError(ICTDesignError):
    """A question that can't be: it has no name, words or answer, or the drawing has no such
    part."""


@dataclass(frozen=True, slots=True)
class Question:
    """A question by its ``name``, in the words of its ``text``.

    The answer is every part that ``parts``, ``kind``, ``style`` and ``layer`` pick, as for a
    sequence's ``Action``: ids, where ``*`` stands for any characters, and the kind, named style
    or layer. With ``any_one``, one of them is enough.

    ``among`` is the kind of part that a person picks from (``"rack"``), so that a click on a label
    or on the room behind doesn't count. ``step`` is the step of a sequence it is asked after."""

    name: str
    text: str
    parts: tuple[str, ...] = ()
    kind: str = ""
    style: str = ""
    layer: str = ""
    any_one: bool = False
    among: str = ""
    step: str = ""

    def __post_init__(self) -> None:
        if not self.name or not self.text:
            raise QuestionError("A question needs a name and its text.")
        if isinstance(self.parts, str):
            raise QuestionError("Give parts as a tuple of ids, not one text.")
        if not (self.parts or self.kind or self.style or self.layer):
            raise QuestionError(f"{self.name!r} needs its answer: ids, or a kind, style or layer.")


@dataclass(frozen=True, slots=True)
class Answer:
    """What a person's answer comes to: whether it is ``right``, the parts it ``missed`` and those
    in it that are ``wrong``, by id in order."""

    right: bool
    missed: tuple[str, ...] = ()
    wrong: tuple[str, ...] = ()


def answer(question: Question, drawing: Drawing, picked: Iterable[str]) -> Answer:
    """Whether the parts that a person picked are the answer.

    Parameters
    ----------
    question
        The question.
    drawing
        The drawing it is asked on.
    picked
        The ids of the parts, in any order.

    Returns
    -------
    Answer
        Right when every part of the answer was picked and no other; with ``any_one``, when at
        least one was and no other.

    Raises
    ------
    QuestionError
        The drawing has no part that answers it.
    """
    wanted, given = _wanted(question, drawing), dict.fromkeys(picked)
    missed = tuple(p for p in wanted if p not in given)
    wrong = tuple(p for p in given if p not in wanted)
    if question.any_one and len(missed) < len(wanted):
        missed = ()
    return Answer(not missed and not wrong, missed, wrong)


def check(question: Question, drawing: Drawing) -> list[Problem]:
    """Why nobody could answer a question on a drawing, after a part was renamed or removed.

    Parameters
    ----------
    question
        The question.
    drawing
        The drawing it is asked on.

    Returns
    -------
    list[Problem]
        A problem when its answer isn't in the drawing, or isn't among what can be picked; empty
        when it can be answered.
    """
    try:
        wanted = _wanted(question, drawing)
    except QuestionError as e:
        return [Problem("question-part", str(e))]
    if not question.among:
        return []
    try:
        pick = _wanted(Question("among", "among", kind=question.among), drawing)
    except QuestionError:
        pick = {}
    out = [p for p in wanted if p not in pick]
    if not out or (question.any_one and len(out) < len(wanted)):
        return []
    said = f"Question {question.name!r}: {', '.join(out)} can't be picked among {question.among!r}."
    return [Problem("question-among", said)]


def _wanted(q: Question, drawing: Drawing) -> dict[str, None]:
    """The ids of the answer's parts, in order."""
    t = Timeline(drawing)
    ids: dict[str, None] = {}
    try:
        for one in q.parts or ("",):
            found = t._find((one,) if one else (), q.kind, q.style, q.layer)
            named = [m.id for p in found if (m := getattr(t._item(p), "meta", None)) and m.id]
            if not named:
                raise QuestionError(f"Question {q.name!r}: its answer has a part without an id.")
            ids |= dict.fromkeys(named)
    except TimelineError as e:
        raise QuestionError(f"Question {q.name!r}: {e}") from None
    return ids
