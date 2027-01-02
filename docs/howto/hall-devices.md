---
index: 131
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
| `[lights]` | An average level down each aisle and corridor, and on the cabinets' fronts and rears | `lux`, `face_lux`, `type`, `height_mm` |
| `[cameras]` | A person identified at each door and observed over the floor | `doors`, `floor`, `covered_pct`, `h_px`, `hfov_deg`, `color_lux`, `to` |
| `[wireless]` | A signal over most of the open floor | `type`, `band`, `signal_dbm`, `covered_pct`, `row_loss_db`, `to` |

`to` names the racks their cables may go to. The levels in the example are made up: they come from no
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
>>> # Ask for lights, cameras and access points
>>> racks = ("MDA-*",)
>>> hall = replace(
...     example(),
...     lights=LightNeeds(lux=500, face_lux=200),
...     cameras=CameraNeeds(to=racks),
...     wireless=WirelessNeeds(to=racks),
... )
>>> # Find the best layout, then place them all
>>> best = finish(hall, [search(**hall.request()).best])[0]
>>> plans = device_plans(best)
```

## Lights

Lights go in first, since they need even spacing. Every aisle and corridor gets a line of them, with as
few as reach the level. Places on the open floor that are still too dark then get one each:

```pycon
>>> # How many lights, and the power they draw
>>> len(best.lights.lights), best.lights.draw_w
(177, 7858.8)
>>> # The light on the floor and on the cabinets, aisle by aisle
>>> for lane in best.lights.lanes[:3]:
...     print(lane.name, lane.count, lane.lux, lane.face_lux)
aisle row-13 to row-17 2 835.9 311.3
aisle row-14 to row-18 1 709.7 271.2
aisle row-15 to row-19 1 804.2 322.9
>>> d = plans["lights"]
```

<!-- output: d as hall-lights.svg -->
![The example hall with a line of lights along every aisle and corridor, the floor shaded paler where it gets less than 500 lux, and the average level written in each aisle](images/hall-lights.svg)

[`planning.floor.lights`](../reference/planning/floor/lights.md) works the level out point by point, 1 m
above the floor. Cabinets, trays, columns and shut doors cast shadows. It adds nothing for light thrown
back by the ceiling and the cabinets. The light is a plain diffuser, so use the maker's photometric file
and the lighting designer's calculation for the design itself.

What one light gives, draws, measures and weighs is a row of
[`light_fixtures.toml`](../reference/data/light_fixtures.md), which names the maker's sheet it came from.
Choose another by its `type`, and put your own figures in place of the row's:

```pycon
>>> # The light used above and a smaller one, then the smaller one with your own weight
>>> [
...     (k.name, k.light_lm, k.draw_w)
...     for k in (hall.lights.light, LightNeeds(type="slot-4ft-3400").light)
... ]
[('LED strip light, 4 ft, 5,900 lm', 5944, 44.4), ('LED slot light, 4 ft, 3,400 lm', 3400, 34)]
>>> LightNeeds(type="slot-4ft-3400", weight_kg=3).light.weight_kg
3
```

## Cameras

Each door gets the camera that looks at it most squarely. The floor then gets, one at a time, the camera
that sees most of what is still uncovered:

```pycon
>>> # Each camera, its job and its cable
>>> [(c.name, c.job, c.rack, c.cable_m) for c in best.cameras.cameras[:3]]
[('CAM-01', 'Way in', 'MDA-A-07', 14.9), ('CAM-02', 'Exit', 'MDA-B-08', 28.7), ('CAM-03', 'floor', 'MDA-B-07', 15.5)]
>>> # How many cameras, and the share of the floor they see
>>> len(best.cameras.cameras), best.cameras.covered_pct
(25, 95.5)
>>> d = plans["cameras"]
```

<!-- output: d as hall-cameras.svg -->
![The example hall with a red camera at each door and blue cameras over the floor, what each one sees shaded, and purple squares on the floor no camera covers](images/hall-cameras.svg)

The purple squares are floor that no camera sees well enough. [Cover a lobby with
cameras](camera-coverage.md) explains how many pixels it takes to identify or observe a person.

A sharp picture also takes light. Give the figures from the camera's data sheet, and each camera says how
much light falls on the face of a person who looks at it, at the darkest place it covers:

```pycon
>>> from ictdesign.planning.floor.cameras import place_cameras
>>> # The least light for a color picture and for black and white, and the reach of its infrared
>>> figures = replace(hall.cameras, color_lux=0.5, mono_lux=0.05, ir_range_m=15)
>>> checked = place_cameras(best.lights.layout, figures, best.lights)
>>> [(c.name, c.job, c.lux) for c in checked.cameras[:3]]
[('CAM-01', 'Way in', 363.8), ('CAM-02', 'Exit', 320.0), ('CAM-03', 'floor', 95.6)]
>>> # An empty result: each has enough light
>>> checked.problems
()
```

This is the light straight from the lights, so a real face gets a little more. If the hall goes dark when
nobody is in it, ask for that too:

```pycon
>>> # With the lights off, a camera sees by its own infrared
>>> dark = place_cameras(best.lights.layout, replace(figures, lights_off=True), best.lights)
>>> for p in dark.problems:
...     print(p.message)
With the lights off, CAM-03 and 22 more: at 0 lx it sees by its own infrared, which reaches 15 m; its observe band runs to 20.46 m. Add infrared or visible light, or move the camera nearer.
```

In `hall.toml` these are `color_lux`, `mono_lux`, `ir_range_m` and `lights_off` in `[cameras]`. Makers
state them at their own lens and shutter settings, so `light_factor` can ask for more than the sheet says.

## Access points

```pycon
>>> # Each access point, its channel and its cable
>>> [(p.name, p.channel, p.rack, p.cable_m) for p in best.wireless.points]
[('AP-01', 36, 'MDA-A-08', 17.0), ('AP-02', 40, 'MDA-B-02', 8.4)]
>>> # The share of the floor they serve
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
>>> # If each row blocks more signal, it takes more of them
>>> harder = replace(hall.wireless, row_loss_db=20)
>>> from ictdesign.planning.floor.hall_wifi import place_access_points
>>> len(place_access_points(best.cameras.layout, harder).points)
5
```

## Power over their cables

The switches in the racks that `to` names power the cameras and access points over their cables.
[`planning.floor.device_power`](../reference/planning/floor/device_power.md) checks each one over its own
length and adds them up by rack:

```pycon
>>> from ictdesign.planning.floor.device_power import device_power, power_problems
>>> racks = device_power(best.cameras, best.wireless)
>>> for r in racks[:3]:
...     print(r.rack, len(r.ports), "devices,", r.reserved_w, "W kept,", r.sent_w, "W sent")
MDA-A-02 3 devices, 42.0 W kept, 30.2 W sent
MDA-A-07 3 devices, 42.0 W kept, 30.2 W sent
MDA-A-08 5 devices, 101.0 W kept, 67.6 W sent
>>> # An empty result: each gets its power
>>> power_problems(racks)
[]
```

Choose the switches by the first figure, which they keep for each device's class. The second is what they
send when every device draws its usual. The devices' power comes from planning rows that need validation,
so pick the `type` in `[cameras]` and `[wireless]` nearest to yours, and give the switch's ports as `pse`:

```pycon
>>> # Cameras that turn need more than an older switch gives
>>> turning = replace(hall.cameras, type="camera-ptz", pse="Type 2")
>>> for p in power_problems(device_power(place_cameras(best.lights.layout, turning))):
...     print(p.message)
CAM-11 and 24 more can't be powered as planned: A Type 2 PSE assigns classes up to 4, not 6. Class 6 needs four-pair power; a Type 2 PSE powers two pairs.
```

`ictutils hall-plan` says both of the best layout. The cables are taken as 23 AWG with 10 m of cords.
[`power.poe`](../reference/power/poe.md) works out the heat of cables in a bundle, which this leaves out.

## What holds them

A light or an access point hangs from the building on two rods with a strut between them. A camera hangs on
one rigid pole, since rods let it sway and blur the picture. The way up is clear of everything, and in a
closed aisle the device is fixed to the roof. Each support is checked, and one over its rating, or a pole
no maker makes so long, is among the plan's `problems`:

```pycon
>>> # What a light hangs from, and how long its rod is
>>> light = best.lights.lights[0]
>>> light.spot.on, light.spot.rod_mm
('structure', 1307.0)
>>> # An empty result: everything has a place
>>> best.lights.problems + best.cameras.problems + best.wireless.problems
()
```

The poles are in [`device_poles.toml`](../reference/data/device_poles.md), and
[`supports.poles`](../reference/supports/poles.md) picks one by its length and the camera's weight.
[`planning.floor.hang`](../reference/planning/floor/hang.md) says what keeps a device from hanging at any
other place.

Their weight counts too. The [structural loads](structural-loads.md) and the [ceiling grid](ceiling-grid.md)
of the hall take every rod and pole as one point:

```pycon
>>> from ictdesign.planning.floor.hall_results import device_loads
>>> points = device_loads(best)
>>> # Rods and poles, and what hangs from them in kilograms
>>> len(points), round(sum(p.kg for p in points))
(383, 1757)
```

A device on a closed aisle's roof isn't counted, since the cabinets carry that roof. Racking isn't either, as
no device hangs from it. A pole counts at its shortest, and only if its maker gives its weight.

## Put them in the model and the parts list

`ictutils hall-plan --model`, with `--out`, also writes `layout-1.ifc`, a building model to open in Revit or
any IFC viewer, and `layout-1-parts.csv`, what to buy. Both have the trays, their supports and the devices
with theirs. [`planning.floor.hall_parts`](../reference/planning/floor/hall_parts.md) makes them:

```pycon
>>> from ictdesign.planning.floor.hall_parts import hung, materials, model
>>> # What to order for them
>>> for quantity, unit, part, name, _ in materials(best):
...     if part.startswith(("generic:camera", "generic:access", "generic:light", "generic:pole")):
...         print(quantity, unit, name)
25 each Camera
2 each Access point
177 each Light
25 each Telescopic ceiling pole
100 each Anchor for a ceiling pole's plate
>>> # They are in the building model too
>>> devices = {d.key for d in hung(best)}
>>> built = model(best)
>>> sorted({e.ifc_class for e in built.elements if e.key in devices})
['IfcAudioVisualAppliance', 'IfcCommunicationsAppliance', 'IfcLightFixture']
```

```pycon
>>> from ictdesign.ifc.view import model_view
>>> # One corner of the hall in 3D
>>> corner = [
...     e
...     for e in built.elements
...     if e.origin[0] < 13500
...     and e.origin[1] > -9500
...     # A light is a keepout of the plan too: keep it and its support, and leave out the others
...     and (not e.key.startswith("keepout:") or e.key.partition(":support")[0] in devices)
... ]
>>> part = replace(built, elements=corner, spaces=[], zones=[])
>>> view = model_view(part, azimuth_deg=35, elevation_deg=30, labels=False)
```

<!-- output: view as hall-devices-model.svg -->
![A corner of the example hall in 3D: rows of black cabinets under yellow basket trays, with lights along the aisles and the corridor and blue cameras, each light on a strut and two rods and each camera on one pole](images/hall-devices-model.svg)

The camera and access point cables are counted as Category 6A. Cameras, access points and lights carry no
product name: put in the ones you buy.

## When the layout changes

Rows shift and doors move after the devices are placed.
[`planning.floor.device_moves`](../reference/planning/floor/device_moves.md) takes the devices along: a camera
goes with its door, a device over an aisle with the aisle, and the others with the nearest cabinet. It then
checks them all again. Here the architect moves the exit 3 m north and adds a column:

```pycon
>>> from ictdesign.geometry.plan import rect
>>> from ictdesign.planning.floor.device_moves import move_devices
>>> from ictdesign.spaces.floor import Keepout
>>> # The hall with its exit moved and one more column
>>> floor = best.layout.floor
>>> things = [Keepout("A4", rect(20300, 9700, 400, 400), "column")]
>>> for k in floor.keepouts:
...     if k.name == "Exit":
...         k = replace(k, outline=tuple((x, y - 3000) for x, y in k.outline))
...     things.append(k)
>>> changed = replace(best.layout, floor=replace(floor, keepouts=things))
>>> # What goes along, and what no longer holds
>>> after = move_devices(changed, cameras=best.cameras, wireless=best.wireless, lights=best.lights)
>>> for move in after.moves:
...     print(move)
L-066 is left out: A4 is in the way, and nothing near is clear.
CAM-02 goes 0.3 m east and 3 m north with door Exit, clear of Row 28 tray.
>>> for p in after.problems[1:]:
...     print(p.message)
0.4 % of the open floor gets less than 200 lux; the darkest place, 20.5 m east and 10.5 m south of the plan's corner, gets 110.
```

The devices keep their names, and none is added, so a drawing or a cable list already sent out still fits. To
have the fewest devices for the new layout, run `ictutils hall-plan` again. `after` has the new plans, so
`replace(best, layout=after.layout, lights=after.lights, cameras=after.cameras, wireless=after.wireless)`
gives the drawings and the parts list above for the changed hall.

A display hangs the same way: see [hang a display](strut-frames.md#hang-a-display).

[Check your layouts when the building changes](building-changes.md) does the same for the cabinets and trays
when a newer building model arrives.
