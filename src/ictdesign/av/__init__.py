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
* ``signal``: devices with ports by signal type, links checked for signal, direction,
  transport and length, what a source reaches, and cable labels for both ends, from
  ``data/av_transport.toml``
* ``equipment``: the head-end rack built from a signal graph (drawn by
  ``spaces.racks.elevation``) and the cable and device schedules, from
  ``data/av_equipment.toml``
* ``network``: the PoE an A/V system draws from each network switch (``power.poe``), its
  IP subnets for ``network.ipam`` and the system as NetBox objects
* ``problems``: what the A/V checks find, one ``Problem`` shape for them all

Audio, acoustics, conferencing, signal flow and room scheduling follow (issue #411). Every value
from a standard or code is pending validation. Every quantity carries its unit in its name:
``_mm``, ``_m``, ``_m2``, ``_m3``.
"""
