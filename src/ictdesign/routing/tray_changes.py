"""Keeping a tray study current: the moves, adds and changes of closed tickets, applied to it.

A study file (``routing.tray_records``) says what was designed. What is in the trays drifts from
it with every ticket an operations team closes. ``read_changes`` reads those tickets from a CSV
export, a row a change, and ``apply`` carries them into the records:

* **install** puts cables in: the ones planned there first, then any more as new rows;
* **decommission** unplugs them. They stay in the tray, and fill it, until they are pulled out;
* **remove** pulls them out: those decommissioned there first, then active ones;
* **move** takes active cables to another route between the same racks, or another tray tier.

Nothing is guessed. A row that names no known assembly, route or cable, or more cables than there
are, is left out whole and comes back in ``Applied.refused`` with the reason. Rows are taken by
date, those of one day in the file's order.

**Any date.** ``apply(..., through="2027-03-31")`` stops after that day, so one log gives the
trays as they stood on any date, and ``history`` a row for each. ``standing`` keeps only what is
in the trays, leaving out cables still planned. The records that come back say how far they are
up to date (``TrayRecords.as_of``), and rows of that day or earlier are then skipped, so the whole
log can be applied again as it grows. Apply a day once its tickets are all closed.

**Before the work.** ``move_steps`` gives the trays before a move, with the old and the new cables
both in place, and after, since the new ones go in before the old come out. ``reclaimable`` says
what each tray tier would gain from pulling its decommissioned cables, taking out its coils, or
sharing its cables evenly with the trays stacked over it.

>>> from ictdesign.routing.tray_records import example
>>> log = read_changes('''date,ticket,action,assembly,route,quantity
... 2027-02-01,OPS-7,decommission,Cat 6A cord,MDA to B1,18
... 2027-02-09,OPS-9,remove,Cat 6A cord,MDA to B1,10
... 2027-02-09,OPS-9,remove,Cat 6A cord,MDA to Z9,8
... ''')
>>> done = apply(example(), log)
>>> [(c.quantity, c.status) for c in done.records.cables if "removed" in c.status]
[(10, 'removed')]
>>> for r in done.refused:
...     print(r)
Row 4, ticket OPS-9: there is no route MDA to Z9; did you mean MDA to C6?
"""

from __future__ import annotations

import csv
import datetime
import io
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Any

from .graph import RoutingError
from .tray_coils import CoilPile
from .tray_records import (
    StudyCable,
    StudyEnd,
    StudyRoute,
    TrayRecords,
    _Known,
    _near,
    _routes,
    layout_of,
    run,
)
from .tray_study import TierFill

if TYPE_CHECKING:
    from ..spaces.floor import Layout

__all__ = ["ACTIONS", "COLUMNS", "Applied", "ChangeLog", "Refused", "TrayChange", "apply",
           "history", "move_steps", "read_changes", "reclaimable", "standing"]  # fmt: skip

ACTIONS = ("install", "decommission", "remove", "move")
"""What a change may do."""

COLUMNS = ("date", "ticket", "action", "assembly", "route", "tray_tier", "quantity", "cable",
           "to_route", "to_tray_tier")  # fmt: skip
"""The columns of a change log. Only ``date`` and ``action`` are needed in every row."""


@dataclass(frozen=True, slots=True)
class TrayChange:
    """One closed ticket's row: on ``date``, ``quantity`` cables of an ``assembly`` on a ``route``
    in one ``tray_tier`` had ``action`` done to them. ``cable`` names a single one by its id, and
    then the rest may be left out, except to install it. ``to_route`` and ``to_tray_tier`` are
    where a move takes them (the same as now where left out). ``row`` is its row in the file."""

    date: str
    action: str
    assembly: str = ""
    route: str = ""
    tray_tier: int | None = None
    quantity: int | None = None
    cable: str = ""
    to_route: str = ""
    to_tray_tier: int | None = None
    ticket: str = ""
    row: int = 0


@dataclass(frozen=True, slots=True)
class Refused:
    """A row of a log that was left out, and why (``reason``)."""

    row: int
    ticket: str
    reason: str

    def __str__(self) -> str:
        return f"Row {self.row}{f', ticket {self.ticket}' if self.ticket else ''}: {self.reason}"


@dataclass(frozen=True, slots=True)
class Applied:
    """What a log did: the ``records`` after it, the changes ``done`` in order, the rows
    ``refused``, and how many were ``skipped`` since the records already show that day."""

    records: TrayRecords
    done: tuple[TrayChange, ...]
    refused: tuple[Refused, ...]
    skipped: int = 0


@dataclass(frozen=True, slots=True)
class ChangeLog:
    """A log as it was read: its ``changes`` in the file's order, and the rows ``refused``."""

    changes: tuple[TrayChange, ...]
    refused: tuple[Refused, ...] = ()


def _day(text: str) -> str:
    """A date as ``2027-01-31``, from that or a full ISO 8601 time."""
    text = text.strip()
    try:
        return datetime.datetime.fromisoformat(text).date().isoformat()
    except ValueError:
        raise RoutingError(f"the date is written 2027-01-31, not {text or 'left out'}.") from None


def _whole(what: str, text: str) -> int | None:
    text = text.strip()
    if not text:
        return None
    if not (text.isascii() and text.isdigit()) or int(text) < 1:
        raise RoutingError(f"{what} is a whole number, 1 or more, not {text}.")
    return int(text)


def read_changes(text: str, columns: Mapping[str, str] | None = None) -> ChangeLog:
    """The changes of a CSV export, one a row, with a header row.

    Parameters
    ----------
    text
        The CSV text.
    columns
        What the export calls a column, by our name for it, where the two differ:
        ``{"ticket": "Change number"}``. Case and the spaces round a name don't matter, and
        columns that are neither are ignored.

    Returns
    -------
    ChangeLog
        The changes, and the rows that could not be read.

    Raises
    ------
    RoutingError
        There is no ``date`` or ``action`` column, or ``columns`` names one there is not.

    Examples
    --------
    >>> log = read_changes("Closed,action,cable\\n2027-02-01,remove,T-001\\n", {"date": "Closed"})
    >>> log.changes[0].date, log.changes[0].cable, log.changes[0].row
    ('2027-02-01', 'T-001', 2)
    """
    reader = csv.reader(io.StringIO(text.lstrip("\ufeff")))
    head = [h.strip().casefold() for h in next(reader, [])]
    for ours in columns or {}:
        if ours not in COLUMNS:
            raise RoutingError(f"There is no column {ours}; {_near(ours, COLUMNS)}")
    at: dict[str, int] = {}
    for ours in COLUMNS:
        name = (columns or {}).get(ours, ours).strip()
        if name.casefold() in head:
            at[ours] = head.index(name.casefold())
        elif ours in ("date", "action") or ours in (columns or {}):
            raise RoutingError(f"The change log has no column {name}.")
    changes, refused = [], []
    for cells in reader:
        row = reader.line_num
        if not any(c.strip() for c in cells):
            continue
        got = {k: cells[i].strip() if i < len(cells) else "" for k, i in at.items()}
        ticket = got.get("ticket", "")
        try:
            action = got["action"].casefold()
            if action not in ACTIONS:
                raise RoutingError(f"there is no action {got['action'] or 'given'}; it is one of "
                                   f"{', '.join(ACTIONS)}.")  # fmt: skip
            changes.append(TrayChange(
                _day(got["date"]), action, got.get("assembly", ""), got.get("route", ""),
                _whole("tray_tier", got.get("tray_tier", "")),
                _whole("quantity", got.get("quantity", "")), got.get("cable", ""),
                got.get("to_route", ""), _whole("to_tray_tier", got.get("to_tray_tier", "")),
                ticket, row))  # fmt: skip
        except RoutingError as e:
            refused.append(Refused(row, ticket, str(e)))
    return ChangeLog(tuple(changes), tuple(refused))


@dataclass
class _Row:
    """A row of cables with the name of its route, found where the row leaves it out (empty for
    one that stays inside its rack)."""

    cable: StudyCable
    route: str


class _Book:
    """The cables of some records while changes are made to them."""

    def __init__(self, records: TrayRecords, hall: Layout | None):
        known = _Known(records, layout_of(records, hall))
        cables, _ = known.cables()
        routes, named = _routes(records, cables, known.wrong)
        if known.wrong:
            raise RoutingError("\n".join(known.wrong[:20]))
        self.records = records
        self.given = {r.name for r in records.routes}
        self.routes = {r.name: r for r in routes}
        self.assemblies = known.names
        on = {i: name for (i, *_), name in zip(cables, named, strict=True)}
        self.rows = [_Row(c, on.get(i, "")) for i, c in enumerate(records.cables)]
        self.last = max((c.phase for c in records.cables), default=1)

    def look(self, what: str, name: str, names: Collection[str]) -> None:
        if name not in names:
            raise RoutingError(f"there is no {what} {name}; {_near(name, sorted(names))}")

    def named(self, x: TrayChange) -> _Row | None:
        """The row of the one cable a change names, checked against all else it says."""
        r = next((r for r in self.rows if r.cable.id == x.cable), None)
        if r is None:
            return None
        for what, says, has in (("a", x.assembly, r.cable.assembly), ("on route", x.route, r.route),
                                ("in tray tier", x.tray_tier, r.cable.tray_tier)):  # fmt: skip
            if says and says != has:
                raise RoutingError(f"cable {x.cable} is {what} {has}, not {says}.")
        return r

    def pick(self, x: TrayChange, *statuses: str) -> tuple[list[tuple[_Row, int]], int]:
        """The rows a change means, in the order of ``statuses``, each with how many of it, and
        how many it asks for beyond them."""
        if x.cable:
            r = self.named(x)
            if r is None:
                raise RoutingError(f"there is no cable {x.cable}.")
            if r.cable.status not in statuses:
                raise RoutingError(f"cable {x.cable} is {r.cable.status}, not "
                                   f"{' or '.join(statuses)}.")  # fmt: skip
            want = x.quantity or r.cable.quantity
            return [(r, min(want, r.cable.quantity))], max(0, want - r.cable.quantity)
        if not x.assembly or not x.route:
            raise RoutingError("give the cable, or its assembly and route.")
        if x.quantity is None:
            raise RoutingError("give the quantity.")
        self.look("assembly", x.assembly, self.assemblies)
        self.look("route", x.route, self.routes)
        out, want = [], x.quantity
        for status in statuses:
            here = [r for r in self.rows if r.route == x.route and r.cable.status == status
                    and r.cable.assembly == x.assembly
                    and r.cable.tray_tier == (x.tray_tier or 1)]  # fmt: skip
            loose = [r for r in here if not r.cable.id]
            if want < sum(r.cable.quantity for r in here):
                spare = sum(r.cable.quantity for r in loose)
                if want > spare:  # some of those with an id: which ones is not ours to say
                    ids = [r.cable.id for r in here if r.cable.id]
                    raise RoutingError(f"say which by their cable ids: {', '.join(ids[:8])}"
                                       f"{' and others' if len(ids) > 8 else ''}.")  # fmt: skip
                here = loose
            for r in here:
                n = min(want, r.cable.quantity)
                if n:
                    out.append((r, n))
                    want -= n
        return out, want

    def turn(self, picked: list[tuple[_Row, int]], **to: Any) -> None:
        """Change ``picked`` cables, each row split where only some of it does."""
        for r, n in picked:
            new = _Row(replace(r.cable, quantity=n, **to), r.route)
            if "route" in to:
                new.route = to["route"]
                new.cable = replace(new.cable, route=new.route if new.route in self.given else "")
            at = self.rows.index(r)
            left = r.cable.quantity - n
            rest = [_Row(replace(r.cable, quantity=left), r.route)] if left else []
            self.rows[at : at + 1] = [*rest, new]

    def enough(self, x: TrayChange, over: int, *statuses: str) -> None:
        if over:
            have = (x.quantity or 0) - over
            raise RoutingError(f"route {x.route} has {have} {' or '.join(statuses)} of "
                               f"{x.assembly} in tray tier {x.tray_tier or 1}, not "
                               f"{x.quantity}.")  # fmt: skip

    def install(self, x: TrayChange) -> None:
        if x.cable and self.named(x) is None:
            picked: list[tuple[_Row, int]] = []
            over = x.quantity or 1
            if over > 1:
                raise RoutingError(f"cable {x.cable} is one cable, not {over}.")
            if not x.assembly or not x.route:
                raise RoutingError(f"there is no cable {x.cable} yet: give its assembly and route.")
            self.look("assembly", x.assembly, self.assemblies)
            self.look("route", x.route, self.routes)
        else:
            picked, over = self.pick(x, "planned")
            if x.cable and over:
                raise RoutingError(f"cable {x.cable} is one cable, not {x.quantity}.")
        self.turn(picked, status="active")
        if over:
            r = self.routes[x.route]
            new = StudyCable(x.assembly, StudyEnd(rack=r.a), StudyEnd(rack=r.b), x.cable, over,
                             x.route if x.route in self.given else "", x.tray_tier or 1,
                             self.last)  # fmt: skip
            self.rows.append(_Row(new, x.route))

    def decommission(self, x: TrayChange) -> None:
        picked, over = self.pick(x, "active")
        self.enough(x, over, "active")
        self.turn(picked, status="decommissioning")

    def remove(self, x: TrayChange) -> None:
        picked, over = self.pick(x, "decommissioning", "active")
        self.enough(x, over, "decommissioning", "active")
        self.turn(picked, status="removed")

    def moved(self, x: TrayChange) -> tuple[list[tuple[_Row, int]], str, int]:
        """The cables a move takes, and the route and tray tier it takes them to."""
        picked, over = self.pick(x, "active")
        self.enough(x, over, "active")
        r = picked[0][0]
        route, tier = x.to_route or r.route, x.to_tray_tier or r.cable.tray_tier
        if (route, tier) == (r.route, r.cable.tray_tier):
            raise RoutingError("a move needs another to_route or to_tray_tier.")
        self.look("route", route, self.routes)
        one, two = self.routes[r.route], self.routes[route]
        if {one.a, one.b} != {two.a, two.b}:
            raise RoutingError(f"route {route} does not join the racks route {r.route} does.")
        return picked, route, tier

    def move(self, x: TrayChange) -> None:
        picked, route, tier = self.moved(x)
        self.turn(picked, route=route, tray_tier=tier)

    def close(self, as_of: str) -> TrayRecords:
        """The records as they are now, rows alike but for their quantity made one."""
        out: dict[object, StudyCable] = {}
        for i, r in enumerate(self.rows):
            c = r.cable
            k: object = i if c.id or c.a.ports or c.b.ports else replace(c, quantity=1)
            out[k] = replace(c, quantity=out[k].quantity + c.quantity) if k in out else c
        routes = tuple(self._room(r) for r in self.records.routes)
        return replace(self.records, cables=tuple(out.values()), routes=routes, as_of=as_of)

    def _room(self, r: StudyRoute) -> StudyRoute:
        """A route with as many tray tiers as its cables now use."""
        if r.tray_tiers is None:
            return r
        used = max((x.cable.tray_tier for x in self.rows
                    if x.route == r.name and x.cable.status != "removed"), default=1)  # fmt: skip
        return replace(r, tray_tiers=max(used, r.tray_tiers))


def apply(records: TrayRecords, changes: ChangeLog | Iterable[TrayChange], *, through: str = "",
          hall: Layout | None = None) -> Applied:  # fmt: skip
    """Carry a log of changes into the records.

    Parameters
    ----------
    records
        The records as designed, or as an earlier log left them.
    changes
        The log, or any changes. They are taken by date.
    through
        The last day to apply, as ``2027-01-31``; the log's last day when left out.
    hall
        The layout the racks and trays come from, as for ``tray_records.run``.

    Returns
    -------
    Applied
        The records after it, and what became of every row.

    Raises
    ------
    RoutingError
        The records do not hold together, or already show a day after ``through``.
    """
    log = changes if isinstance(changes, ChangeLog) else ChangeLog(tuple(changes))
    end = _day(through) if through else ""
    if end and records.as_of > end:
        raise RoutingError(f"These records are up to date to {records.as_of}, so they can't show "
                           f"{end}: apply the log to an earlier copy.")  # fmt: skip
    book = _Book(records, hall)
    done, refused, skipped = [], list(log.refused), 0
    last = records.as_of
    for x in sorted(log.changes, key=lambda x: x.date):
        if end and x.date > end:
            break
        if records.as_of and x.date <= records.as_of:
            skipped += 1
            continue
        last = max(last, x.date)
        try:
            if x.action not in ACTIONS:
                raise RoutingError(f"there is no action {x.action}.")
            getattr(book, x.action)(x)
        except RoutingError as e:
            refused.append(Refused(x.row, x.ticket, str(e)))
        else:
            done.append(x)
    return Applied(book.close(end or last), tuple(done),
                   tuple(sorted(refused, key=lambda r: r.row)), skipped)  # fmt: skip


def standing(records: TrayRecords, hall: Layout | None = None) -> TrayRecords:
    """Only what is in the trays: the active cables and those decommissioned but not yet pulled,
    all of one phase. A coil stays as long as cables of its assembly, route, tray tier and phase
    do; ``notes`` counts what was left out.

    >>> from ictdesign.routing.tray_records import example
    >>> r = example()
    >>> later = [replace(c, status="planned") if c.phase > 1 else c for c in r.cables]
    >>> now = standing(replace(r, cables=tuple(later)))
    >>> sum(c.quantity for c in now.cables), now.notes
    (288, ('584 cables still planned left out.', '2 coils left out: their cables are not there.'))
    """
    book = _Book(records, hall)
    there = [r for r in book.rows if r.cable.status in ("active", "decommissioning")]
    on = {(r.cable.assembly, r.route, r.cable.tray_tier, r.cable.phase) for r in there}
    coils = [c for c in records.coils if (c.assembly, c.route, c.tray_tier, c.phase) in on]
    notes = list(records.notes)
    planned = sum(c.quantity for c in records.cables if c.status == "planned")
    gone = sum(c.quantity for c in records.coils) - sum(c.quantity for c in coils)
    if planned:
        notes.append(f"{planned:,} cable{'s' * (planned > 1)} still planned left out.")
    if gone:
        notes.append(f"{gone:,} coil{'s' * (gone > 1)} left out: their cables are not there.")
    return replace(records, cables=tuple(replace(r.cable, phase=1) for r in there),
                   coils=tuple(replace(c, phase=1) for c in coils), notes=tuple(notes))  # fmt: skip


def _fills(records: TrayRecords, hall: Layout | None) -> dict[tuple[str, int], TierFill]:
    """The fill of every tray tier that what is standing uses."""
    now = standing(records, hall)
    if not now.cables:
        return {}
    return {(f.pathway, f.tier): f for f in run(now, hall).study.fills()}


def history(records: TrayRecords, changes: ChangeLog | Iterable[TrayChange],
            dates: Sequence[str] = (), *,
            hall: Layout | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """The trays as they stood at the end of each date: a row for each tray tier in use, with its
    ``cables``, ``fill_pct``, ``limit_pct`` and ``status`` at its worst stretch.

    Parameters
    ----------
    records
        The records the log starts from.
    changes
        The log.
    dates
        The days to show; every day something changed when left out.
    hall
        The layout the racks and trays come from, as for ``tray_records.run``.

    Returns
    -------
    list of dict
        The rows, by date, pathway and tray tier.
    """
    log = changes if isinstance(changes, ChangeLog) else ChangeLog(tuple(changes))
    days = sorted({_day(d) for d in dates}
                  or {x.date for x in log.changes if x.date > records.as_of})  # fmt: skip
    out = []
    now = records
    for d in days:
        now = apply(now, log, through=d, hall=hall).records
        for (pathway, tier), f in _fills(now, hall).items():
            out.append({"date": d, "pathway": pathway, "tray_tier": tier, "cables": f.cables,
                        "fill_pct": f.fill_pct, "limit_pct": f.limit_pct,
                        "status": f.status})  # fmt: skip
    return out


def move_steps(records: TrayRecords, change: TrayChange, *,
               hall: Layout | None = None) -> list[dict[str, Any]]:  # fmt: skip
    """The trays a move touches, before it, with the old and the new cables both in place, and
    after the old ones are out.

    Parameters
    ----------
    records
        The records as they stand.
    change
        The move.
    hall
        The layout the racks and trays come from, as for ``tray_records.run``.

    Returns
    -------
    list of dict
        A row for each tray tier whose fill changes: ``before_pct``, ``both_pct``, ``after_pct``
        and ``limit_pct``, with the ``status`` while both are in.

    Raises
    ------
    RoutingError
        The change is not a move, or names cables, a route or a tray tier that do not fit.
    """
    if change.action != "move":
        raise RoutingError(f"Only a move has two cables in place at once, not {change.action}.")
    book = _Book(records, hall)
    picked, route, tier = book.moved(change)
    extra = [_Row(replace(r.cable, id="", quantity=n, tray_tier=tier,
                          a=replace(r.cable.a, ports=()), b=replace(r.cable.b, ports=()),
                          route=route if route in book.given else ""), route)
             for r, n in picked]  # fmt: skip
    book.rows += extra
    both = _fills(book.close(records.as_of), hall)
    before = _fills(records, hall)
    after = _fills(apply(replace(records, as_of=""), [change], hall=hall).records, hall)

    def pct(fills: dict[tuple[str, int], TierFill], k: tuple[str, int]) -> float:
        return fills[k].fill_pct if k in fills else 0.0

    return [{"pathway": k[0], "tray_tier": k[1], "before_pct": pct(before, k),
             "both_pct": f.fill_pct, "after_pct": pct(after, k), "limit_pct": f.limit_pct,
             "status": f.status} for k, f in sorted(both.items())
            if len({pct(before, k), f.fill_pct, pct(after, k)}) > 1]  # fmt: skip


def _coils(piles: Iterable[CoilPile]) -> dict[tuple[str, int], float]:
    """The most fill a pile of coils takes in each tray tier."""
    out: dict[tuple[str, int], float] = {}
    for p in piles:
        k = (p.pathway, p.tier)
        out[k] = max(out.get(k, 0.0), p.coils_pct)
    return out


def reclaimable(records: TrayRecords, *, hall: Layout | None = None) -> list[dict[str, Any]]:
    """What each tray tier in use could gain, the fullest against its limit first.

    Parameters
    ----------
    records
        The records as they stand.
    hall
        The layout the racks and trays come from, as for ``tray_records.run``.

    Returns
    -------
    list of dict
        A row for each: its ``fill_pct`` and ``limit_pct`` at its worst stretch; ``pulled_pct``,
        the fill once every decommissioned cable is out; ``coils_pct``, the fill its largest pile
        of coils takes where it lies; and ``shared_pct``, the fill once those cables are out and
        each route's are spread evenly over its tray tiers.
    """
    now = standing(records, hall)
    if not now.cables:
        return []
    case = run(now, hall)
    left = replace(now, cables=tuple(c for c in now.cables if c.status == "active"), coils=())
    pulled: dict[tuple[str, int], float] = {}
    shared: dict[tuple[str, int], float] = {}
    if left.cables:
        # the tray tiers there are now, whatever the cables left behind still use
        tiers = case.study.tiers
        study = run(left, hall).study
        study = replace(study, tiers={r: tiers.get(r, n) for r, n in study.tiers.items()})
        pulled = {(f.pathway, f.tier): f.fill_pct for f in study.fills()}
        shared = {(f.pathway, f.tier): f.fill_pct for f in study.spread().fills()}
    coils = _coils(case.piles)
    fills = sorted(case.study.fills(), key=lambda f: -f.fill_pct / (f.limit_pct or 100.0))
    return [{"pathway": f.pathway, "tray_tier": f.tier, "fill_pct": f.fill_pct,
             "limit_pct": f.limit_pct, "pulled_pct": pulled.get((f.pathway, f.tier), 0.0),
             "coils_pct": round(coils.get((f.pathway, f.tier), 0.0), 2),
             "shared_pct": shared.get((f.pathway, f.tier), 0.0)}
            for f in fills]  # fmt: skip
