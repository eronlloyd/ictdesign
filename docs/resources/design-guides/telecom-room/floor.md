# The floor and its outlets

This page places the 84 outlets of Level 3, gives every jack a port and a label, and checks that each cable
can reach the room.

## The floor

The floor is 40 m by 24 m. The room stands in the core between two open offices, near the middle of what it
serves. [`spaces.floor`](../../../reference/spaces/floor.md) holds the model:

```pycon
>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Space, floor_plan, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # One telecommunications room serves the whole floor
>>> room = Space("telecommunications-room", "TR-3", rect(18000, 10000, 4200, 3600))
>>> floor = Floor(
...     "Level 3",
...     rect(0, 0, 40000, 24000),
...     keepouts=[
...         Keepout("Stairs and lifts", rect(16000, 5500, 8000, 3000)),
...         Keepout("Restrooms", rect(16000, 15000, 8000, 3500)),
...     ],
... )
>>> areas = {
...     "West office": rect(0, 0, 16000, 24000),
...     "East office": rect(24000, 0, 16000, 24000),
...     "Meeting 1": rect(16000, 0, 4000, 5000),
...     "Meeting 2": rect(20000, 0, 4000, 5000),
...     "Meeting 3": rect(16000, 19000, 4000, 5000),
...     "Meeting 4": rect(20000, 19000, 4000, 5000),
... }
>>> level = Layout(floor, name="Level 3", spaces=[room])
>>> # Each area is served by that room
>>> level.spaces += [Space("work-area", name, area, served_by=room) for name, area in areas.items()]
>>> for name, x in (("A01", 18900), ("A02", 19600)):
...     _ = level.place(Rack(rack_type("generic-4-post-42u"), name=name), x, 11300)
```

## The outlets

Each jack takes the next port on the patch panels. The port's name is also the name of the cable and of the
jack: `3TR.A01-39:07` is floor 3, its TR, rack A01, the panel at unit 39, port 7. The pattern is that of
ANSI/TIA-606.

```pycon
>>> # Jacks take panel ports in order, from the top panel down
>>> ports = iter(f"3TR.A01-{unit}:{port:02d}" for unit in (39, 36, 33, 30) for port in range(1, 49))
>>> def place(tag, x, y, faceplate, use="data"):
...     jacks = (Jack("cat6a", next(ports)), Jack("cat6a", next(ports)))
...     level.outlets.append(
...         Outlet(tag, x, y, faceplate=faceplate, use=use, served_from="TR-3", jacks=jacks)
...     )
>>> # A desk outlet every 3.5 m across and 2.4 m up
>>> desks = [
...     (x, y)
...     for x in (2500, 6000, 9500, 13000, 27000, 30500, 34000, 37500)
...     for y in range(2400, 24000, 2400)
... ]
>>> for n, (x, y) in enumerate(desks, 1):
...     place(f"3-{n:03d}", x, y, "4-port-furniture")
>>> for n, (x, y) in enumerate([(18000, 2500), (22000, 2500), (18000, 21500), (22000, 21500)], 1):
...     place(f"3-M{n}", x, y, "4-port-floor", "av")
>>> access_points = [(x, y) for x in (4250, 11250, 28750, 35750) for y in (6000, 18000)]
>>> for n, (x, y) in enumerate(access_points, 1):
...     place(f"3-AP{n}", x, y, "2-port-ceiling", "wireless")
>>> # Outlets, and the cables to them
>>> len(level.outlets), sum(len(outlet.jacks) for outlet in level.outlets)
(84, 168)
>>> from ictdesign.spaces.walls import WallOpening, plan_shapes, walls
>>> # Draw the plan, then add the room's walls and its door
>>> door = WallOpening(3, 900, 2100, name="Door", hinge="end", swing="out", offset_mm=300)
>>> shell = plan_shapes(walls(room.outline), [door])
>>> plan = floor_plan(level, title="Level 3: outlets").add(*shell)
```

<!-- output: plan as floor-plan.svg -->
![The plan of Level 3: 72 desk outlets in two open offices, four floor boxes in the meeting rooms, eight ceiling outlets, and room TR-3 with two racks in the core](images/floor-plan.svg)

An outlet is drawn as a triangle, the usual sign on telecom plans. A square around it means a floor box, and a
circle means the ceiling.

## The checks

```pycon
>>> from ictdesign.cabling.horizontal import check
>>> from ictdesign.spaces.sizing import check as check_size
>>> # Empty results: every link is short enough, and the room is large enough
>>> check(level), check_size(level)
([], [])
```

No port is used twice, every outlet is served, each work area has enough jacks, and the room is large enough
for its floor.

## How long the cables are

```pycon
>>> from ictdesign.cabling.horizontal import links
>>> # The shortest link, the longest, and all of them together
>>> lengths_m = sorted(link.length_m for link in links(level))
>>> lengths_m[0], lengths_m[-1], round(sum(lengths_m))
(13.508, 35.208, 4061)
```

The lengths are estimates. They run square to the walls through the ceiling, with the drops at both ends and
some slack. The longest is well under 90 m, because the room is central. In a corner of the floor, the same
room would have needed far longer cables.

Cable comes in boxes or reels of 305 m, and the end of each is wasted. Allow 10 %:

```pycon
>>> from math import ceil
>>> # Boxes of 305 m, with 10 % for waste
>>> ceil(sum(lengths_m) * 1.10 / 305)
15
```

## The schedule

The installer works from a list with one line for each cable:

```pycon
>>> from ictdesign.cabling.horizontal import cable_schedule
>>> # The first rows of the schedule
>>> for row in cable_schedule(level)[:3]:
...     print(row)
('3TR.A01-30:01', '3-M1', 1, 'cat6a', '', '10.4', '4.0', '3.3', '17.8', 'estimated')
('3TR.A01-30:02', '3-M1', 2, 'cat6a', '', '10.4', '4.0', '3.3', '17.8', 'estimated')
('3TR.A01-30:03', '3-M2', 1, 'cat6a', '', '12.0', '4.0', '3.3', '19.4', 'estimated')
>>> from ictdesign.cabling.labels import check as check_labels, label_csv
>>> # Labels follow the rules, one line for each
>>> check_labels(level), len(label_csv(level).splitlines()) - 1
([], 420)
```

The same model writes the labels for the label printer: each outlet, jack and cable, with cables labeled at
both ends.

## Wi-Fi

Most of the devices on the floor have no cable at all. The access points decide how well those work, so they
are placed before the ceiling is drawn. [`network.wireless.wifi`](../../../reference/network/wireless/wifi.md)
predicts the signal from generic access points:

```pycon
>>> from ictdesign.network.wireless.heatmap import heat_layer
>>> from ictdesign.network.wireless.wifi import AccessPoint, coverage
>>> # An access point 500 mm from each ceiling outlet
>>> for n, (x, y) in enumerate(access_points, 1):
...     level.devices.append(
...         AccessPoint(f"AP-{n}", x, y + 500, type="wifi6e-tri-band", outlet=f"3-AP{n}")
...     )
>>> # The share of the floor with at least -67 dBm
>>> for band in ("5 GHz", "6 GHz"):
...     print(band, coverage(level, band).share(-67))
5 GHz 1.0
6 GHz 1.0
>>> heat = floor_plan(
...     level,
...     outlets=False,
...     title="Level 3: Wi-Fi at 6 GHz",
...     coverage=heat_layer(coverage(level, "6 GHz"), floor.outline, threshold_dbm=-67, font=300),
... ).add(*shell)
```

<!-- output: heat as wifi-plan.svg -->
![The predicted 6 GHz signal on Level 3 from eight access points: well above the target over the whole floor, strongest near each access point](images/wifi-plan.svg)

A signal of -67 dBm is a common target for voice and video calls, and the whole floor is above it. The prediction leaves out the walls of the core and the meeting
rooms, so it flatters them. Survey the finished floor before you accept it, and see [Predict the Wi-Fi
coverage](../../../howto/horizontal-cabling.md#predict-the-wi-fi-coverage) to add walls.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
