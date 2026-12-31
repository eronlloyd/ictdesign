"""Questions that are answered by picking parts of a drawing."""

import pytest

from ictdesign.draw import Drawing, Group, Meta, Rect
from ictdesign.draw.questions import Answer, Question, QuestionError, answer, check


def _drawing():
    racks = [Rect(5 + 20 * i, 5, 10, 10, meta=Meta(f"rack:A{i}", kind="rack")) for i in range(3)]
    row = Group(items=racks, meta=Meta("row:A", kind="row"))
    return Drawing(view=(0, 0, 90, 20)).add(
        row, Rect(70, 5, 10, 10, meta=Meta("cooler:1", kind="cooler")), Rect(82, 5, 5, 5)
    )


def test_every_part_of_the_answer_and_no_other():
    d, q = _drawing(), Question("racks", "Which hold equipment?", parts=("rack:A0", "rack:A1"))
    assert answer(q, d, ["rack:A1", "rack:A0"]) == Answer(True)
    assert answer(q, d, ["rack:A1", "rack:A1"]) == Answer(False, missed=("rack:A0",))
    assert answer(q, d, ["rack:A0", "rack:A1", "row:A"]) == Answer(False, wrong=("row:A",))
    assert answer(q, d, []) == Answer(False, missed=("rack:A0", "rack:A1"))


def test_an_answer_by_kind_holds_when_the_drawing_changes():
    d, q = _drawing(), Question("racks", "Pick the racks", kind="rack")
    assert answer(q, d, ["rack:A0", "rack:A1", "rack:A2"]).right
    d.items[0].items.append(Rect(60, 5, 5, 10, meta=Meta("rack:A3", kind="rack")))
    assert answer(q, d, ["rack:A0", "rack:A1", "rack:A2"]).missed == ("rack:A3",)


def test_any_one_is_enough_but_a_wrong_one_still_counts():
    d, q = _drawing(), Question("rack", "Pick a rack", parts=("rack:*",), any_one=True)
    assert answer(q, d, ["rack:A2"]) == Answer(True)
    assert answer(q, d, ["rack:A2", "cooler:1"]) == Answer(False, wrong=("cooler:1",))
    assert answer(q, d, []) == Answer(False, missed=("rack:A0", "rack:A1", "rack:A2"))


def test_a_question_nobody_can_answer_is_found():
    d = _drawing()
    assert check(Question("a", "?", kind="rack", among="rack"), d) == []
    assert check(Question("a", "?", kind="cooler"), d) == []
    [gone] = check(Question("a", "?", parts=("rack:Z9",)), d)
    assert (gone.kind, "rack:Z9" in gone.message) == ("question-part", True)
    [other] = check(Question("a", "?", parts=("cooler:1", "rack:A0"), among="rack"), d)
    assert other.kind == "question-among"
    assert "cooler:1" in other.message and "rack:A0" not in other.message
    [none] = check(Question("a", "?", kind="cooler", among="door"), d)
    assert none.kind == "question-among"
    either = Question("a", "?", parts=("cooler:1", "rack:A0"), among="rack", any_one=True)
    assert check(either, d) == []


def test_what_is_refused():
    d = _drawing()
    with pytest.raises(QuestionError, match="needs its answer"):
        Question("a", "?")
    with pytest.raises(QuestionError, match="name and its text"):
        Question("", "?", kind="rack")
    with pytest.raises(QuestionError, match="tuple"):
        Question("a", "?", parts="rack:A0")
    with pytest.raises(QuestionError, match="rack:Z9"):
        answer(Question("a", "?", parts=("rack:A0", "rack:Z9")), d, [])
    d.items.append(Rect(1, 1, 1, 1, meta=Meta(kind="mark")))
    with pytest.raises(QuestionError, match="without an id"):
        answer(Question("a", "?", kind="mark"), d, [])
