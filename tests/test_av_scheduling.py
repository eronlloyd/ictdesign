import doctest
from datetime import UTC, date, datetime, timedelta

import pytest

from ictdesign.av import scheduling
from ictdesign.av.rooms import Opening, Room
from ictdesign.av.scheduling import (
    BookableRoom,
    Booking,
    SchedulingError,
    check,
    door_card,
    free,
    from_ical,
    panel,
    schedule_table,
    to_ical,
    utilization,
    utilization_table,
)
from ictdesign.spaces.floor import rect

DAY = date(2027, 1, 12)


def at(h, m=0, day=DAY):
    return datetime(day.year, day.month, day.day, h, m, tzinfo=UTC)


ROOM = BookableRoom("2.104", "Conference 2.104", capacity=12)


def test_doctests():
    assert doctest.testmod(scheduling, optionflags=doctest.NORMALIZE_WHITESPACE).failed == 0


def test_bad_values():
    with pytest.raises(SchedulingError):
        Booking("2.104", at(10), at(9))
    with pytest.raises(SchedulingError):
        Booking("2.104", datetime(2027, 1, 12, 9), datetime(2027, 1, 12, 10))
    with pytest.raises(SchedulingError):
        BookableRoom("x", "X", capacity=0)
    with pytest.raises(SchedulingError):
        BookableRoom("x", "X", capacity=4, open_from="19:00", open_until="07:00")
    with pytest.raises(SchedulingError):
        BookableRoom("x", "X", capacity=4, timezone="Mars/Olympus")
    with pytest.raises(SchedulingError):
        BookableRoom("x", "X", capacity=4, open_from="7am")


def test_open_hours_in_the_rooms_own_time_zone():
    ny = BookableRoom("ny", "NY 5", capacity=6, timezone="America/New_York")
    # 13:00 UTC is 08:00 in New York in January: open; 01:00 UTC is 20:00 the evening before.
    ok = Booking("ny", at(13), at(14), "Standup")
    late = Booking("ny", at(1), at(2), "Late")
    assert [p.kind for p in check(ny, [ok, late])] == ["booking-hours"]
    assert free(ny, [ok], DAY)[0][0].hour == 7


def test_length_other_room_and_buffer_zero():
    short = Booking("2.104", at(9), at(9, 10), "Huddle")
    other = Booking("9.999", at(9), at(10), "Elsewhere")
    kinds = [p.kind for p in check(ROOM, [short, other])]
    assert kinds == ["booking-room", "booking-length"]
    tight = BookableRoom("2.104", "C", capacity=4, buffer_minutes=0)
    back_to_back = [Booking("2.104", at(9), at(10), "A"), Booking("2.104", at(10), at(11), "B")]
    assert check(tight, back_to_back) == []


def test_utilization_and_tables():
    day = [Booking("2.104", at(9), at(12), "Workshop", attendees=6),
           Booking("2.104", at(13), at(16), "Training", attendees=12)]  # fmt: skip
    assert utilization(ROOM, day, [DAY]) == 0.5
    assert utilization(ROOM, day, [DAY, DAY + timedelta(days=1)]) == 0.25
    t = schedule_table(ROOM, day, DAY)
    assert [r[2] for r in t.rows] == ["Free", "Workshop", "Free", "Training", "Free"]
    u = utilization_table([ROOM], day, [DAY])
    assert u.rows[0] == ("Conference 2.104", "2", "6", "12", "50%", "12", "75%")


def test_ical_escapes_folds_and_round_trips():
    long = "Quarterly planning; budget, staffing and the new A/V rooms\nbring laptops " * 2
    b = Booking("2.104", at(9), at(10), long, "Lee, J.", attendees=4, uid="abc-123@example")
    text = to_ical(ROOM, [b], stamp=at(8))
    assert all(len(line.encode()) <= 75 for line in text.split("\r\n"))
    assert "\\;" in text and "\\," in text and "\\n" in text
    assert from_ical(text) == [b]
    assert from_ical(text, room_id="other")[0].room_id == "other"
    with pytest.raises(SchedulingError):
        from_ical(text.replace("DTSTART:20270112T090000Z", "DTSTART:20270112"))


def test_panel_goes_on_the_latch_side_outside():
    room = Room("Conf", rect(0, 0, 6000, 4500), openings=(
        Opening(3, 915, 2135, offset_mm=1000, hinge="start", swing="in"),))  # fmt: skip
    p = panel(room)
    assert p.outside and p.wall == 3 and p.offset_mm == 1000 + 915 + 150 + 130
    room = Room("Conf", rect(0, 0, 6000, 4500), openings=(
        Opening(3, 915, 2135, offset_mm=4000, hinge="end", swing="in"),))  # fmt: skip
    assert panel(room).offset_mm == 4000 - 150 - 130
    with pytest.raises(SchedulingError):
        panel(Room("No door", rect(0, 0, 3000, 3000)))


def test_from_room_and_door_card_states():
    r = BookableRoom.from_room(Room("Conf", rect(0, 0, 6000, 4500), seats=10, number="2.104"))
    assert (r.room_id, r.capacity) == ("2.104", 10)
    texts = lambda d: " ".join(getattr(i, "text", "") for i in d.items)  # noqa: E731 (local)
    assert "Free until 09:00" in texts(door_card(ROOM, [Booking("2.104", at(9), at(10), "A")],
                                                 at(8)))  # fmt: skip
    assert "Free for the rest of the day" in texts(door_card(ROOM, [], at(8)))
