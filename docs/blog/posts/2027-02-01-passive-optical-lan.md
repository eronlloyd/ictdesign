---
date: 2027-02-01T09:00:00
authors:
  - eronlloyd
categories:
  - New features
slug: passive-optical-lan
draft: true
description: "The same office floor cabled two ways: 110 copper runs to three switches, or a few fibers to a splitter, compared on cable, rack space and power."
tags:
  - network
  - spaces
  - planning
---

# Passive optical LAN against a switched LAN, on one floor

Passive optical LAN has loud supporters and loud critics, and both are usually arguing about
someone else's building. So here is one floor, cabled both ways by the same code, with every number
printed. The answer depends on what you're short of.

<!-- more -->

!!! note "About the examples"

    Every code block in this post runs as a test each time the documentation is built, so the
    output you see is what the library returns today. The equipment sizes are typical of published products and marked needs validation.

## The floor

Level 4 has twelve offices, an open office with 32 floor boxes, six access points and four
cameras. That makes 66 outlets and 110 jacks:

```pycon
>>> from ictdesign.cabling.horizontal import Jack, Outlet, check
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> # The telecom room and the offices
>>> tr = Space("telecommunications-room", "TR-4", rect(0, 12000, 6000, 6000))
>>> offices = [
...     Space("work-area", f"Office 4{i:02}", rect(6000 + 4500 * i, 0, 4500, 6000)) for i in range(12)
... ]
>>> open_office = Space("work-area", "Open office", rect(6000, 9000, 54000, 21000))
>>> # The floor
>>> lay = Layout(Floor("Level 4", rect(0, 0, 60000, 30000)), spaces=[tr, *offices, open_office])
>>> # Two outlets in each office
>>> for i in range(12):
...     x = 8250 + 4500 * i
...     lay.outlets.append(Outlet(f"4{i:02}-A", x, 150, served_from="TR-4"))
...     lay.outlets.append(
...         Outlet(
...             f"4{i:02}-P",
...             x + 1500,
...             150,
...             faceplate="1-port-wall",
...             jacks=(Jack(),),
...             use="voice",
...             served_from="TR-4",
...         )
...     )
>>> # Desks in the open office
>>> for row in range(4):
...     for col in range(8):
...         lay.outlets.append(
...             Outlet(
...                 f"D{row}{col}",
...                 9000 + 6000 * col,
...                 12000 + 4500 * row,
...                 faceplate="4-port-floor",
...                 space="Open office",
...                 served_from="TR-4",
...             )
...         )
>>> # Access points, cameras and more on the ceiling
>>> ceiling = [
...     (
...         "AP",
...         "wireless",
...         (15000, 3000),
...         (33000, 3000),
...         (51000, 3000),
...         (15000, 19500),
...         (33000, 19500),
...         (51000, 19500),
...     ),
...     ("CAM", "security", (7000, 8000), (59000, 8000), (7000, 29000), (59000, 29000)),
... ]
>>> # An outlet for each
>>> for prefix, use, *points in ceiling:
...     for k, (x, y) in enumerate(points, 1):
...         lay.outlets.append(
...             Outlet(
...                 f"{prefix}-{k}",
...                 x,
...                 y,
...                 faceplate="2-port-ceiling",
...                 jacks=(Jack(),),
...                 use=use,
...                 served_from="TR-4",
...             )
...         )
>>> # No problems; the outlets, and their jacks
>>> check(lay), len(lay.outlets), sum(len(o.jacks) for o in lay.outlets)
([], 66, 110)
```

## The usual way

Every jack gets a copper cable back to the telecommunications room:

```pycon
>>> from ictdesign.network.pon import pol
>>> # First with switches and copper
>>> lan = pol.switched(lay)
>>> # Switches, cables, meters of copper, and rack units
>>> lan.switches, len(lan.cables), round(lan.copper_m), lan.room_rack_units
(3, 110, 4733, 6)
```

## The passive way

A passive optical LAN runs single-mode fiber from one OLT port, through a splitter, to small
terminals near the desks. Copper covers only the last few meters:

```pycon
>>> # Now with fiber to boxes near the desks
>>> zone = pol.plan(lay, ont="enclosure-24", zone_mm=15000)
>>> # Boxes, splitters, central units, copper and rack units
>>> len(zone.onts), zone.splitters, zone.olts, round(zone.copper_m), zone.room_rack_units
(8, 1, 1, 1130, 1)
>>> # Empty: no problems
>>> zone.problems
()
>>> from ictdesign.network.pon import split_plan
>>> # Draw the splits
>>> d = split_plan(zone.odns[0], pon_class="xgs-pon-n1")
```

<!-- output: d as passive-optical-lan-split.svg -->
![The split plan: one OLT port, one 1:32 splitter in TR-4 and eight zone terminals, each with its fiber length and loss](../images/passive-optical-lan-split.svg)

Eight fibers do the work of 110 cables, and the splitter has room for more.

## Side by side

`compare` builds several versions and scores them all:

```pycon
>>> from ictdesign.planning.sweep import table
>>> # Try other boxes and zones
>>> options = pol.compare(lay, onts=("wall-8", "enclosure-24"), zones_mm=(None, 15000))
>>> # Compare them all
>>> for row in table(options, ["cables", "copper_m", "room_rack_units", "power_w"]):
...     name = row["lan"] if row["lan"] == "switched" else f"{row['ont']}, zone {row.get('zone_mm')}"
...     print(
...         f"{name}: {row['cables']:.0f} cables to the room, {row['copper_m']:.0f} m of copper, "
...         f"{row['room_rack_units']:.0f} U, {row['power_w']:.0f} W"
...     )
wall-8, zone None: 23 cables to the room, 1111 m of copper, 1 U, 825 W
wall-8, zone 15000: 16 cables to the room, 1229 m of copper, 1 U, 732 W
enclosure-24, zone None: 17 cables to the room, 1296 m of copper, 1 U, 1179 W
enclosure-24, zone 15000: 8 cables to the room, 1130 m of copper, 1 U, 829 W
switched: 110 cables to the room, 4733 m of copper, 6 U, 618 W
```

The passive LAN wins on cable and space by a wide margin. It loses on power, because every
terminal has a supply of its own while one switch supply feeds 48 ports.

## So which?

- If the riser is full, the room is a closet or the floors are far from the main room, the fiber
  design solves a problem you have. A single-mode path runs for kilometers, so the closet can go.
- If your network team knows switches and you have decent rooms already, the switched LAN keeps
  doing what they understand.
- Either way, look at PoE first. The access points and cameras decide which terminal you can use.
  A four-port desktop terminal on this floor runs out of PoE as soon as an access point joins it:

```pycon
>>> # With small boxes at the desks
>>> desk = pol.plan(lay, ont="desktop-4")
>>> # There isn't enough power for an access point
>>> print(desk.problems[0].message)
ONT-02: PoE demand is 36.7 W against a 30 W budget; the ONT would deny AP-1:1.
```

## Learn more

- [Plan a passive optical LAN on one floor](../../howto/pol-floor.md): the same floor, step by step
- [PON at a glance, and split plans that fit their class](2026-12-27-pon-split-plans.md): the
  optics' loss classes
- [`network.pon.pol`](../../reference/network/pon/pol.md): the planner and the comparison
