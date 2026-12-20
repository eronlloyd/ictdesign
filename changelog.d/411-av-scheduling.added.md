`av.scheduling` models bookable A/V rooms: `BookableRoom` (capacity, open hours in its own time
zone, turnover buffer, booking lengths; `from_room` for an `av.rooms` room) and frozen
`Booking` values. `check` finds overlaps inside the buffer, over-capacity bookings, bookings too
short or too long and bookings outside the open hours; `free` and `utilization` give the time
left and the share booked. `to_ical` and `from_ical` write and read iCalendar (RFC 5545), and
`panel` places the scheduling panel outside the room on the door's latch side.
`schedule_table`, `door_card` and `utilization_table` draw the day's schedule, the panel's face
and the utilization report. Defaults are in `data/av_scheduling.toml` (#411, steps 14 and 15).
All values are pending validation.
