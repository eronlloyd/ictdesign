---
index: 129
group: "Spaces and data halls"
summary: "security cameras, Wi-Fi access points and lights over a planned hall: how many, where each can hang, and what they leave uncovered, too weak or too dark."
---

# Hang cameras, access points and lights

Trays, busways, racking and the roofs of closed aisles take most of the room over a data hall. A camera
or a light then hangs where it can and not where a drawing wanted it. [The hall planner](plan-a-hall.md)
places all three once the rest is in place, and says what they leave uncovered.

## Ask for them

Each has a table in the hall's `hall.toml`. The example from `ictutils hall-plan --example` has them with
a `#` in front of every line:

| Table | What it asks for | Main settings |
|---|---|---|
| `[lights]` | An average level down each aisle and corridor, and on the cabinets' fronts and rears | `lux`, `face_lux`, `light_lm`, `height_mm` |
| `[cameras]` | A person identified at each door and observed over the floor | `doors`, `floor`, `covered_pct`, `h_px`, `hfov_deg`, `to` |
| `[wireless]` | A signal over most of the open floor | `type`, `band`, `signal_dbm`, `covered_pct`, `row_loss_db`, `to` |

`to` names the racks their cables may go to. The numbers in the example are made up: they come from no
standard, so put in the levels your project works to and the figures of the products you buy.

`ictutils hall-plan` then writes three more plans of the best layout: `layout-1-cameras.svg`,
`layout-1-wireless.svg` and `layout-1-lights.svg`. The rest of this guide does the same in Python:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.cameras import CameraNeeds
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.hall_results import device_plans, finish
>>> from ictdesign.planning.floor.hall_wifi import WirelessNeeds
>>> from ictdesign.planning.floor.lights import LightNeeds
>>> from ictdesign.planning.floor.search import search
>>> racks = ("MDA-*",)
>>> hall = replace(
...     example(),
...     lights=LightNeeds(lux=500, face_lux=200),
...     cameras=CameraNeeds(to=racks),
...     wireless=WirelessNeeds(to=racks),
... )
>>> best = finish(hall, [search(**hall.request()).best])[0]
>>> plans = device_plans(best)
```

## Lights

Lights go in first, since they need even spacing. Every aisle and corridor gets a line of them, with as
few as reach the level. Places on the open floor that are still too dark then get one each:

```pycon
>>> len(best.lights.lights), best.lights.draw_w
(174, 7830.0)
>>> for lane in best.lights.lanes[:3]:
...     print(lane.name, lane.count, lane.lux, lane.face_lux)
aisle row-13 to row-17 2 847.5 317.2
aisle row-14 to row-18 1 683.4 268.9
aisle row-15 to row-19 1 811.2 325.4
>>> d = plans["lights"]
```

<!-- output: d as hall-lights.svg -->
![The example hall with a line of lights along every aisle and corridor, the floor shaded paler where it gets less than 500 lux, and the average level written in each aisle](images/hall-lights.svg)

[`planning.floor.lights`](../reference/planning/floor/lights.md) works the level out point by point, 1 m
above the floor. Cabinets, trays, columns and shut doors cast shadows. It adds nothing for light thrown
back by the ceiling and the cabinets. The light is a plain diffuser, so use the maker's photometric file
and the lighting designer's calculation for the design itself.

## Cameras

Each door gets the camera that looks at it most squarely. The floor then gets, one at a time, the camera
that sees most of what is still uncovered:

```pycon
>>> [(c.name, c.job, c.rack, c.cable_m) for c in best.cameras.cameras[:3]]
[('CAM-01', 'Way in', 'MDA-A-07', 14.9), ('CAM-02', 'Exit', 'MDA-B-08', 28.7), ('CAM-03', 'floor', 'MDA-A-07', 18.6)]
>>> len(best.cameras.cameras), best.cameras.covered_pct
(25, 95.7)
>>> d = plans["cameras"]
```

<!-- output: d as hall-cameras.svg -->
![The example hall with a red camera at each door and blue cameras over the floor, what each one sees shaded, and purple squares on the floor no camera covers](images/hall-cameras.svg)

The purple squares are floor that no camera sees well enough. [Cover a lobby with
cameras](camera-coverage.md) explains how many pixels it takes to identify or observe a person.

## Access points

```pycon
>>> [(p.name, p.channel, p.rack, p.cable_m) for p in best.wireless.points]
[('AP-01', 36, 'MDA-A-08', 17.0), ('AP-02', 40, 'MDA-B-02', 8.4)]
>>> best.wireless.covered_pct
95.9
>>> d = plans["wireless"]
```

<!-- output: d as hall-wireless.svg -->
![The example hall with its access points and their channels, the floor shaded by signal, and two corners red where it is under -67 dBm](images/hall-wireless.svg)

Red is floor with less than the signal asked for. The access points are a first count, and not a design
to buy from. The 10 dB each row of cabinets takes is a guess, and the count says nothing of how many
devices one access point serves: [count them by people](wifi-floor.md) for that. If a survey finds that a row
takes more, say so:

```pycon
>>> harder = replace(hall.wireless, row_loss_db=20)
>>> from ictdesign.planning.floor.hall_wifi import place_access_points
>>> len(place_access_points(best.cameras.layout, harder).points)
4
```

## What holds them

A device hangs from the building on two rods with a strut between them, clear of everything on the way
up. In a closed aisle it is fixed to the roof. Each support is checked, and one over its rating is among
the plan's `problems`:

```pycon
>>> light = best.lights.lights[0]
>>> light.spot.on, light.spot.rod_mm
('structure', 1320.0)
>>> best.lights.problems + best.cameras.problems + best.wireless.problems
()
```

[`planning.floor.hang`](../reference/planning/floor/hang.md) says what keeps a device from hanging at any
other place.
