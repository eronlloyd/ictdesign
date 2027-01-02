"""Things to settle in a design, each linked to what it is about: one list for failed checks,
checklist questions, decisions and punch items.

An ``Item`` is linked to parts of the model, requirements of a specification, drawing sheets,
rules, markups or files. A ``Tracker`` holds the items of one design, as one record
(``ictdesign.serialize``, format ``ictdesign.tracker``) kept in the design's ``.ict`` file beside
it. It is never part of the design: closing an item changes nothing in it.

Every edit gives a new tracker, and what happened is only ever added to. An item's title, status,
owner, due date and links are what its ``log`` of events says, so the history can't disagree with
them:

>>> from ictdesign.design import Design, add_rack
>>> design = add_rack(Design("TR-1"), "R1", "generic-2-post-45u")
>>> here = subjects(design)
>>> t = add(Tracker(), "Is there room to open the door of R1?", [("part", "rack:R1")], here,
...         on="2027-01-12", by="A. Sample", owner="B. Example", due="2027-01-19")
>>> t = record(t, 1, here, on="2027-01-14", by="B. Example", status="closed",
...            note="It opens in 600 mm.")
>>> print(t)
No.  Status  Owner       Due         About    Item
1    closed  B. Example  2027-01-19  rack:R1  Is there room to open the door of R1?
>>> [(e.on, e.status) for e in t[1].log]
[('2027-01-12', 'open'), ('2027-01-14', 'closed')]

``subjects`` is everything in a design that a link can point at, each with a mark of what it is
now. A link keeps the mark of the day it was made or its item was settled, so ``check`` finds the
settled items whose subject has changed since:

>>> later = subjects(add_rack(Design("TR-1"), "R1", "generic-4-post-42u"))
>>> [p.message for p in check(t, later)]
['Item 1 was closed on 2027-01-14, and rack:R1 has changed since.']

``sync`` brings in what ``design_validation.validate`` found. Each finding is raised once. When its
check passes the item is marked ``done``, and a person closes it.

People are names as typed: who somebody is, and what they may do, is for the program around this
one to know. This module is provisional: names may change before it is released.
"""

from __future__ import annotations

import csv
import hashlib
import io
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import date, datetime
from typing import TYPE_CHECKING, Any, Literal, get_args

from . import serialize
from .errors import ICTDesignError
from .problems import Problem

if TYPE_CHECKING:
    from .design_validation import Result, Validation
    from .draw.sheets import Sheet, SheetSet, Table
    from .provisions import Document, Provision

__all__ = ["ITEM_KINDS", "LINK_KINDS", "SETTLED", "STATUSES", "About", "Event", "Item", "ItemKind",
           "Link", "LinkKind", "Origin", "Status", "Subjects", "Synced", "Tracker",
           "TrackingError", "add", "check", "file_link", "mark", "record", "schedule", "subjects",
           "sync"]  # fmt: skip

Status = Literal["open", "waiting", "done", "closed", "declined"]
STATUSES: tuple[Status, ...] = get_args(Status)
"""How far an item is, in the words of ``markups.design``: ``open``, ``waiting`` for an answer,
``done`` as whoever did the work or a check says, ``closed`` as a person agrees, or ``declined``."""
SETTLED = ("closed", "declined")
"""The statuses that need nothing more from anyone."""
ItemKind = Literal["task", "finding", "question", "decision", "punch"]
ITEM_KINDS: tuple[ItemKind, ...] = get_args(ItemKind)
"""What an item is: a ``task``, a ``finding`` of a check, a ``question`` for a person to judge, a
``decision`` to make, or something to put right on site (``punch``)."""
LinkKind = Literal["part", "spec", "sheet", "rule", "markup", "file"]
LINK_KINDS: tuple[LinkKind, ...] = get_args(LinkKind)
"""What a link can point at: a ``part`` of the model by its key (``spaces.keys``), a requirement of
a ``spec``, a ``sheet`` by its number, a ``rule`` by a provision's id, a ``markup`` by its number or
a ``file`` by its path."""


class TrackingError(ICTDesignError):
    """An item that can't be: a link to something that isn't there, or a date that isn't one."""


# --- the record ----------------------------------------------------------------------------------


def _day(text: str, what: str, *, time: bool = False) -> None:
    try:
        if time and len(text) > 10:
            datetime.fromisoformat(text)
        if date.fromisoformat(text[:10]).isoformat() == (text[:10] if time else text):
            return
    except ValueError:
        pass
    raise TrackingError(f"{what} is a date such as 2027-01-15, not “{text}”.")


@dataclass(frozen=True, slots=True)
class Link:
    """What an item is about: its ``kind``, its id there (``to``), and a ``mark`` of what it was
    when it was linked. An empty mark says that there was no such thing."""

    kind: LinkKind
    to: str
    mark: str = ""

    def __str__(self) -> str:
        return f"{self.kind} {self.to}" if self.kind in ("sheet", "markup") else self.to


@dataclass(frozen=True, slots=True, kw_only=True)
class Event:
    """Something that happened to an item: when (``on``, as ISO 8601) and ``by`` whom, with only
    what changed. ``title``, ``status``, ``owner``, ``due`` and the ``links`` are None when they
    stay as they were; an empty owner or due date takes it away. ``note`` says why, and
    ``evidence`` has files that show it."""

    on: str
    by: str
    title: str | None = None
    status: Status | None = None
    owner: str | None = None
    due: str | None = None
    links: tuple[Link, ...] | None = None
    note: str = ""
    evidence: tuple[Link, ...] = ()

    def __post_init__(self) -> None:
        _day(self.on, "When something happened", time=True)
        if not self.by.strip():
            raise TrackingError("An event says who did it.")
        if self.due:
            _day(self.due, "When an item is due")
        if self.title is not None and (not self.title.strip() or len(self.title.splitlines()) > 1):
            raise TrackingError("An item's title is one line of text.")
        if any(x.kind != "file" for x in self.evidence):
            raise TrackingError("Evidence is a file: link an item to anything else.")


@dataclass(frozen=True, slots=True)
class Origin:
    """The finding that raised an item: the ``rule`` that failed, what it failed ``about``, the
    ``part`` of the package it was run on and the problem's ``kind``, as in a
    ``design_validation.Result``."""

    rule: str
    about: tuple[str, ...] = ()
    part: str = ""
    kind: str = ""


@dataclass(frozen=True, slots=True)
class Item:
    """One thing to settle, by its ``number`` in the design. Its ``log`` has what happened to it,
    the oldest first, and everything else about it is worked out from that. ``origin`` is the
    finding that raised it, when a check did."""

    number: int
    log: tuple[Event, ...]
    kind: ItemKind = "task"
    origin: Origin | None = None

    def __post_init__(self) -> None:
        if self.number < 1:
            raise TrackingError("Items are numbered from 1.")
        if not self.log or self.log[0].title is None or self.log[0].status is None:
            raise TrackingError(f"Item {self.number}'s first event needs a title and a status.")

    def _last(self, name: str) -> Any:
        return next((v for e in reversed(self.log) if (v := getattr(e, name)) is not None), None)

    @property
    def title(self) -> str:
        """What has to be settled."""
        return self._last("title") or ""

    @property
    def status(self) -> Status:
        """How far it is: one of ``STATUSES``."""
        found: Status = self._last("status")
        return found

    @property
    def open(self) -> bool:
        """False once it is closed or declined."""
        return self.status not in SETTLED

    @property
    def owner(self) -> str:
        """Who deals with it, or ``""``."""
        return self._last("owner") or ""

    @property
    def due(self) -> str:
        """The day it is due, or ``""``."""
        return self._last("due") or ""

    @property
    def links(self) -> tuple[Link, ...]:
        """What it is about."""
        return self._last("links") or ()

    @property
    def evidence(self) -> tuple[Link, ...]:
        """Every file handed in for it, the oldest first."""
        return tuple(x for e in self.log for x in e.evidence)

    def overdue(self, on: str) -> bool:
        """Whether it is open, and still not done after its due date.

        Parameters
        ----------
        on
            The day to look from, such as ``"2027-01-15"``.

        Returns
        -------
        bool
            True when it is late.
        """
        _day(on, "The day to look from", time=True)
        return bool(self.due) and self.status in ("open", "waiting") and self.due < on[:10]


@dataclass(frozen=True, slots=True)
class Tracker:
    """The ``items`` of one design, open and settled. ``add``, ``record`` and ``sync`` give a new
    one; nothing is ever taken out, so a number always means the same item."""

    items: tuple[Item, ...] = ()

    def __post_init__(self) -> None:
        numbers = [i.number for i in self.items]
        if twice := sorted({n for n in numbers if numbers.count(n) > 1}):
            raise TrackingError(f"Two items are number {twice[0]}.")

    def __getitem__(self, number: int) -> Item:
        for i in self.items:
            if i.number == number:
                return i
        raise TrackingError(f"There is no item {number}.")

    def about(self, kind: LinkKind, to: str) -> list[Item]:
        """The items linked to one thing, such as everything about a rack or a sheet.

        Parameters
        ----------
        kind
            One of ``LINK_KINDS``.
        to
            Its id.

        Returns
        -------
        list[Item]
            The items, settled ones too.
        """
        return [i for i in self.items if any((x.kind, x.to) == (kind, to) for x in i.links)]

    def csv(self) -> str:
        """Every item as CSV, a row each, with who raised it and its last note.

        Returns
        -------
        str
            The CSV, with a header.
        """
        buf = io.StringIO()
        w = csv.writer(buf, lineterminator="\n")
        w.writerow(("Number", "Kind", "Status", "Item", "Owner", "Due", "About", "Raised on",
                    "Raised by", "Last change", "Note", "Evidence", "Rule"))  # fmt: skip
        for i in self.items:
            first, last = i.log[0], i.log[-1]
            about = "; ".join(f"{x.kind} {x.to}" for x in i.links)
            note = next((e.note for e in reversed(i.log) if e.note), "")
            w.writerow((i.number, i.kind, i.status, i.title, i.owner, i.due, about, first.on,
                        first.by, last.on, note, "; ".join(x.to for x in i.evidence),
                        i.origin.rule if i.origin else ""))  # fmt: skip
        return buf.getvalue()

    def __str__(self) -> str:
        rows = [("No.", "Status", "Owner", "Due", "About", "Item")]
        rows += [(str(i.number), i.status, i.owner or "-", i.due or "-", _about(i) or "-", i.title)
                 for i in self.items]  # fmt: skip
        wide = [max(len(r[c]) for r in rows) for c in range(5)] + [0]
        return "\n".join("  ".join(v.ljust(w) for v, w in zip(r, wide, strict=True)).rstrip()
                         for r in rows)  # fmt: skip


def _about(item: Item) -> str:
    return ", ".join(map(str, item.links))


# --- what a link can point at --------------------------------------------------------------------


def mark(data: Any) -> str:
    """A mark of what something is: the same data gives the same mark, and other data another.

    Parameters
    ----------
    data
        Plain data, or a file's bytes.

    Returns
    -------
    str
        A SHA-256 in hex.

    Examples
    --------
    >>> mark({"width_mm": 600}) == mark({"width_mm": 600.0}), mark([1]) == mark([2])
    (True, False)
    """
    return hashlib.sha256(data).hexdigest() if isinstance(data, bytes) else serialize.digest(data)


@dataclass(frozen=True, slots=True)
class Subjects:
    """What a link can point at, as ``subjects`` finds it: the ``marks`` of everything there, by
    kind and then by id. A kind that isn't here wasn't looked at, so a link to one is neither
    checked nor reported as gone."""

    marks: Mapping[LinkKind, Mapping[str, str]] = field(default_factory=dict)

    def adding(self, kind: LinkKind, things: Mapping[str, Any]) -> Subjects:
        """These and more of one kind, for what the library doesn't read itself, such as the
        requirements of a specification.

        Parameters
        ----------
        kind
            One of ``LINK_KINDS``.
        things
            Each thing's text or plain data, or a file's bytes, by its id.

        Returns
        -------
        Subjects
            All of them.

        Examples
        --------
        >>> both = Subjects().adding("spec", {"27 11 00/RK-2": "Keep 1,000 mm clear in front."})
        >>> both.link("spec", "27 11 00/RK-2").to
        '27 11 00/RK-2'
        """
        if kind not in LINK_KINDS:
            raise TrackingError(f"“{kind}” is not a kind of link: use {', '.join(LINK_KINDS)}.")
        more = {to: mark(data) for to, data in things.items()}
        return Subjects({**self.marks, kind: {**self.marks.get(kind, {}), **more}})

    def link(self, kind: LinkKind, to: str) -> Link:
        """A link to one of these, with its mark.

        Parameters
        ----------
        kind
            One of ``LINK_KINDS``.
        to
            Its id.

        Returns
        -------
        Link
            The link.

        Raises
        ------
        TrackingError
            There is no such thing here.
        """
        if kind not in LINK_KINDS:
            raise TrackingError(f"“{kind}” is not a kind of link: use {', '.join(LINK_KINDS)}.")
        if kind not in self.marks:
            raise TrackingError(f"There are no {kind}s here to link to: give them to subjects, or "
                                "add them with Subjects.adding.")  # fmt: skip
        if to not in self.marks[kind]:
            from difflib import get_close_matches

            near = get_close_matches(to, self.marks[kind], 3, 0.6)
            hint = f" Did you mean {' or '.join(near)}?" if near else ""
            raise TrackingError(f"There is no {kind} “{to}” to link to.{hint}")
        return Link(kind, to, self.marks[kind][to])

    def _again(self, links: Iterable[Link]) -> tuple[Link, ...]:
        """The links with a mark of what they point at now; a kind not looked at keeps its own."""
        return tuple(replace(x, mark=self.marks[x.kind].get(x.to, "")) if x.kind in self.marks
                     else x for x in links)  # fmt: skip


def subjects(design: Any, *, sheets: SheetSet | None = None,
             rules: Iterable[Document] = ()) -> Subjects:  # fmt: skip
    """Everything in a design that an item can be linked to, each with a mark of what it is now.

    A rack's mark is of its type and where it stands; its devices have marks of their own. Moving a
    part by any distance changes its mark. A sheet's is of its title, notes and views, and not of
    its tables, so that a schedule of open items doesn't change the sheet it is on.

    Parameters
    ----------
    design
        The design: a ``package.Package``, a floor layout, a design's racks or a room plan. Of a
        package, its markups and files are here too.
    sheets
        The drawing set, to link to its sheets.
    rules
        The rules given to ``design_validation.validate``, to link to these and to the library's
        own checklists.

    Returns
    -------
    Subjects
        What a link can point at.

    Examples
    --------
    >>> from ictdesign.design import Design, add_rack
    >>> here = subjects(add_rack(Design("TR-1"), "R1", "generic-2-post-45u"))
    >>> list(here.marks["part"])
    ['rack:R1']
    """
    from . import package as pk

    whole = design if isinstance(design, pk.Package) else None
    parts: dict[str, list[Any]] = {}
    marks: dict[LinkKind, dict[str, str]] = {"part": {}}
    for r in whole.records.values() if whole else (design,):
        for key, data in _parts(r).items():
            parts.setdefault(key, []).append(data)
    marks["part"] = {key: mark(data) for key, data in parts.items()}
    if whole:
        marks["file"] = {path: mark(data) for path, data in whole.files.items()
                         if not path.startswith(pk.VERSIONS)}  # fmt: skip
        found = whole.only("markups")
        marks["markup"] = {
            str(m.number): mark({**serialize._encode(m), "revision": None})
            for m in (found.markups if found else ())
        }
    if sheets is not None:
        marks["sheet"] = {s.number: mark(_sheet(s)) for s in sheets.sheets}
    if documents := list(rules):
        from .audit import checklist
        from .design_validation import CHECKLISTS

        marks["rule"] = {
            p.id: mark(_rule(p))
            for d in (*(checklist(slug) for slug in CHECKLISTS), *documents)
            for p in d.walk()
        }
    return Subjects(marks)


def _parts(record: Any) -> dict[str, Any]:
    """The data of each part in one record, by the key that ``spaces.keys`` gives it."""
    from .design import Design
    from .spaces.floor import Layout
    from .spaces.placing import RoomPlan, positions

    out: dict[str, Any] = {}
    if isinstance(record, Layout):
        from .spaces.layout_edits import records

        out.update(records(record))
    elif isinstance(record, Design):
        from .spaces.keys import device_key

        out |= {f"space:{s.name}": serialize._encode(s) for s in record.spaces}
        for r in record.racks:
            key = f"rack:{r.name}"
            out[key] = serialize._encode(replace(r, devices=()))
            for d in r.devices:
                # a reference has no type to read a slug from, so an unnamed device is skipped
                if d.name:
                    out[device_key(key, d)] = [key, serialize._encode(d)]  # type: ignore[arg-type]
    elif isinstance(record, RoomPlan):
        at = positions(record)
        kinds = {"rack": "rack", "tray": "pathway"}
        for i in record.items:
            out[f"{kinds.get(i.kind, 'keepout')}:{i.name}"] = [serialize._encode(i), at[i.name]]
        out |= {f"keepout:{d.name}": serialize._encode(d) for d in record.doors}
    return out


def _sheet(s: Sheet) -> list[Any]:
    from .draw.store import content_hash

    views = [[v.title, v.number, getattr(v.scale, "label", v.scale), v.crop, v.turn_deg,
              content_hash(v.drawing)] for v in s.views]  # fmt: skip
    return [s.title, s.notes, views]


def _rule(p: Provision) -> list[Any]:
    """What a rule asks for, and not who wrote or reviewed its row."""
    says = ("kind", "summary", "applies_when", "check", "exceptions", "except_when")
    about = ("status", "extracted_by", "validated_by", "note")
    values = [{k: v for k, v in serialize._encode(x).items() if k not in about} for x in p.values]
    return [*(getattr(p, name) for name in says), values]


def file_link(name: str, data: bytes) -> Link:
    """A link to a file that isn't in the design's package, such as a report kept elsewhere.

    Parameters
    ----------
    name
        What it is called. Its folder isn't needed, and may say more than you mean to.
    data
        What is in it, which only a mark of is kept.

    Returns
    -------
    Link
        The link, for an item's ``evidence`` or for what it is about.
    """
    return Link("file", name, mark(data))


# --- edits ---------------------------------------------------------------------------------------

type About = Iterable[tuple[LinkKind, str] | Link]
"""What to link to: a kind and an id for each, or a ``Link`` made already."""


def _links(about: About, known: Subjects | None) -> tuple[Link, ...]:
    out: list[Link] = []
    for x in about:
        if not isinstance(x, Link):
            if known is None:
                raise TrackingError("A link needs to know what there is: give it subjects(design).")
            x = known.link(*x)
        if (x.kind, x.to) not in {(y.kind, y.to) for y in out}:
            out.append(x)
    return tuple(out)


def add(t: Tracker, title: str, about: About = (), known: Subjects | None = None, *, on: str,
        by: str, owner: str = "", due: str = "", note: str = "",
        kind: ItemKind = "task") -> Tracker:  # fmt: skip
    """The tracker with one more open item, which gets the next number.

    Parameters
    ----------
    t
        The tracker.
    title
        What has to be settled, in one line.
    about
        What it is about, as pairs such as ``("part", "rack:R1")`` or ``("sheet", "T-201")``.
    known
        What a link can point at, from ``subjects``.
    on
        The day, as ISO 8601. The library never looks at the clock.
    by
        Who raises it.
    owner
        Who deals with it.
    due
        The day it is due, such as ``"2027-01-19"``.
    note
        More about it.
    kind
        One of ``ITEM_KINDS``.

    Returns
    -------
    Tracker
        The new tracker.

    Raises
    ------
    TrackingError
        A link points at something that isn't there, or a date isn't one.
    """
    if kind not in ITEM_KINDS:
        raise TrackingError(f"“{kind}” is not a kind of item: use {', '.join(ITEM_KINDS)}.")
    event = Event(on=on, by=by, title=title, status="open", owner=owner or None, due=due or None,
                  links=_links(about, known) or None, note=note)  # fmt: skip
    return _plus(t, event, kind, None)


def _plus(t: Tracker, event: Event, kind: ItemKind, origin: Origin | None) -> Tracker:
    number = max((i.number for i in t.items), default=0) + 1
    return Tracker((*t.items, Item(number, (event,), kind, origin)))


def _happened(t: Tracker, number: int, event: Event) -> Tracker:
    return Tracker(tuple(replace(i, log=(*i.log, event)) if i.number == number else i
                         for i in t.items))  # fmt: skip


def record(t: Tracker, number: int, known: Subjects | None = None, *, on: str, by: str,
           status: Status | None = None, owner: str | None = None, due: str | None = None,
           title: str | None = None, about: About | None = None, note: str = "",
           evidence: About = ()) -> Tracker:  # fmt: skip
    """The tracker with one more event on an item. Only what is given changes.

    Closing or declining an item marks what it is about as it is now, and ``check`` reports what
    changes after that. To keep an item closed after such a change, close it again.

    Parameters
    ----------
    t
        The tracker.
    number
        The item's number.
    known
        What a link can point at, from ``subjects``. Needed to settle an item that has links, and
        to give it others.
    on
        When it happened, as ISO 8601.
    by
        Who did it.
    status
        One of ``STATUSES``.
    owner
        Who deals with it now; ``""`` for nobody.
    due
        The day it is due now; ``""`` for none.
    title
        The item in other words.
    about
        Everything it is about now, in place of what it was about, such as a part that got another
        name.
    note
        Why, or what was done.
    evidence
        Files that show it: ``("file", path)`` for one in the design's package, or a ``file_link``.

    Returns
    -------
    Tracker
        The new tracker.

    Raises
    ------
    TrackingError
        There is no such item, or what is given can't be.
    """
    item = t[number]
    if status is not None and status not in STATUSES:
        raise TrackingError(f"“{status}” is not a status: use {', '.join(STATUSES)}.")
    links = None if about is None else _links(about, known)
    if status in SETTLED and links is None and item.links:
        if known is None:
            raise TrackingError(f"Item {number} has links: give subjects(design), so that what it "
                                "is about can be marked as it is now.")  # fmt: skip
        links = known._again(item.links)
    return _happened(t, number, Event(
        on=on, by=by, title=title, status=status, owner=owner, due=due, links=links, note=note,
        evidence=_links(evidence, known)))  # fmt: skip


# --- what the checks found -----------------------------------------------------------------------


@dataclass(frozen=True, slots=True)
class Synced:
    """The new ``tracker`` after a ``sync``, and the numbers of the items it ``raised``, those open
    ``again`` because their finding came back, and those marked ``done``."""

    tracker: Tracker
    raised: tuple[int, ...] = ()
    again: tuple[int, ...] = ()
    done: tuple[int, ...] = ()

    def __str__(self) -> str:
        said = (("raised", self.raised), ("open again", self.again), ("done", self.done))
        return "; ".join(f"{word}: {', '.join(map(str, n)) or 'none'}" for word, n in said)


def sync(t: Tracker, found: Validation, known: Subjects, *, on: str, by: str = "ictdesign",
         warnings: bool = True) -> Synced:  # fmt: skip
    """Bring in what a validation of the design found.

    * A failure is raised once, as an item linked to the parts it names and, when ``known`` has the
      rules, to its rule. A checklist's failure is an item for each part that misses it.
    * An item whose failure is gone is marked ``done``, for a person to close. One whose rule
      wasn't run this time, or can't be answered, stays as it is.
    * An item that was done or closed is ``open`` again when its failure is found again. One that
      was ``declined`` stays so: that is how a person accepts a failure.

    Parameters
    ----------
    t
        The tracker.
    found
        What ``design_validation.validate`` gave. Validate the same thing each time, the whole
        package or one record of it, since a finding is known by the record it was found in.
    known
        What a link can point at, from ``subjects`` of the same design.
    on
        The day, as ISO 8601.
    by
        What to call who did it.
    warnings
        False raises items for errors only.

    Returns
    -------
    Synced
        The new tracker, and what changed in it.

    Examples
    --------
    >>> from ictdesign.design_validation import validate
    >>> from ictdesign.spaces.bonding import Busbar
    >>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
    >>> layout = Layout(Floor("L1", rect(0, 0, 9000, 6000)))
    >>> layout.spaces.append(Space("telecommunications-room", "TR-1", rect(0, 0, 4000, 3000)))
    >>> first = sync(Tracker(), validate(layout), subjects(layout), on="2027-01-12")
    >>> print(first)
    raised: 1, 2, 3; open again: none; done: none
    >>> first.tracker[2].title
    'Each telecommunications room has a telecommunications busbar: not TR-1.'
    >>> layout.bonding.append(Busbar("SBB-1", 3800, 200, role="SBB", space="TR-1"))
    >>> second = sync(first.tracker, validate(layout), subjects(layout), on="2027-01-14")
    >>> second.done, second.tracker[2].status
    ((2,), 'done')
    """
    ran: dict[tuple[str, str], set[str]] = {}
    groups: dict[Origin, list[Result]] = {}
    for result in found.results:
        ran.setdefault((result.part, result.rule), set()).add(result.outcome)
        if result.outcome == "failed":
            for one in _split(result):
                origin = Origin(one.rule, one.where or (one.message,), one.part, one.kind)
                groups.setdefault(origin, []).append(one)
    raised, again, done = [], [], []
    ours: dict[Origin, list[Item]] = {}
    for i in t.items:
        if i.origin:
            ours.setdefault(i.origin, []).append(i)
    names = _names(known)
    for origin, results in groups.items():
        for item, r in _matched(ours.pop(origin, []), results):
            if r is None:
                if item is not None:
                    ours.setdefault(origin, []).append(item)
            elif item is None:
                if warnings or r.severity == "error":
                    event = Event(on=on, by=by, title=_line(r.message), status="open",
                                  links=_found_links(r, known, names) or None)  # fmt: skip
                    t = _plus(t, event, "finding", origin)
                    raised.append(t.items[-1].number)
            elif item.status != "declined":
                words = _line(r.message) if _line(r.message) != item.title else None
                if item.status in ("done", "closed"):
                    event = Event(on=on, by=by, title=words, status="open", note="Found again.")
                    t = _happened(t, item.number, event)
                    again.append(item.number)
                elif words:
                    t = _happened(t, item.number, Event(on=on, by=by, title=words))
    for origin, items in ours.items():
        outcomes = ran.get((origin.part, origin.rule), set())
        if outcomes & {"passed", "failed"}:
            note = "The check doesn't find it any more."
        elif "not-applicable" in outcomes:
            note = "There is nothing left that the rule is about."
        else:
            continue
        for item in items:
            if item.status in ("open", "waiting"):
                t = _happened(t, item.number, Event(on=on, by=by, status="done", note=note))
                done.append(item.number)
    return Synced(t, tuple(raised), tuple(again), tuple(sorted(done)))


def _line(message: str) -> str:
    return " ".join(message.split())


def _split(r: Result) -> list[Result]:
    """A checklist's failure for each part that misses it, so that each is settled by itself."""
    if r.kind != "provision" or len(r.where) < 2:
        return [r]
    head = r.message.removesuffix(f": not {', '.join(r.where)}.")
    return [replace(r, message=f"{head}: not {name}.", where=(name,)) for name in r.where]


def _matched(items: list[Item],
             results: list[Result]) -> list[tuple[Item | None, Result | None]]:  # fmt: skip
    """Items and results of one origin, side by side: first those in the same words, then the rest
    in order. What has no other half is with None."""
    out: list[tuple[Item | None, Result | None]] = []
    items, left = list(items), []
    for r in results:
        same = next((i for i in items if i.title == _line(r.message)), None)
        if same is None:
            left.append(r)
        else:
            items.remove(same)
            out.append((same, r))
    for r in left:
        out.append((items.pop(0) if items else None, r))
    return out + [(i, None) for i in items]


def _names(known: Subjects) -> dict[str, list[str]]:
    """The keys of the parts that a check may call by name alone: ``rack:A1`` for ``A1``."""
    out: dict[str, list[str]] = {}
    for key in known.marks.get("part", {}):
        out.setdefault(key.partition(":")[2], []).append(key)
    return out


def _found_links(
    r: Result, known: Subjects, names: Mapping[str, Sequence[str]]
) -> tuple[Link, ...]:
    """What a finding is about: the parts it names, by key or by name, and its rule."""
    parts: Collection[str] = known.marks.get("part", {})
    about: list[tuple[LinkKind, str]] = []
    for where in r.where:
        key = where
        while key not in parts and ":" in key:  # a run of a pathway: the pathway
            key = key.rpartition(":")[0]
        keys = [key] if key in parts else names.get(where, ())
        about += [("part", k) for k in keys]
    if r.rule in known.marks.get("rule", {}):
        about.append(("rule", r.rule))
    return _links(about, known)


# --- what has changed ----------------------------------------------------------------------------


def check(t: Tracker, known: Subjects) -> list[Problem]:
    """What no longer holds: an open item about something that is gone (``link-gone``), a settled
    one whose subject has changed since (``item-changed``), and a file handed in as evidence that
    isn't the same any more (``evidence-changed``).

    Parameters
    ----------
    t
        The tracker.
    known
        What a link can point at now, from ``subjects``. Only the kinds that are there are checked.

    Returns
    -------
    list[Problem]
        The problems, each with the item (``item:3``) and what it is about as its ``refs``.
    """
    out = []
    for i in t.items:
        settled = next((e for e in reversed(i.log) if e.status is not None), i.log[0])
        for x in i.links:
            if x.kind not in known.marks:
                continue
            now = known.marks[x.kind].get(x.to, "")
            refs = (f"item:{i.number}", x.to)
            if i.open and not now:
                out.append(Problem("link-gone", f"Item {i.number} is about {x}, which isn't there "
                                   "any more: close it, or link it to something else.", refs,
                                   "warning"))  # fmt: skip
            elif not i.open and now != x.mark:
                what = "is gone" if not now else "is back" if not x.mark else "has changed since"
                out.append(Problem("item-changed", f"Item {i.number} was {i.status} on "
                                   f"{settled.on}, and {x} {what}.", refs, "warning"))  # fmt: skip
        for x in i.evidence:
            now = known.marks.get("file", {}).get(x.to, x.mark)
            if now != x.mark:
                out.append(Problem("evidence-changed", f"{x.to} isn't the file that was handed in "
                                   f"for item {i.number}.", (f"item:{i.number}", x.to),
                                   "warning"))  # fmt: skip
    return out


# --- on a sheet ----------------------------------------------------------------------------------


def schedule(items: Iterable[Item], *, title: str = "Open items", text_mm: float = 2.0,
             item_mm: float = 80.0) -> Table:  # fmt: skip
    """A schedule of items to put on a drawing sheet (``draw.sheets.Sheet.tables``).

    Parameters
    ----------
    items
        The items, such as ``tracker.about("sheet", "T-201")``.
    title
        Its title.
    text_mm
        The height of its text on paper.
    item_mm
        The width of the column with each item's title; the other columns take 102 mm.

    Returns
    -------
    draw.sheets.Table
        The schedule.

    Examples
    --------
    >>> t = add(Tracker(), "Ask for the ceiling height", on="2027-01-12", by="A. Sample")
    >>> schedule(t.items).rows
    [('1', 'open', 'Ask for the ceiling height', '', '', '')]
    """
    from .draw.sheets import Column, Table

    columns = [Column("No.", 10), Column("Status", 16), Column("Item", item_mm),
               Column("About", 34), Column("Owner", 22), Column("Due", 20)]  # fmt: skip
    rows = [(str(i.number), i.status, i.title, _about(i), i.owner, i.due) for i in items]
    return Table(title, columns, rows, text_mm)
