# The rack and its power

One rack holds the whole floor. This page fills it, checks that the switches can power their devices, and sizes the
UPS and the cooling.

## Who goes where

A patch panel and a switch alternate down the rack. Each cord then runs from a panel to the switch just above or
below it, and can be half a meter long:

```pycon
>>> from ictdesign.spaces.racks import Device, Rack, device_type, elevation, rack_report, rack_type
>>> # What goes in the rack: part, lowest unit and name
>>> equipment = [
...     ("fiber-enclosure-1u", 42, "Backbone fibers, A and B"),
...     ("cable-manager-1u", 41, "Cable manager"),
...     ("patch-panel-48-2u", 39, "Panel 1"),
...     ("switch-48-poe-1u", 38, "SW-1"),
...     ("patch-panel-48-2u", 36, "Panel 2"),
...     ("switch-48-poe-1u", 35, "SW-2"),
...     ("patch-panel-48-2u", 33, "Panel 3"),
...     ("switch-48-poe-1u", 32, "SW-3"),
...     ("patch-panel-48-2u", 30, "Panel 4"),
...     ("ups-2u", 1, "UPS-1, 3 kVA"),
... ]
>>> a01 = Rack(rack_type("generic-4-post-42u"), name="A01")
>>> a01.devices += [Device(device_type(slug), unit, name=name) for slug, unit, name in equipment]
>>> # Problems, units used and units in all
>>> report = rack_report(a01)
>>> report.problems, report.u_used, report.u_total
((), 15.0, 42)
>>> front = elevation(a01, ("front",))
```

<!-- output: front as rack-elevation.svg -->
![The front of rack A01: fiber enclosure and cable manager at the top, four patch panels with three switches between them, free space, and the UPS at the bottom](images/rack-elevation.svg)

The UPS is at the bottom because it is the heaviest part. More than half of the rack is free: for the next switch,
and for the recorders and controllers that other systems bring.

## Can the switches power everything?

Each switch has a **PoE budget**, the most power it can give to all its ports together. This guide assumes 740 W for
each, a common size. A phone is class 2 and an access point class 6:

```pycon
>>> from ictdesign.power.poe import Port, Switch, budget
>>> # Access points on each switch, and 24 phones
>>> access_points = {"SW-1": 3, "SW-2": 3, "SW-3": 2}
>>> budgets = []
>>> for name, count in access_points.items():
...     ports = [Port(f"Phone {n}", pd_class=2, length_m=35) for n in range(1, 25)]
...     # Priority 1 is served first when power is short
...     ports += [Port(f"AP {n}", pd_class=6, length_m=35, priority=1) for n in range(1, count + 1)]
...     budgets.append(budget(Switch(name, budget_w=740, pse="Type 4", base_w=90), ports))
>>> for b in budgets:
...     print(f"{b.switch.name}: {b.demand_w:.0f} W asked, {b.headroom_w:.0f} W left")
SW-1: 341 W asked, 399 W left
SW-2: 341 W asked, 399 W left
SW-3: 281 W asked, 459 W left
```

There is room for cameras and door controllers later. The access points are **spread over the three switches**, so
that when one switch fails, the floor loses a third of its Wi-Fi and not all of it.

## The UPS

The UPS carries the switches, and through them the phones and access points:

```pycon
>>> from ictdesign.power.batteries import energy_runtime_min
>>> from ictdesign.power.ups import Ups
>>> from ictdesign.power.ups import calculate as ups_result
>>> # The UPS, with its efficiency at a quarter load and at full load
>>> ups = Ups("UPS-1", module_kw=2.7, module_kva=3, efficiency=((0.25, 0.91), (1.0, 0.94)))
>>> load = ups_result(ups, budgets)
>>> round(load.load_w), round(load.load_va), load.utilization_pct, load.passes
(1369, 1441, 50.7, True)
>>> # Minutes on a 1,000 Wh battery
>>> energy_runtime_min(1000, load.load_w, efficiency=0.9)
39.4
```

With an assumed battery of 1,000 Wh, it runs for about 40 minutes. This is a rough figure from the energy alone. It
overstates the time, so take the maker's runtime table before you order. If the building has a generator, a few minutes
are enough.

## The heat that stays

Most of the power the switches draw does not stay in the room. It leaves over the data cables and warms the offices:

```pycon
>>> # Heat in the room: the switches, and what the UPS loses
>>> room_w = sum(b.heat_btu_per_h for b in budgets) / 3.412 + load.input_w - load.load_w
>>> round(load.input_w), round(room_w)
(1488, 526)
```

So the room needs cooling for this part only, with a margin for what is added. It needs it at night and at weekends as
well, when the building's air conditioning is off.

| | Watts |
| --- | --- |
| Drawn from the two circuits, at most | 1,488 |
| Sent out over the data cables | 962 |
| Left in the room as heat | 526 |

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
