---
index: 398
group: "A/V"
summary: "the rooms and the cables between them, the head-end rack elevation, and the cable and device schedules."
---

# Draw an A/V system's riser, rack and schedules

Once an A/V system is an [`av.signal`](../reference/av/signal.md) graph, the same graph gives
its riser, its equipment rack and its cable and device schedules.
[`schematic.av.av_riser`](../reference/schematic/av.md) draws the rooms and the cables between
them, and [`av.equipment`](../reference/av/equipment.md) racks the head-end devices and writes
the schedules. The rack devices are generic rows of
[`av_equipment.toml`](../reference/data/av_equipment.md), and every value is pending validation
(#411).

## The system

Two meeting rooms on one floor send their pictures over HDBaseT to a switcher in the
telecommunications room, which sends them back to each room's display. The room's ceiling
microphone and the DSP join the A/V network switch:

```pycon
>>> from ictdesign.av.signal import Device, Link, Port, SignalGraph, check
>>> rack_room, conf, training = "AV rack, TR 2", "Conference 2.104", "Training 2.110"
>>> # Each device says which room it stands in
>>> g = SignalGraph(
...     (
...         Device(
...             "SW-1",
...             "switcher",
...             (
...                 Port("IN 1", "hdbaset", "in"),
...                 Port("IN 2", "hdbaset", "in"),
...                 Port("OUT 1", "hdbaset", "out"),
...                 Port("OUT 2", "hdbaset", "out"),
...             ),
...             room=rack_room,
...         ),
...         Device("DSP-1", "dsp", (Port("LAN", "ethernet"),), room=rack_room),
...         Device("AMP-1", "amplifier", (), room=rack_room),
...         Device(
...             "NET-1",
...             "network-switch",
...             (Port("1", "ethernet"), Port("2", "ethernet")),
...             room=rack_room,
...         ),
...         Device("TX-1", "transmitter", (Port("OUT", "hdbaset", "out"),), room=conf),
...         Device("DISP-1", "display", (Port("HDBT", "hdbaset", "in"),), room=conf),
...         Device("MIC-1", "microphone", (Port("LAN", "ethernet"),), room=conf),
...         Device("TX-2", "transmitter", (Port("OUT", "hdbaset", "out"),), room=training),
...         Device("DISP-2", "display", (Port("HDBT", "hdbaset", "in"),), room=training),
...     ),
...     (
...         Link("TX-1", "OUT", "SW-1", "IN 1", "hdbaset", 40),
...         Link("SW-1", "OUT 1", "DISP-1", "HDBT", "hdbaset", 42),
...         Link("TX-2", "OUT", "SW-1", "IN 2", "hdbaset", 60),
...         Link("SW-1", "OUT 2", "DISP-2", "HDBT", "hdbaset", 62),
...         Link("MIC-1", "LAN", "NET-1", "1", "ethernet-copper", 45),
...         Link("DSP-1", "LAN", "NET-1", "2", "ethernet-copper", 1),
...     ),
... )
>>> # One finding: nothing is linked to the amplifier yet
>>> [p.kind for p in check(g)]
['unconnected']

```

The amplifier has no links yet, so `check` warns that nothing reaches it.

## The riser

`av_riser` draws each room as a box listing its devices, top to bottom in the order you give,
with the cables between rooms bundled by signal:

```pycon
>>> from ictdesign.schematic.av import av_riser
>>> # One column for each room, with the cables between them
>>> d = av_riser(g, [conf, rack_room, training], title="Floor 2: A/V riser")

```

<!-- output: d as av-riser.svg -->
![The floor 2 A/V riser: Conference 2.104 at the top with TX-1, DISP-1 and MIC-1, joined to the AV rack in TR 2 by 2 HDBaseT cables in violet and 1 Ethernet cable in black; below the rack, Training 2.110 with TX-2 and DISP-2, joined by 2 HDBaseT cables; a legend names the two signals](images/av-riser.svg)

## The rack

`rack_devices` picks the devices in a room that go in a rack, and `rack` stacks them from the
top down as a [`spaces.racks`](../reference/spaces/racks.md) rack, a blank unit between them
when `spacing` asks for one. [`spaces.racks.elevation`](../reference/spaces/racks.md) draws it,
and `spaces.racks.check` checks its space, weight and power:

```pycon
>>> from ictdesign.av.equipment import rack, rack_devices
>>> from ictdesign.spaces.racks import check as check_rack
>>> from ictdesign.spaces.racks import elevation
>>> # The devices to rack, then a rack filled from the top with gaps for air
>>> rack_devices(g, rack_room)
['SW-1', 'DSP-1', 'AMP-1', 'NET-1']
>>> r = rack(g, rack_devices(g, rack_room), name="AV-1", spacing=True)
>>> [(dev.label, dev.position) for dev in r.devices]
[('SW-1', 12.0), ('DSP-1', 10.0), ('AMP-1', 7.0), ('NET-1', 5.0)]
>>> check_rack(r).problems
()
>>> d = elevation(r)

```

<!-- output: d as av-rack.svg -->
![The AV-1 wall cabinet, 12U, front and rear: SW-1 at unit 12 in blue, DSP-1 at 10 in red, the 2U amplifier AMP-1 at 7 and 8 in dark red and seen from behind on the rear face, and the network switch NET-1 at 5 in black, a blank unit between each](images/av-rack.svg)

## The cable and device schedules

`cable_schedule` and `device_schedule` give the schedules as
[`draw.sheets.Table`](../reference/draw/sheets.md)s, for a sheet or for CSV:

```pycon
>>> from ictdesign.av.equipment import cable_schedule, device_schedule
>>> from ictdesign.draw import Drawing
>>> # One row for each cable
>>> cables = cable_schedule(g)
>>> cables.rows[2]
('C-003', 'TX-2', 'OUT', 'SW-1', 'IN 2', 'hdbaset', 'HDBaseT over category 6A', '60', '100')
>>> d = Drawing(title="A/V cable schedule").add(*cables.draw(0, 0)).fit(4)

```

<!-- output: d as av-cable-schedule.svg -->
![The A/V cable schedule: six cables, C-001 to C-006, each with both ends and ports, its signal, its transport, its length and the length the transport plans on](images/av-cable-schedule.svg)

```pycon
>>> # One row for each device
>>> devices = device_schedule(g)
>>> devices.rows[0]
('SW-1', 'Switcher', 'AV rack, TR 2', '2 hdbaset in; 2 hdbaset out', '4')
>>> d = Drawing(title="A/V device schedule").add(*devices.draw(0, 0)).fit(4)

```

<!-- output: d as av-device-schedule.svg -->
![The A/V device schedule: nine devices with their tags, kinds, rooms and ports by signal and direction](images/av-device-schedule.svg)

## Learn more

- [Check an A/V system's signal flow and label its cables](av-signal-flow.md) for the graph
  and its signal flow diagram.
- [`av.equipment`](../reference/av/equipment.md) and
  [`schematic.av`](../reference/schematic/av.md) in the API reference.
