"""Audiovisual (A/V) design: a room treated the way the library treats a fiber link, as a set
of parts with positions and ratings, checked against cited limits.

* ``rooms``: rooms with their type, walls, surfaces and finishes, occupant load from the
  building code (IBC 2021), and divisible rooms with their partition states, from
  ``data/av_rooms.toml``
* ``seating``: seat layouts (theater, classroom, boardroom, U-shape, cabaret) laid out in a
  room, the clear width between rows (IBC 2021), and wheelchair spaces, companion seats and
  assistive listening receivers (2010 ADA Standards), from ``data/av_seating.toml``
* ``display``: image size by the AVIXA DISCAS methods (V202.01), viewing angles, mounting
  height, projector throw and image contrast (V201.01), from ``data/av_displays.toml``
* ``sightlines``: eye heights per row, C-values over the rows in front, the risers a rake
  needs, rows whose view of the image is blocked, and the rows drawn in section
* ``devices``: room scheduling and control panels, wall backboxes and floor boxes, where they
  go and their reach heights (2010 ADA Standards), from ``data/av_devices.toml``
* ``drawings``: the room plan (seats, tables, displays, devices and the viewing area), the
  seating chart, the display wall's elevation and the room schedule
* ``audio``: ceiling loudspeaker coverage at ear height, spacing on a square or hexagonal
  grid, the direct level at each listener, coverage uniformity and a coverage plot, from
  ``data/av_speakers.toml``
* ``acoustics``: absorption from a room's finishes by octave band, reverberation time
  (Sabine and Eyring), reverberation and background noise against the room type's targets, an
  estimate of the speech transmission index, and an acoustic summary table, from
  ``data/av_acoustics.toml``
* ``loads``: constant-voltage (25, 70.7, 100 V) and low-impedance loudspeaker zones, the load
  and impedance each puts on its amplifier channel, the power its cable loses, the checks
  that catch an overloaded amplifier, and the zone schedule, from ``data/av_amplifiers.toml``
* ``microphones``: microphone pickup zones over the seats, the seats no microphone reaches,
  gain before feedback (potential and needed acoustic gain), and a microphone plan, from
  ``data/av_microphones.toml``
* ``conferencing``: which seats each conference camera frames, windows in the picture, camera
  tilt and zoom close-ups, and a camera plan, from ``data/av_cameras.toml``
* ``scheduling``: bookable rooms and frozen bookings checked for overlaps, capacity and
  hours, free time, iCalendar (RFC 5545) in and out, the scheduling panel beside the door,
  and the day's schedule, door card and utilization report, from ``data/av_scheduling.toml``
* ``verify``: a room's verification checklist in the phases of ANSI/AVIXA D402.02, design
  checks decided and on-site items to record, from ``data/av_verify.toml``
* ``signal``: devices with ports by signal type, links checked for signal, direction,
  transport and length, what a source reaches, and cable labels for both ends, from
  ``data/av_transport.toml``
* ``equipment``: the head-end rack built from a signal graph (drawn by
  ``spaces.racks.elevation``) and the cable and device schedules, from
  ``data/av_equipment.toml``
* ``network``: the PoE an A/V system draws from each network switch (``power.poe``), its
  IP subnets for ``network.ipam`` and the system as NetBox objects
* ``problems``: what the A/V checks find, one ``Problem`` shape for them all

Conferencing, signal flow and room scheduling follow (issue #411). Every value
from a standard or code is pending validation. Every quantity carries its unit in its name:
``_mm``, ``_m``, ``_m2``, ``_m3``.
"""
