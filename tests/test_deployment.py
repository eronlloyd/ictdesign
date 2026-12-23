"""The deployment schedule against a network worked by hand."""

from datetime import date

import pytest

from ictdesign.draw import Polygon, Rect
from ictdesign.draw.svg import to_svg
from ictdesign.planning.deployment import DeploymentError, Task, gantt, schedule, schedule_table

MONDAY = date(2027, 3, 1)
#     a(2) -> b(4) -> d(1) -> end(0)
#     a(2) -> c(1) -------------^
TASKS = [
    Task("a", "Alpha", 2, phase="One", hold="Look"),
    Task("b", "Bravo", 4, ("a",), phase="One"),
    Task("c", "Charlie", 1, ("a",), phase="Two"),
    Task("d", "Delta", 1, ("b",), phase="Two"),
    Task("end", "Done", 0, ("c", "d"), phase="Two"),
]


def rows(s):
    return {r.task.id: r for r in s.rows}


def test_floats_and_the_critical_path():
    s = schedule(TASKS, start=MONDAY)
    assert {k: r.float_days for k, r in rows(s).items()} == {
        "a": 0,
        "b": 0,
        "c": 4,
        "d": 0,
        "end": 0,
    }
    assert s.critical == ("a", "b", "d", "end")
    assert s.days == 7


def test_dates_skip_weekends_and_holidays():
    r = rows(schedule(TASKS, start=MONDAY))
    assert (r["b"].start, r["b"].finish) == (date(2027, 3, 3), date(2027, 3, 8))  # over a weekend
    assert r["end"].finish == date(2027, 3, 9)
    r = rows(schedule(TASKS, start=MONDAY, holidays={date(2027, 3, 4)}))
    assert r["end"].finish == date(2027, 3, 10)


def test_a_start_on_a_weekend_moves_to_monday():
    assert rows(schedule(TASKS, start=date(2027, 2, 27)))["a"].start == MONDAY


def test_the_order_given_does_not_matter():
    a, b = schedule(TASKS, start=MONDAY), schedule(TASKS[::-1], start=MONDAY)
    assert rows(a) == rows(b)


def test_a_lone_milestone():
    s = schedule([Task("m", "Go", 0)], start=MONDAY)
    assert (s.days, s.finish) == (0, MONDAY)


@pytest.mark.parametrize(
    ("tasks", "says"),
    [
        ([], "no tasks"),
        ([Task("a", "A", 1, ("b",)), Task("b", "B", 1, ("a",))], "wait for each other: a, b"),
        ([Task("a", "A", 1, ("x",))], "“x”, which is not a task"),
        ([Task("a", "A", 1), Task("a", "B", 1)], "share the id a"),
    ],
)
def test_tasks_that_cannot_be_scheduled(tasks, says):
    with pytest.raises(DeploymentError, match=says):
        schedule(tasks, start=MONDAY)


def test_a_task_is_whole_days_and_names_its_order_in_a_tuple():
    with pytest.raises(DeploymentError):
        Task("a", "A", 1.5)
    with pytest.raises(DeploymentError):
        Task("a", "A", 1, "b")


def test_the_table_groups_by_phase():
    t = schedule_table(schedule(TASKS, start=MONDAY))
    assert [getattr(r, "text", None) or r[0] for r in t.rows] == [
        "One", "Alpha", "Bravo", "Two", "Charlie", "Delta", "Done"]  # fmt: skip
    assert t.rows[1][-1] == "Look"


def test_the_chart_draws_each_task_inside_its_view():
    s = schedule(TASKS, start=MONDAY)
    d = gantt(s, width_mm=200)
    bars = [x for x in d.items if isinstance(x, Rect) and x.title]
    assert len(bars) == 4
    assert bars[1].x == pytest.approx(bars[0].x + bars[0].w)  # b starts where a ends
    assert len([x for x in d.items if isinstance(x, Polygon)]) == 3  # hold, milestone, key
    x, y, w, h = d.view
    x0, y0, x1, y1 = d.bounds()
    assert x <= x0
    assert y <= y0
    assert x1 <= x + w
    assert y1 <= y + h
    assert to_svg(d) == to_svg(gantt(s, width_mm=200))


def test_a_chart_too_narrow_for_its_names_says_so():
    with pytest.raises(DeploymentError, match="too narrow"):
        gantt(schedule(TASKS, start=MONDAY), width_mm=10)
