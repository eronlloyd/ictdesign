---
index: 135
group: "Power and bonding"
summary: "each switch's PoE budget by class, what it draws from the wall, a rack UPS sized from the budgets with its runtime and heat, and its one-line."
---

# Size an IDF UPS from the closet's PoE budget

Most of what a telecom closet's UPS carries goes out over PoE: access points, cameras and
phones that go dark when the switches do. This guide starts from the devices on each switch,
works out what each switch draws from the wall with
[`power.poe`](../reference/power/poe.md), and hands those budgets straight to
[`power.ups`](../reference/power/ups.md) to size the UPS, its runtime and the heat it leaves
in the room. The [power topic guide](../topics/power.md) says where this work sits in an ICT
design, and the [−48 V guide](dc-power.md) does the same for a DC plant.

## The devices on each switch

IDF-2 has two access switches. SW1 powers twelve Wi-Fi 7 access points at Class 6 and eight
cameras at Class 4; SW2 powers forty phones at Class 2. Each `Port` carries its device's
class and its cable's length, and the access points get priority 1, so the switch keeps them
if it runs short:

```pycon
>>> from ictdesign.copper.poe import Port, Switch
>>> from ictdesign.power.poe import budget
>>> # The first switch, and what it powers
>>> sw1 = Switch("IDF-2 SW1", budget_w=740, pse="Type 4", base_w=90)
>>> aps = [Port(f"AP-{i}", pd_class=6, length_m=70, priority=1) for i in range(1, 13)]
>>> cams = [Port(f"CAM-{i}", pd_class=4, length_m=60) for i in range(1, 9)]
>>> # Does it have enough power to give?
>>> b1 = budget(sw1, aps + cams)
>>> b1.demand_w, b1.headroom_w
(960.0, -220.0)
>>> # What it would leave off
>>> print(b1.failures[0])
PoE demand is 960 W against a 740 W budget; the switch would deny CAM-8, CAM-7, CAM-6, CAM-5, CAM-4, CAM-3, CAM-2, CAM-1.

```

By class, as a switch reserves power before LLDP has spoken, the access points take 720 W
and the cameras 240 W, and the 740 W budget of one power supply leaves every camera dark.
Counting what each device draws over its own cable (`method="draw"`) does not save it either:

```pycon
>>> # Count what the devices draw, not what their class allows: still too much
>>> budget(sw1, aps + cams, method="draw").demand_w
873.56

```

So SW1 gets its second power supply, for a 1,440 W budget. SW2's phones fit in one:

```pycon
>>> # A larger power supply
>>> sw1 = Switch("IDF-2 SW1", budget_w=1440, pse="Type 4", base_w=90)
>>> b1 = budget(sw1, aps + cams)
>>> b1.passes, b1.headroom_w
(True, 480.0)
>>> # The second switch, with forty phones
>>> sw2 = Switch("IDF-2 SW2", budget_w=370, pse="Type 2", base_w=70)
>>> b2 = budget(sw2, [Port(f"PH-{i}", pd_class=2, length_m=50) for i in range(1, 41)])
>>> b2.passes, b2.demand_w
(True, 268.0)

```

## What each switch draws from the wall

A switch's own electronics (`base_w`) and its power supply's losses come on top of the PoE.
`ac_input_w` is what the switch takes from its outlet, `ups_va` that over the power factor,
and `heat_btu_per_h` what stays in the closet, the AC input less the power sent down the
cables:

```pycon
>>> # What each takes from the wall, and the heat it gives
>>> b1.ac_input_w, b1.ups_va, b1.heat_btu_per_h
(1166.67, 1228.07, 705.2)
>>> b2.ac_input_w, b2.ups_va, b2.heat_btu_per_h
(375.56, 395.33, 367.0)

```

Sizing by class is the safe choice for a UPS: it is what the switches will reserve, whatever
the devices draw on a given day.

## Size the UPS

`power.ups.calculate` takes the budgets as loads, beside plain watts for anything else on the
UPS, here a 150 W router. A 3 kVA line-interactive rack UPS with one string of 24 cells
carries the closet. The discharge table below has example numbers only: use the battery
maker's own:

```pycon
>>> from ictdesign.power.batteries import Battery, DischargeTable
>>> from ictdesign.power.ups import Ups, calculate
>>> # How long the battery gives each load, from its data sheet
>>> table = DischargeTable((5, 10, 15, 30, 60, 120), (420, 290, 225, 140, 80, 45), end_v_per_cell=1.75)
>>> ups = Ups(
...     "IDF-2 UPS",
...     module_kw=2.7,
...     module_kva=3.0,
...     mode="line-interactive",
...     efficiency=((0.5, 0.95), (1.0, 0.96)),
...     battery=Battery("IDF-2 battery", cells=24, table=table),
... )
>>> # Both switches, and 150 W for a router
>>> loads = [b1, b2, 150]
>>> r = calculate(ups, loads, runtime_target_min=15)
>>> # The load, and how much of the UPS it uses
>>> r.load_w, round(r.load_va), r.utilization_pct
(1692.23, 1781, 62.7)
>>> # Minutes on battery: when new, then when old
>>> round(r.runtime_min), round(r.runtime_aged_min), r.passes
(66, 50, True)
>>> r.heat_btu_per_h
287.7

```

The UPS runs at 63 % of its 2.7 kW, and the battery holds for 66 minutes new and 50 at the end
of its life, when it has lost a fifth of its capacity. The closet's cooling has to take the
switches' 1,072 BTU/h and the UPS's 288 BTU/h, besides the router.

## Draw it

`schematic.models.from_ups` draws the one-line, with each switch's AC input as a load:

```pycon
>>> from ictdesign.schematic.models import from_ups
>>> # Draw it as one line
>>> d = from_ups(ups, loads, result=r, names=("SW1", "SW2", "Router"))
```

<!-- output: d as idf-ups-one-line.svg -->
![The IDF-2 UPS one-line: utility input and breaker, the line-interactive UPS with its battery, the static and maintenance bypasses, the output panel and three loads, SW1 at 1,166.67 W, SW2 at 375.56 W and the router at 150 W, with the load against the UPS's capacity, the heat and the runtime new and at end of life under it](images/idf-ups-one-line.svg)

Each switch's own PoE single line, with every device and its home run, comes from
`from_poe`, as the [schematics guide](schematics.md) shows.

## Where the numbers come from

The PoE classes and PSE types are the Ethernet Alliance's 802.3bt overview's, the UPS modes
as a maker's white paper names them, and the battery's aging factor (1.25, replacement at
80 % of capacity) a public restatement of IEEE practice, all still to be checked against the
standards. A switch's `base_w`, its power supply's efficiency and power factor, and the UPS's
efficiency curve are the makers': take them from the datasheets.
