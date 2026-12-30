"""A deployment schedule: the tasks that build a site, the order they must go in, the dates they
fall on and the hold points work stops at (#946).

A ``Task`` takes whole working days and names the tasks it comes ``after``. A task with a
``hold`` ends in an inspection or a signature that everything after it waits for, and a task of
0 days is a milestone. ``schedule`` works out each task's earliest and latest days by the
critical path method: a task's ``float_days`` is how long it can slip before the end does, and
the tasks with none are the critical path.

>>> from datetime import date
>>> tasks = [
...     Task("slab", "Pour the slab", 3, hold="Slab inspection"),
...     Task("cure", "Cure", 5, after=("slab",)),
...     Task("order", "Order the building", 4),
...     Task("shell", "Set the building", 2, after=("cure", "order")),
... ]
>>> s = schedule(tasks, start=date(2027, 3, 1))
>>> [(r.task.id, r.start.isoformat(), r.finish.isoformat(), r.float_days) for r in s.rows]
[('slab', '2027-03-01', '2027-03-03', 0), ('cure', '2027-03-04', '2027-03-10', 0), \
('order', '2027-03-01', '2027-03-04', 4), ('shell', '2027-03-11', '2027-03-12', 0)]
>>> s.days, s.finish.isoformat(), s.critical
(10, '2027-03-12', ('slab', 'cure', 'shell'))

Working days are Monday to Friday, less the ``holidays`` given. A maker's lead time in weeks is
five working days for each.
"""

from collections.abc import Collection, Iterable
from dataclasses import dataclass
from datetime import date, timedelta

from ..draw import Drawing, Line, Polygon, Rect, Text
from ..draw.sheets import Column, Heading, Table
from ..draw.text import text_width
from ..errors import ICTDesignError

__all__ = ["DeploymentError", "Task", "Scheduled", "Schedule", "schedule", "schedule_table",
           "gantt"]  # fmt: skip

INK, MUTED, GRID = "#1f2933", "#66707a", "#d5dade"
CRITICAL, _NORMAL, _HOLD = "#b8412f", "#4a7ba6", "#1f2933"


class DeploymentError(ICTDesignError):
    """Tasks that cannot be scheduled."""


@dataclass(frozen=True, slots=True)
class Task:
    """A piece of work: an ``id``, its ``name``, the working ``days`` it takes, the ids of the
    tasks it comes ``after``, its ``phase``, who does it (``by``), and the inspection or
    sign-off that must pass before anything after it starts (``hold``)."""

    id: str
    name: str
    days: int
    after: tuple[str, ...] = ()
    phase: str = ""
    by: str = ""
    hold: str = ""

    def __post_init__(self):
        if not self.id or not isinstance(self.days, int) or self.days < 0:
            raise DeploymentError(f"{self.name or 'A task'} needs an id and a whole number of "
                                  "days that is not negative.")  # fmt: skip
        if isinstance(self.after, str):
            raise DeploymentError(f"{self.id}: give after as a tuple of ids.")


@dataclass(frozen=True, slots=True)
class Scheduled:
    """A task on the calendar: its first and last days, the working day it starts on
    (``start_day``, from 0) and how many days it can slip before the end does. A milestone
    falls at the end of the day before ``start_day``."""

    task: Task
    start_day: int
    start: date
    finish: date
    float_days: int

    @property
    def critical(self) -> bool:
        """Whether a day lost here is a day lost at the end."""
        return self.float_days == 0

    @property
    def end_day(self) -> int:
        """The working day after its last, from 0."""
        return self.start_day + self.task.days


@dataclass(frozen=True, slots=True)
class Schedule:
    """Every task on the calendar, in the order given, and the working ``days`` they take."""

    rows: tuple[Scheduled, ...]
    days: int
    calendar: tuple[date, ...]  # each working day's date

    @property
    def finish(self) -> date:
        """The last day of the last task."""
        return max(r.finish for r in self.rows)

    @property
    def critical(self) -> tuple[str, ...]:
        """The ids of the tasks with no float, in the order they start."""
        rows = sorted((r for r in self.rows if r.critical), key=lambda r: r.start_day)
        return tuple(r.task.id for r in rows)

    @property
    def holds(self) -> tuple[Scheduled, ...]:
        """The tasks that end in a hold point, by the day they finish."""
        return tuple(sorted((r for r in self.rows if r.task.hold), key=lambda r: r.end_day))


def _ordered(tasks: list[Task]) -> list[Task]:
    """The tasks, each after all it comes after."""
    by_id = {t.id: t for t in tasks}
    if len(by_id) != len(tasks):
        twice = sorted({t.id for t in tasks if sum(u.id == t.id for u in tasks) > 1})
        raise DeploymentError(f"Two tasks share the id {', '.join(twice)}.")
    for t in tasks:
        for a in t.after:
            if a not in by_id:
                raise DeploymentError(f"{t.id} comes after “{a}”, which is not a task.")
    out: dict[str, Task] = {}
    left = list(tasks)
    while left:
        ready = [t for t in left if all(a in out for a in t.after)]
        if not ready:
            raise DeploymentError("These tasks wait for each other: "
                                  + ", ".join(t.id for t in left) + ".")  # fmt: skip
        out |= {t.id: t for t in ready}
        left = [t for t in left if t.id not in out]
    return list(out.values())


def _calendar(start: date, days: int, holidays: Collection[date]) -> tuple[date, ...]:
    out: list[date] = []
    day = start
    while len(out) < days:
        if day.weekday() < 5 and day not in holidays:
            out.append(day)
        day += timedelta(days=1)
    return tuple(out)


def schedule(tasks: Iterable[Task], *, start: date, holidays: Collection[date] = ()) -> Schedule:
    """Put ``tasks`` on the calendar, each as early as what it comes after allows.

    Parameters
    ----------
    tasks
        The work, in the order to list it.
    start
        The first day; the next working day when it is not one.
    holidays
        Weekdays no one works.

    Returns
    -------
    Schedule
        Each task's dates and float.
    """
    tasks = list(tasks)
    if not tasks:
        raise DeploymentError("There are no tasks to schedule.")
    order = _ordered(tasks)
    early: dict[str, int] = {}
    for t in order:
        early[t.id] = max((early[a.id] + a.days for a in order if a.id in t.after), default=0)
    end = max(early[t.id] + t.days for t in tasks)
    late = {t.id: end - t.days for t in tasks}
    for t in reversed(order):
        for a in order:
            if a.id in t.after:
                late[a.id] = min(late[a.id], late[t.id] - a.days)
    days = _calendar(start, max(end, 1), holidays)
    rows = []
    for t in tasks:
        first = early[t.id]
        last = max(first + t.days - 1, 0)
        rows.append(Scheduled(t, first, days[first if t.days else last], days[last],
                              late[t.id] - first))  # fmt: skip
    return Schedule(tuple(rows), end, days)


def _by_phase(s: Schedule) -> list[tuple[str, list[Scheduled]]]:
    phases: dict[str, list[Scheduled]] = {}
    for r in s.rows:
        phases.setdefault(r.task.phase, []).append(r)
    return list(phases.items())


def schedule_table(s: Schedule, *, title: str = "Deployment schedule",
                   size_mm: float = 2.2) -> Table:  # fmt: skip
    """The schedule as a table, under a heading for each phase.

    Parameters
    ----------
    s
        The schedule.
    title
        The table's title.
    size_mm
        The text height.

    Returns
    -------
    Table
        One row per task.
    """
    columns = [Column("Task", 74), Column("By", 34), Column("Days", 12, "end"),
               Column("Start", 24), Column("Finish", 24), Column("Float", 14, "end"),
               Column("Hold point", 68)]  # fmt: skip
    rows: list[tuple[str, ...] | Heading] = []
    for phase, found in _by_phase(s):
        if phase:
            rows.append(Heading(phase))
        rows += [(r.task.name, r.task.by, str(r.task.days), r.start.isoformat(),
                  r.finish.isoformat(), str(r.float_days), r.task.hold)
                 for r in found]  # fmt: skip
    return Table(title, columns, rows, size_mm)


def gantt(s: Schedule, *, width_mm: float = 340.0, row_mm: float = 5.0,
          title: str = "Deployment schedule") -> Drawing:  # fmt: skip
    """The schedule as a bar chart over its working days, a row for each task under its phase.
    Critical tasks are red and carry a heavy outline, so they read in black and white; a
    diamond at a task's end is a hold point, and a small one alone is a milestone.

    Parameters
    ----------
    s
        The schedule.
    width_mm
        The chart's width.
    row_mm
        The height of a row.
    title
        The chart's title.

    Returns
    -------
    Drawing
        The chart, in mm.
    """
    f = row_mm * 0.46
    phases = _by_phase(s)
    names = [r.task.name for r in s.rows] + [p for p, _ in phases]
    left = max(text_width(n, f) for n in names) + 3 * f
    per_day = (width_mm - left - 2 * f) / max(s.days, 1)
    if per_day <= 0:
        raise DeploymentError(f"{width_mm:g} mm is too narrow for the tasks' names.")
    top = 6.4 * f
    height = row_mm * (len(s.rows) + sum(bool(p) for p, _ in phases))
    d = Drawing(title=title, desc=f"{len(s.rows)} tasks over {s.days} working days.")
    d.view = (-f, -f, width_mm + 2 * f, top + height + 5 * f)
    d.add(Text(0, 0.6 * f, title, 1.4 * f, color=INK, anchor="start"))

    def x(day: float) -> float:
        return left + per_day * day

    # a line at each week's first working day, dated where the dates do not touch
    free = 0.0
    weeks = [i for i, day in enumerate(s.calendar)
             if i == 0 or day.isocalendar()[:2] != s.calendar[i - 1].isocalendar()[:2]]  # fmt: skip
    for i in weeks:
        label = s.calendar[i].isoformat()
        d.add(Line(x(i), top - f, x(i), top + height, stroke=GRID, width=0.15))
        if x(i) >= free and x(i) + text_width(label, 0.85 * f) <= width_mm:
            d.add(Text(x(i), top - 1.7 * f, label, 0.85 * f, color=MUTED, anchor="start"))
            free = x(i) + text_width(label, 0.85 * f) + f

    def diamond(cx: float, cy: float, half: float) -> Polygon:
        points = ((cx, cy - half), (cx + half, cy), (cx, cy + half), (cx - half, cy))
        return Polygon(points, fill=_HOLD, stroke="#ffffff", width=0.15)

    y = top
    for phase, found in phases:
        if phase:
            d.add(Text(0, y + row_mm / 2, phase, f, color=INK, anchor="start"),
                  Line(0, y, width_mm, y, stroke=MUTED, width=0.2))  # fmt: skip
            y += row_mm
        for r in found:
            mid = y + row_mm / 2
            hover = f"{r.task.name}: {r.start} to {r.finish}, {r.float_days} days of float"
            d.add(Text(1.5 * f, mid, r.task.name, f, color=INK, anchor="start"))
            if r.task.days:
                d.add(Rect(x(r.start_day), mid - 0.3 * row_mm, per_day * r.task.days,
                           0.6 * row_mm, fill=CRITICAL if r.critical else _NORMAL,
                           stroke=INK if r.critical else _NORMAL,
                           width=0.35 if r.critical else 0.1, title=hover))  # fmt: skip
            if r.task.hold or not r.task.days:
                d.add(diamond(x(r.end_day), mid, (0.42 if r.task.hold else 0.28) * row_mm))
            y += row_mm
    key_y, kx = y + 2.2 * f, 0.0
    for label, critical in (("Critical: no float", True), ("Can slip", False)):
        d.add(Rect(kx, key_y - 0.3 * row_mm, 3 * f, 0.6 * row_mm,
                   fill=CRITICAL if critical else _NORMAL, stroke=INK if critical else _NORMAL,
                   width=0.35 if critical else 0.1),
              Text(kx + 3.6 * f, key_y, label, f, color=INK, anchor="start"))  # fmt: skip
        kx += 6 * f + text_width(label, f)
    d.add(diamond(kx + f, key_y, 0.42 * row_mm),
          Text(kx + 2.4 * f, key_y, "Hold point: sign off before going on", f, color=INK,
               anchor="start"))  # fmt: skip
    return d
