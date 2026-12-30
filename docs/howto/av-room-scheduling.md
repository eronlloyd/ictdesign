---
index: 401
group: "A/V"
summary: "bookings checked, free time, iCalendar, the scheduling panel beside the door, the door card and the utilization report."
---

# Schedule a bookable A/V room

[`av.scheduling`](../reference/av/scheduling.md) holds a bookable room and its bookings as
plain values. It checks the bookings, finds the free time, writes and reads iCalendar
(RFC 5545), places the scheduling panel beside the door, and draws the day's schedule, the
panel's door card and a utilization report. Storing bookings, syncing a calendar and running
the live panel belong to the apps. The defaults are rows of
[`av_scheduling.toml`](../reference/data/av_scheduling.md), and every value is pending
validation (#411).

## Rooms and bookings

A `BookableRoom` takes its capacity, open hours and time zone, and `from_room` makes one
from an [`av.rooms`](../reference/av/rooms.md) room. `check` finds bookings that overlap or
sit inside the turnover buffer, bring more people than the room seats, run too short or too
long, or fall outside the open hours:

```pycon
>>> from datetime import date, datetime, timezone
>>> from ictdesign.av.scheduling import BookableRoom, Booking, check, free
>>> # A room that takes 12 people, and three bookings
>>> room = BookableRoom("2.104", "Conference 2.104", capacity=12)
>>> def at(h, m=0):
...     return datetime(2027, 1, 12, h, m, tzinfo=timezone.utc)
>>> day = [
...     Booking("2.104", at(9), at(10), "Design review", "Lee", attendees=8),
...     Booking("2.104", at(10), at(11), "Vendor call", "Sam", attendees=6),
...     Booking("2.104", at(14), at(15, 30), "Training", "Ana", attendees=10),
... ]
>>> # Two of them are too close together
>>> for p in check(room, day):
...     print(p)
error (booking-overlap): Conference 2.104: “Vendor call” starts 10:00, inside the 5 min buffer after “Design review” (ends 10:00).

```

Moving the call to 11:00 clears it, and `free` gives what is left of the day:

```pycon
>>> # Move one, and the list is empty
>>> day[1] = Booking("2.104", at(11), at(12), "Vendor call", "Sam", attendees=6)
>>> check(room, day)
[]
>>> # The gaps left in the day
>>> [(a.strftime("%H:%M"), b.strftime("%H:%M")) for a, b in free(room, day, date(2027, 1, 12))]
[('07:00', '08:55'), ('10:05', '10:55'), ('12:05', '13:55'), ('15:35', '19:00')]

```

## iCalendar

`to_ical` writes the bookings as an iCalendar file with UTC times, folded lines and CRLF
endings, which any calendar reads. `from_ical` reads it back:

```pycon
>>> from ictdesign.av.scheduling import from_ical, to_ical
>>> # Write a calendar file, and read it back
>>> text = to_ical(room, day, stamp=at(8))
>>> text.count("BEGIN:VEVENT"), from_ical(text) == day
(3, True)

```

## The panel beside the door

`panel` places an [`av.devices`](../reference/av/devices.md) scheduling panel outside the room,
on the latch side of its door, 150 mm clear of the jamb, at the high forward reach. The
room plan draws it:

```pycon
>>> from ictdesign.av.drawings import plan
>>> from ictdesign.av.rooms import Opening, Room
>>> from ictdesign.av.scheduling import panel
>>> from ictdesign.av.seating import arrange
>>> from ictdesign.spaces.floor import rect
>>> conf = Room(
...     "Conference 2.104",
...     rect(0, 0, 6000, 8000),
...     type="conference",
...     seats=14,
...     openings=(Opening(3, 915, 2135, offset_mm=800, hinge="start", swing="in"),),
... )
>>> # The panel goes on the latch side of the door, outside
>>> sp = panel(conf)
>>> sp.wall, sp.offset_mm, sp.outside, sp.top
(3, 1995.0, True, 1220.0)
>>> d = plan(conf, arrange(conf), devices=[sp])

```

<!-- output: d as av-scheduling-panel.svg -->
![Conference 2.104 in plan: the door in the south wall near its east end, and the scheduling panel SP-1 on the outside of the wall just past the door's latch side](images/av-scheduling-panel.svg)

## The door card, the schedule and the report

`door_card` draws the panel's face at a moment: free or in use and until when, the current
booking and the rest of the day:

```pycon
>>> from ictdesign.av.scheduling import door_card
>>> # What the panel shows at 9:20
>>> d = door_card(room, day, at(9, 20))

```

<!-- output: d as av-door-card.svg -->
![The door card for Conference 2.104 at 09:20: a red band reading In use until 10:00, then Now: Design review, 09:00 to 10:00, Lee, and Later today: 11:00 to 12:00 Vendor call and 14:00 to 15:30 Training](images/av-door-card.svg)

`schedule_table` sets out the day with the free time between, and `utilization_table` reports
each room's share of its open hours and how full its bookings run, as
[`draw.sheets.Table`](../reference/draw/sheets.md)s:

```pycon
>>> from ictdesign.av.scheduling import schedule_table, utilization_table
>>> from ictdesign.draw import Drawing
>>> t = schedule_table(room, day, date(2027, 1, 12))
>>> d = Drawing(title="Day schedule").add(*t.draw(0, 0)).fit(4)

```

<!-- output: d as av-day-schedule.svg -->
![The day's schedule for Conference 2.104 on Tuesday 12 January 2027: free 07:00 to 08:55, Design review 09:00 to 10:00, free, Vendor call 11:00 to 12:00, free, Training 14:00 to 15:30 and free to 19:00](images/av-day-schedule.svg)

```pycon
>>> # How much of the day the room is in use
>>> u = utilization_table([room], day, [date(2027, 1, 12)])
>>> u.rows[0]
('Conference 2.104', '3', '3.5', '12', '29%', '12', '67%')

```

## Learn more

- [`av.scheduling`](../reference/av/scheduling.md) in the API reference.
- [Draw an A/V room's plan, seating chart, elevation and schedule](av-room-drawings.md) for
  the room's drawings and its other devices.
