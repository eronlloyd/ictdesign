---
index: 172
group: "Wireless"
summary: "access point count from people and from predicted coverage, a channel plan at 40 and 80 MHz with and without DFS, two cables and a PoE class per access point, the switch's budget, and the schedule."
---

# Count, channel and power a floor's Wi-Fi access points

How many access points does a floor need? Two answers matter: how many it takes to serve the
people, and how many it takes to reach the corners. This guide works out both for one open floor,
gives each access point a channel, then cables and powers them. The steps use
[`network.wireless.wifi`](../reference/network/wireless/wifi.md) and
[`cabling.devices`](../reference/cabling/devices.md).

!!! warning "Planning values"

    The access point types and channel lists are generic rows marked needs validation. A
    prediction doesn't replace a survey on site, above all for what the neighbors transmit.

## Count for the people

Start with the devices. Level 3 seats 120 people with two devices each, and we plan 40 active
devices to an access point. That last number is a design choice. Your access point's maker and the
applications decide it:

```pycon
>>> import math
>>> # People, devices each, and devices for each access point
>>> people, devices_each, per_ap = 120, 2, 40
>>> # Round up to whole access points
>>> aps = math.ceil(people * devices_each / per_ap)
>>> aps
6
```

## Place them, with their outlets

The floor is 48 by 24 m with the telecommunications room in a corner. Six access points make a
grid of two rows, each with a two-jack ceiling outlet, because TIA TSB-162 recommends two cables
to every access point:

```pycon
>>> from ictdesign.cabling.devices import AccessSwitch, check
>>> from ictdesign.cabling.horizontal import Jack, Outlet
>>> from ictdesign.network.wireless.wifi import AccessPoint
>>> from ictdesign.spaces.floor import Floor, Layout, Space, rect
>>> from ictdesign.spaces.racks import Rack, rack_type
>>> # A telecom room and an open office
>>> tr = Space("telecommunications-room", "TR-3", rect(0, 0, 4000, 5000))
>>> office = Space("work-area", "Open office", rect(4000, 0, 44000, 24000))
>>> lay = Layout(Floor("Level 3", rect(0, 0, 48000, 24000)), spaces=[tr, office])
>>> # One rack in the telecom room
>>> _ = lay.place(Rack(rack_type("generic-cabinet-42u-600x1070"), name="A01"), 1500, 1500, space=tr)
>>> # Six places on an even grid
>>> points = [(x, y) for x in (8000, 24000, 40000) for y in (6000, 18000)]
>>> # An outlet and an access point at each
>>> for i, (x, y) in enumerate(points, 1):
...     jacks = tuple(Jack(link=f"3TR.A01-40:{port:02}") for port in (2 * i - 1, 2 * i))
...     lay.outlets.append(
...         Outlet(
...             f"3-AP{i}",
...             x,
...             y,
...             faceplate="2-port-ceiling",
...             use="wireless",
...             served_from="TR-3",
...             jacks=jacks,
...         )
...     )
...     lay.devices.append(AccessPoint(f"AP-{i}", x, y, type="wifi6e-tri-band", outlet=f"3-AP{i}"))
```

## Check the coverage

A concrete wall and a plasterboard one cross the floor. We ask for −67 dBm, a common target for
voice, at 6 GHz, the band that carries least far:

```pycon
>>> from ictdesign.network.wireless.materials import Wall
>>> from ictdesign.network.wireless.wifi import coverage
>>> # Two walls across the floor
>>> walls = [
...     Wall((16000, 0), (16000, 24000), "concrete", 0.15),
...     Wall((32000, 0), (32000, 24000), "plasterboard", 0.026),
... ]
>>> # How strong is 6 GHz everywhere?
>>> cov = coverage(lay, "6 GHz", walls=walls)
>>> # The share of the floor at -67 dBm or better
>>> cov.share(-67.0)
1.0
```

What if we had only looked at the area? One access point in the middle of the floor leaves
everything behind the concrete wall short:

```pycon
>>> # Compare with one access point in the middle
>>> one = Layout(lay.floor, spaces=lay.spaces)
>>> one.devices.append(AccessPoint("AP-1", 24000, 12000, type="wifi6e-tri-band"))
>>> alone = coverage(one, "6 GHz", walls=walls)
>>> # It covers two thirds
>>> round(alone.share(-67.0), 2)
0.67
>>> from ictdesign.network.wireless.heatmap import heat_map
>>> from ictdesign.network.wireless.placement import PlacedAntenna, Placement
>>> # Show it as colors
>>> d = heat_map(
...     alone,
...     lay.floor.outline,
...     threshold_dbm=-67,
...     walls=walls,
...     placement=Placement((PlacedAntenna("AP-1", 24000, 12000),)),
...     title="Level 3, one access point, 6 GHz",
... )
```

<!-- output: d as wifi-floor-one.svg -->
![Level 3 with one access point in the middle: the west third of the floor, behind the concrete wall, is under −67 dBm](images/wifi-floor-one.svg)

With all six in place, nothing is left under the target:

```pycon
>>> # All six, in the same colors
>>> after = heat_map(
...     cov,
...     lay.floor.outline,
...     threshold_dbm=-67,
...     walls=walls,
...     placement=Placement(tuple(PlacedAntenna(d.tag, d.x_mm, d.y_mm) for d in lay.devices)),
...     title="Level 3, six access points, 6 GHz",
... )
```

<!-- output: after as wifi-floor-six.svg -->
![The same floor with six access points in two rows: every cell is over −67 dBm](images/wifi-floor-six.svg)

On this floor the people set the count. In a warehouse it is usually the coverage.

## Give each one a channel

Access points on the same channel take turns, so neighbors need different ones. Wide channels are
faster, and there are fewer of them. Some of the 5 GHz band also has to make way for radar (DFS):

```pycon
>>> from ictdesign.network.wireless.wifi import channels
>>> # How many channels are there at each width?
>>> for width_mhz in (20, 40, 80, 160):
...     every, no_dfs = channels("5 GHz", width_mhz), channels("5 GHz", width_mhz, dfs=False)
...     print(
...         width_mhz,
...         "MHz:",
...         len(every),
...         "channels,",
...         len(no_dfs),
...         "without DFS,",
...         len(channels("6 GHz", width_mhz)),
...         "at 6 GHz",
...     )
20 MHz: 25 channels, 9 without DFS, 59 at 6 GHz
40 MHz: 12 channels, 4 without DFS, 29 at 6 GHz
80 MHz: 6 channels, 2 without DFS, 14 at 6 GHz
160 MHz: 2 channels, 0 without DFS, 7 at 6 GHz
```

[`assign_channels`](../reference/network/wireless/wifi.md) gives each access point the channel
whose nearest other user is farthest away:

```pycon
>>> from ictdesign.network.wireless.wifi import assign_channels
>>> # Give each access point a channel
>>> plan = assign_channels(lay, "5 GHz", 40, dfs=False)
>>> # The channel numbers
>>> {tag: c.number for tag, c in plan.channels.items()}
{'AP-1': 38, 'AP-2': 46, 'AP-3': 151, 'AP-4': 159, 'AP-5': 46, 'AP-6': 38}
>>> # How far apart the closest two on one channel are, in meters
>>> plan.closest_m
34.2
>>> # With the radar channels too, none are shared
>>> assign_channels(lay, "5 GHz", 40).closest_m is None
True
>>> # At 6 GHz there is one for each
>>> [c.number for c in assign_channels(lay, "6 GHz", 80).channels.values()]
[7, 23, 39, 55, 71, 87]
```

Without DFS, four 40 MHz channels have to serve six access points, and the closest pair on one
channel is given above in meters. With DFS, or at 6 GHz, every access point gets its own. It is
a first plan for one floor. The floors above and below and the network next door come from the
survey.

## Cable and power them

This type uses one of its two cables. The other is there for the next generation, which often
wants both. Put a PoE switch in the rack. A tri-band access point asks for Class 5, which a Type 2 switch
can't give:

```pycon
>>> # A switch to power them
>>> lay.switches.append(AccessSwitch("SW1", rack="A01", budget_w=370, pse="Type 2"))
>>> # It can't give them enough
>>> print(check(lay)[0].message)
Device AP-1 asks for class 5; SW1's Type 2 ports give up to class 4.
>>> # Use a stronger one
>>> lay.switches[0] = AccessSwitch("SW1", rack="A01", budget_w=370, pse="Type 3")
>>> # An empty list: that solved it
>>> check(lay)
[]
>>> from ictdesign.cabling.devices import poe_budget
>>> # What they ask for in all
>>> budget = poe_budget(lay)["SW1"]
>>> # Watts used, and watts left
>>> budget.demand_w, budget.headroom_w
(270.0, 100.0)
```

## The schedule

```pycon
>>> from ictdesign.draw import Drawing
>>> from ictdesign.network.wireless.wifi import schedule_table
>>> # List the access points in a table
>>> table = schedule_table(lay)
>>> # Put it on a sheet
>>> sheet = Drawing(title="Access point schedule, Level 3").add(*table.draw(0, 0)).fit(4)
```

<!-- output: sheet as wifi-floor-schedule.svg -->
![The access point schedule for Level 3: six Wi-Fi 6E access points with their bands, streams, height, outlet, cable, switch port, PoE class and draw](images/wifi-floor-schedule.svg)

## Learn more

- [Calibrate a Wi-Fi prediction with a survey](wifi-survey.md): readings from the site, a wrong wall and
  a corrected map
- [Hang cameras, access points and lights](hall-devices.md): access points placed over a data hall, with
  its rows of cabinets in the way
- [Work an indoor RF link budget](rf-link-budget.md): the path and wall losses behind the map
- [Place outlets and link them to the telecom room](horizontal-cabling.md): the cables in detail
- [Wi-Fi bands and wall loss](../resources/reference-sheets.md#wi-fi-bands-and-wall-loss-24-5-and-6-ghz): on
  one page
