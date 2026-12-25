"""Room scheduling for A/V rooms: bookable rooms, bookings checked against each other and the
room, the free time left, iCalendar (RFC 5545) in and out, where the scheduling panel goes,
and the day's schedule, door card and utilization report.

A ``BookableRoom`` is a room people can book, with its capacity, open hours, time zone and
turnover buffer. A ``Booking`` is one frozen value: room, start, end, title, organizer and
head count. The library checks and draws bookings. Storing them, syncing a calendar and the
live panel are the apps' work. ``check`` finds bookings that overlap (with the buffer), fall
outside the open hours, run too short or too long, or bring more people than the room
seats:

>>> from datetime import datetime, timezone
>>> room = BookableRoom("2.104", "Conference 2.104", capacity=12, timezone="UTC")
>>> def at(h, m=0):
...     return datetime(2027, 1, 12, h, m, tzinfo=timezone.utc)
>>> day = [Booking("2.104", at(9), at(10), "Design review", "Lee", attendees=8),
...        Booking("2.104", at(10), at(11), "Vendor call", "Sam", attendees=14),
...        Booking("2.104", at(18, 30), at(19, 30), "Late sync", "Ana", attendees=3)]
>>> for p in check(room, day):
...     print(p)  # doctest: +NORMALIZE_WHITESPACE
error (booking-overlap): Conference 2.104: “Vendor call” starts 10:00, inside the 5 min buffer
 after “Design review” (ends 10:00).
error (over-capacity): Conference 2.104: “Vendor call” brings 14 people to a room for 12.
warning (booking-hours): Conference 2.104: “Late sync” runs 18:30 to 19:30, outside the open
 hours 07:00 to 19:00.

``free`` gives the time left on a day, at least ``min_minutes`` long, after the buffer:

>>> [(a.strftime("%H:%M"), b.strftime("%H:%M")) for a, b in free(room, day[:1], at(0).date())]
[('07:00', '08:55'), ('10:05', '19:00')]

``to_ical`` writes the bookings as an iCalendar file any calendar reads, and ``from_ical``
reads one back:

>>> text = to_ical(room, day[:1], stamp=at(8))
>>> print(text.replace("\\r\\n", "\\n").strip())  # doctest: +NORMALIZE_WHITESPACE
BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//ictdesign.dev//av.scheduling//EN
CALSCALE:GREGORIAN
BEGIN:VEVENT
UID:2.104-20270112T090000Z@ictdesign.dev
DTSTAMP:20270112T080000Z
DTSTART:20270112T090000Z
DTEND:20270112T100000Z
SUMMARY:Design review
LOCATION:Conference 2.104
X-ICTDESIGN-ROOM:2.104
ORGANIZER;CN=Lee:invalid:nomail
X-ICTDESIGN-ATTENDEES:8
END:VEVENT
END:VCALENDAR
>>> from_ical(text) == day[:1]
True

Every value is pending validation (#411).
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta, tzinfo
from functools import cache
from itertools import pairwise
from typing import TYPE_CHECKING, Any

from .. import data
from ..errors import ICTDesignError
from .problems import Problem

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing
    from ..draw.sheets import Table
    from .devices import Device
    from .rooms import Room


__all__ = [
    "BookableRoom",
    "Booking",
    "SchedulingError",
    "check",
    "door_card",
    "free",
    "from_ical",
    "panel",
    "schedule_table",
    "to_ical",
    "utilization",
    "utilization_table",
]


class SchedulingError(ICTDesignError):
    """A room or booking the library cannot make sense of."""


@cache
def _rule() -> dict:
    return data.rows("av_scheduling", "rule")[0]


def _hhmm(text: str) -> time:
    try:
        h, m = text.split(":")
        return time(int(h), int(m))
    except ValueError:
        raise SchedulingError(f"Give a time as HH:MM, not “{text}”.") from None


@dataclass(frozen=True, slots=True)
class BookableRoom:
    """A room people can book: its ``room_id``, ``name``, ``capacity`` (people), the IANA
    ``timezone`` its open hours are in, its open hours (``open_from``, ``open_until`` as
    HH:MM; None: the defaults), the turnover ``buffer_minutes`` between bookings and the
    shortest and longest booking (None: the defaults), and its ``features``."""

    room_id: str
    name: str
    capacity: int
    timezone: str = "UTC"
    open_from: str | None = None
    open_until: str | None = None
    buffer_minutes: int | None = None
    min_minutes: int | None = None
    max_minutes: int | None = None
    features: tuple[str, ...] = ()

    def __post_init__(self):
        if self.capacity < 1:
            raise SchedulingError(f"{self.name}: give a capacity of at least one person.")
        if self.hours[0] >= self.hours[1]:
            raise SchedulingError(f"{self.name}: open hours end after they start.")
        _ = self.zone  # an unknown time zone raises here

    @classmethod
    def from_room(cls, room: Room, *, capacity: int | None = None, **kw: Any) -> BookableRoom:
        """A bookable room from an ``av.rooms.Room``: its number (or name) and name, and its
        seats as the capacity unless ``capacity`` is given."""
        seats = capacity if capacity is not None else (room.seats or room.occupant_load or 1)
        return cls(room.number or room.name, room.name, int(seats), **kw)

    @property
    def zone(self) -> tzinfo:
        """The room's time zone as a ``tzinfo``."""
        if self.timezone.upper() == "UTC":
            return UTC
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        try:
            return ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise SchedulingError(f"{self.name}: unknown time zone “{self.timezone}”.") from None

    @property
    def hours(self) -> tuple[time, time]:
        """Its open hours, local time."""
        r = _rule()
        return (_hhmm(self.open_from or r["open_from"]), _hhmm(self.open_until or r["open_until"]))

    def _get(self, key: str) -> int:
        own = getattr(self, key)
        return int(_rule()[key] if own is None else own)


@dataclass(frozen=True, slots=True)
class Booking:
    """One booking of a room: its ``room_id``, ``start`` and ``end`` (aware datetimes), its
    ``title``, ``organizer``, the ``attendees`` it brings and its ``uid`` (empty: made from
    the room and start)."""

    room_id: str
    start: datetime
    end: datetime
    title: str = ""
    organizer: str = ""
    attendees: int = 0
    uid: str = ""

    def __post_init__(self):
        if self.start.tzinfo is None or self.end.tzinfo is None:
            raise SchedulingError(f"“{self.title}”: give start and end with a time zone.")
        if self.end <= self.start:
            raise SchedulingError(f"“{self.title}”: a booking ends after it starts.")

    @property
    def minutes(self) -> float:
        return (self.end - self.start).total_seconds() / 60

    @property
    def ident(self) -> str:
        return self.uid or f"{self.room_id}-{_utc(self.start)}@ictdesign.dev"


def _local(room: BookableRoom, t: datetime) -> datetime:
    return t.astimezone(room.zone)


def check(room: BookableRoom, bookings: Sequence[Booking]) -> list[Problem]:
    """What is wrong with a room's bookings: bookings for another room (``booking-room``),
    overlapping or inside the buffer (``booking-overlap``), more people than the room seats
    (``over-capacity``), too short or too long (``booking-length``, a warning) and outside the
    open hours (``booking-hours``, a warning)."""
    out: list[Problem] = []
    src = _rule()["source"]
    buffer = timedelta(minutes=room._get("buffer_minutes"))
    mine = sorted((b for b in bookings if b.room_id == room.room_id), key=lambda b: b.start)
    for b in bookings:
        if b.room_id != room.room_id:
            out.append(Problem("booking-room", f"{room.name}: “{b.title}” books room "
                               f"{b.room_id}, not {room.room_id}.", refs=(b.ident,),
                               source=src))  # fmt: skip
    for prev, b in pairwise(mine):
        if b.start < prev.end + buffer:
            out.append(Problem(
                "booking-overlap",
                f"{room.name}: “{b.title}” starts {_local(room, b.start):%H:%M}, inside the "
                f"{buffer.seconds // 60} min buffer after “{prev.title}” (ends "
                f"{_local(room, prev.end):%H:%M}).",
                refs=(prev.ident, b.ident), source=src,
            ))  # fmt: skip
    lo, hi = room._get("min_minutes"), room._get("max_minutes")
    open_from, open_until = room.hours
    for b in mine:
        if b.attendees > room.capacity:
            out.append(Problem(
                "over-capacity",
                f"{room.name}: “{b.title}” brings {b.attendees} people to a room for "
                f"{room.capacity}.",
                refs=(b.ident,), source=src,
            ))  # fmt: skip
        if not lo <= b.minutes <= hi:
            out.append(Problem(
                "booking-length",
                f"{room.name}: “{b.title}” runs {b.minutes:g} min; bookings run {lo} to {hi} "
                "min.",
                refs=(b.ident,), severity="warning", source=src,
            ))  # fmt: skip
        s, e = _local(room, b.start), _local(room, b.end)
        if s.date() != e.date() or s.time() < open_from or e.time() > open_until:
            out.append(Problem(
                "booking-hours",
                f"{room.name}: “{b.title}” runs {s:%H:%M} to {e:%H:%M}, outside the open "
                f"hours {open_from:%H:%M} to {open_until:%H:%M}.",
                refs=(b.ident,), severity="warning", source=src,
            ))  # fmt: skip
    return out


def _window(room: BookableRoom, day: date) -> tuple[datetime, datetime]:
    a, b = room.hours
    z = room.zone
    return datetime.combine(day, a, z), datetime.combine(day, b, z)


def free(room: BookableRoom, bookings: Sequence[Booking], day: date, *,
         min_minutes: int | None = None) -> list[tuple[datetime, datetime]]:  # fmt: skip
    """The free time in the room's open hours on ``day`` (local), at least ``min_minutes``
    long (None: the room's shortest booking), keeping the buffer either side of each
    booking."""
    least = timedelta(minutes=room._get("min_minutes") if min_minutes is None else min_minutes)
    buffer = timedelta(minutes=room._get("buffer_minutes"))
    start, end = _window(room, day)
    out, here = [], start
    for b in sorted((b for b in bookings if b.room_id == room.room_id), key=lambda b: b.start):
        s, e = _local(room, b.start) - buffer, _local(room, b.end) + buffer
        if e <= start or s >= end:
            continue
        if s - here >= least:
            out.append((here, s))
        here = max(here, e)
    if end - here >= least:
        out.append((here, end))
    return out


def utilization(room: BookableRoom, bookings: Sequence[Booking], days: Sequence[date]) -> float:
    """The share of the room's open hours on ``days`` that bookings fill, from 0 to 1."""
    open_s = booked_s = 0.0
    for day in days:
        a, b = _window(room, day)
        open_s += (b - a).total_seconds()
        for k in bookings:
            if k.room_id != room.room_id:
                continue
            s, e = max(_local(room, k.start), a), min(_local(room, k.end), b)
            booked_s += max(0.0, (e - s).total_seconds())
    return round(booked_s / open_s, 4) if open_s else 0.0


# --- iCalendar (RFC 5545) ---------------------------------------------------------------------


def _utc(t: datetime) -> str:
    return t.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def _escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\n", "\\n"))  # fmt: skip


def _unescape(text: str) -> str:
    out, i = [], 0
    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text):
            out.append("\n" if text[i + 1] in "nN" else text[i + 1])
            i += 2
        else:
            out.append(text[i])
            i += 1
    return "".join(out)


def _fold(line: str) -> str:
    """A content line folded at 75 octets, as RFC 5545 3.1 asks."""
    parts: list[bytes] = []
    cur = b""
    for ch in line:
        b = ch.encode()
        if len(cur) + len(b) > (75 if not parts else 74):
            parts.append(cur)
            cur = b""
        cur += b
    parts.append(cur)
    return "\r\n ".join(p.decode() for p in parts)


def to_ical(room: BookableRoom, bookings: Sequence[Booking], *, stamp: datetime) -> str:
    """The room's bookings as an iCalendar (RFC 5545) file, times in UTC, lines folded and
    ended with CRLF. ``stamp`` is the DTSTAMP every event carries (when the file was made)."""
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//ictdesign.dev//av.scheduling//EN",
             "CALSCALE:GREGORIAN"]  # fmt: skip
    for b in sorted((b for b in bookings if b.room_id == room.room_id), key=lambda b: b.start):
        lines += ["BEGIN:VEVENT", f"UID:{b.ident}", f"DTSTAMP:{_utc(stamp)}",
                  f"DTSTART:{_utc(b.start)}", f"DTEND:{_utc(b.end)}",
                  f"SUMMARY:{_escape(b.title)}", f"LOCATION:{_escape(room.name)}",
                  f"X-ICTDESIGN-ROOM:{_escape(b.room_id)}"]  # fmt: skip
        if b.organizer:
            lines.append(f"ORGANIZER;CN={_escape(b.organizer)}:invalid:nomail")
        if b.attendees:
            lines.append(f"X-ICTDESIGN-ATTENDEES:{b.attendees}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "".join(_fold(line) + "\r\n" for line in lines)


def _parse_time(value: str) -> datetime:
    try:
        return datetime.strptime(value, "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)
    except ValueError:
        raise SchedulingError(f"Give UTC times (YYYYMMDDTHHMMSSZ), not “{value}”.") from None


def from_ical(text: str, *, room_id: str | None = None) -> list[Booking]:
    """The bookings in an iCalendar file ``to_ical`` wrote (or any with UTC times), each in
    ``room_id``, or else the room ``to_ical`` recorded."""
    unfolded = text.replace("\r\n ", "").replace("\n ", "").replace("\r\n", "\n")
    out: list[Booking] = []
    event: dict[str, str] | None = None
    for line in unfolded.split("\n"):
        if line == "BEGIN:VEVENT":
            event = {}
        elif line == "END:VEVENT" and event is not None:
            uid = event.get("UID", "")
            rid = room_id or _unescape(event.get("X-ICTDESIGN-ROOM", "")) or uid.split("-")[0]
            made = f"{rid}-{event.get('DTSTART', '')}@ictdesign.dev"
            out.append(Booking(
                rid, _parse_time(event["DTSTART"]), _parse_time(event["DTEND"]),
                _unescape(event.get("SUMMARY", "")), event.get("CN", ""),
                int(event.get("X-ICTDESIGN-ATTENDEES", 0)), "" if uid == made else uid,
            ))  # fmt: skip
            event = None
        elif event is not None and ":" in line:
            name, _, value = line.partition(":")
            key, *params = name.split(";")
            for p in params:
                if p.startswith("CN="):
                    event["CN"] = _unescape(p[3:])
            event[key] = value
    return out


# --- panel placement ----------------------------------------------------------------------------


def panel(room: Room, door: int = 0, *, name: str = "SP-1") -> Device:
    """An ``av.devices.Device`` for the room's scheduling panel: outside the room beside door
    ``door`` (an index into the room's door openings), on the latch side, the rule's gap clear
    of the jamb, at the panel's default height."""
    from .devices import Device, kind

    doors = [o for o in room.openings if o.kind == "door"]
    if not doors:
        raise SchedulingError(f"{room.name}: a scheduling panel goes beside a door; it has none.")
    o = doors[door]
    wall = room.wall(o.wall)
    start = o.start_mm(wall)
    half = kind("scheduler").width_mm / 2
    gap = _rule()["panel_gap_mm"] + half
    latch_end = o.hinge != "end"  # hinges at the start (or unknown): the latch is at the end
    offset = start + o.width_mm + gap if latch_end else start - gap
    if not half <= offset <= wall.length_mm - half:  # no room on the latch side: the other
        offset = start - gap if latch_end else start + o.width_mm + gap
    return Device(name, "scheduler", wall=o.wall, offset_mm=round(offset, 1), outside=True)


# --- sheets -------------------------------------------------------------------------------------


def schedule_table(room: BookableRoom, bookings: Sequence[Booking], day: date) -> Table:
    """The room's schedule for ``day`` as a ``draw.sheets.Table``: each booking's times, title,
    organizer and head count, and the free time between."""
    from ..draw.sheets import Column, Table

    rows = []
    items: list[tuple[datetime, datetime, Booking | None]] = [
             (_local(room, b.start), _local(room, b.end), b) for b in bookings
             if b.room_id == room.room_id and _local(room, b.start).date() == day]  # fmt: skip
    items += [(a, b, None) for a, b in free(room, bookings, day)]
    for s, e, b in sorted(items, key=lambda r: r[0]):
        if b is None:
            rows.append((f"{s:%H:%M}", f"{e:%H:%M}", "Free", "", ""))
        else:
            rows.append((f"{s:%H:%M}", f"{e:%H:%M}", b.title, b.organizer,
                         str(b.attendees or "")))  # fmt: skip
    cols = [Column("Start", 16), Column("End", 16), Column("Booking", 50),
            Column("Organizer", 30), Column("People", 16, "end")]  # fmt: skip
    return Table(f"{room.name}: {day:%A %d %B %Y}", cols, rows, size=3.2)


def utilization_table(
    rooms: Sequence[BookableRoom],
    bookings: Sequence[Booking],
    days: Sequence[date],
    *,
    title: str = "Room utilization",
) -> Table:
    """The rooms' utilization over ``days`` as a ``draw.sheets.Table``: bookings, booked
    hours, open hours, the share booked and the average head count against capacity."""
    from ..draw.sheets import Column, Table

    rows = []
    for r in rooms:
        mine = [b for b in bookings if b.room_id == r.room_id
                and _local(r, b.start).date() in set(days)]  # fmt: skip
        a, b = r.hours
        open_h = len(days) * (datetime.combine(date.min, b) - datetime.combine(date.min, a))
        booked_h = sum((k.end - k.start for k in mine), timedelta())
        people = [k.attendees for k in mine if k.attendees]
        avg = f"{sum(people) / len(people) / r.capacity:.0%}" if people else ""
        rows.append((r.name, str(len(mine)), f"{booked_h.total_seconds() / 3600:g}",
                     f"{open_h.total_seconds() / 3600:g}", f"{utilization(r, mine, days):.0%}",
                     str(r.capacity), avg))  # fmt: skip
    cols = [Column("Room", 40), Column("Bookings", 20, "end"),
            Column("Booked", 18, "end", unit="h"), Column("Open", 16, "end", unit="h"),
            Column("Used", 14, "end"), Column("Seats", 14, "end"),
            Column("Fill", 14, "end")]  # fmt: skip
    return Table(title, cols, rows, size=3.2)


def door_card(room: BookableRoom, bookings: Sequence[Booking], now: datetime) -> Drawing:
    """The scheduling panel's face at ``now``, as a fitted ``draw.Drawing`` in mm (a 10 in
    panel, 216 x 135 mm): the room's name and capacity, whether it is free or in use and
    until when, the current booking, and the rest of the day's bookings."""
    from ..draw import Drawing, Rect, Text

    w, h = 216.0, 135.0
    local = _local(room, now)
    today = sorted((b for b in bookings if b.room_id == room.room_id
                    and _local(room, b.start).date() == local.date()),
                   key=lambda b: b.start)  # fmt: skip
    current = next((b for b in today if b.start <= now < b.end), None)
    later = [b for b in today if b.start > now]
    band = "#b42318" if current is not None else "#1f7a3a"
    d = Drawing(units="mm", stroke=0.35, font=6, title=f"{room.name}: door card")
    d.add(Rect(0, 0, w, h, fill="#ffffff", stroke="#0b0b0b", width=0.7))
    d.add(Rect(0, 0, w, 34, fill=band, stroke="none"))
    d.add(Text(8, 15, room.name, 10, color="#ffffff", anchor="start"))
    d.add(Text(8, 27, f"{room.capacity} seats", 5, color="#ffffff", anchor="start"))
    if current is not None:
        state = f"In use until {_local(room, current.end):%H:%M}"
    elif later:
        state = f"Free until {_local(room, later[0].start):%H:%M}"
    else:
        state = "Free for the rest of the day"
    d.add(Text(w - 8, 22, state, 7, color="#ffffff", anchor="end"))
    y = 50.0
    if current is not None:
        d.add(Text(8, y, "Now", 4.5, color="#52514e", anchor="start"))
        d.add(Text(8, y + 10, current.title, 7, anchor="start"))
        d.add(Text(8, y + 18, f"{_local(room, current.start):%H:%M}–"
                   f"{_local(room, current.end):%H:%M} · {current.organizer}", 4.5,
                   color="#52514e", anchor="start"))  # fmt: skip
        y += 30
    d.add(Text(8, y, "Later today" if later else "Nothing later today", 4.5, color="#52514e",
               anchor="start"))  # fmt: skip
    for b in later[:3]:
        y += 10
        d.add(Text(8, y, f"{_local(room, b.start):%H:%M}–{_local(room, b.end):%H:%M}  "
                   f"{b.title}", 5, anchor="start"))  # fmt: skip
    d.add(Text(w - 8, h - 6, f"{local:%A %d %B, %H:%M}", 4, color="#52514e", anchor="end"))
    return d.fit(4)
