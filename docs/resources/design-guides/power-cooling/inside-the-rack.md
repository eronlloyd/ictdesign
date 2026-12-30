# Inside the rack

This page settles what happens between the tap box and the chip. The rack's maker decides most of it. It matters to
you for three reasons: the power shelves take rack units, their monitoring needs network ports, and an uneven
load trips a breaker that looks big enough.

## From three phases to 50 volts

The servers in a rack like this have no power supplies of their own. **Power shelves** turn the busway's AC into about
50 V DC, and a **busbar** down the back of the rack carries it to every tray:

```pycon
>>> from ictdesign.spaces.rack_equipment import equipment
>>> # A power shelf, and the modules it holds
>>> shelf = equipment("power-shelf-72kw")
>>> [(module.name, count) for module, count in shelf.holds]
[('Power monitoring module', 1), ('Power supply module, 12 kW', 6)]
>>> shelf.supply_w
60000
>>> for spec in shelf.power:
...     print(spec.direction, spec.quantity, "x", spec.text())
in 2 x Three-phase AC, 400 to 480 V, 50 to 60 Hz
out 1 x DC, 49 to 50 V
```

Six modules of 12 kW, and 60 kW to count on, because one of the six may fail. How many shelves does a 120 kW rack need?

```pycon
>>> from math import ceil
>>> # Shelves needed for 120 kW
>>> ceil(120_000 / shelf.supply_w)
2
```

Two shelves carry it with a spare module in each. A shelf that loses both its cords is another matter, so ask the
maker what the rack does then.

!!! mep "MEP for ICT: why the voltage falls in steps"

    Power is voltage times current. For the same power, a lower voltage takes a larger current, and it is the current
    that heats a conductor and sets how thick it must be. So power travels at a high voltage for as long as it can and
    comes down only near the load.

    In this hall it is 415 V in the busway, about 50 V on the rack's busbar and around 1 V at the chip. You have seen the
    same logic in the difference between a building's feeders and a telecom room's −48 V plant.

## The current on the busbar

```pycon
>>> # The same power at two voltages
>>> for volts in (50, 800):
...     print(f"{volts} V: {120_000 / volts:,.0f} A")
50 V: 2,400 A
800 V: 150 A
```

At 50 V the busbar carries 2,400 A in the rack that stands beside your patch panels. That is why nothing is ever
stored, tied or dressed at the back of these racks. It is also why the next generation moves to 800 V, on
[the page on DC power racks](power-racks.md).

## Three phases, evenly

The switches in your network racks do have power supplies, plugged into rack PDUs. A three-phase PDU gives each
outlet one or two of its three phases, and each phase has its own limit. Four switches of 3.6 kW on a 415 V, 30 A
feed are 14.4 kW, under the 17 kW it may give:

```pycon
>>> from ictdesign.power.circuits import Feed
>>> from ictdesign.power.phases import Outlet, balance
>>> # One feed, and four switches all on its first leg
>>> feed = Feed("PDU-A", voltage_v=415, amperage_a=30, phase="three-phase")
>>> feed.available_w
17251
>>> crowded = [Outlet(f"Switch {n}", 3600, ("A",)) for n in (1, 2, 3, 4)]
>>> result = balance(feed, crowded)
>>> result.line_a
{'A': 60.1, 'B': 0.0, 'C': 0.0}
>>> print(result.problems[0].message)
PDU-A phase A carries 60.1 A, over the 24 A it may (80 % of 30 A).
```

All of them are in the outlets of one phase, because those were nearest. Spread them:

```pycon
>>> # The same four, dealt over the three legs
>>> spread = [Outlet(f"Switch {n}", 3600, (leg,)) for n, leg in zip((1, 2, 3, 4), "ABCA")]
>>> balance(feed, spread).line_a, balance(feed, spread).passes
({'A': 30.05, 'B': 15.03, 'C': 15.03}, False)
```

Even spread out, four don't divide by three, and phase A is over its 24 A. Three switches fit on this feed, and the
fourth needs another one. The total never showed it.

!!! mep "MEP for ICT: three phases in one minute"

    A three-phase supply is three alternating voltages, each a third of a cycle behind the last. Between any two phases
    there is the higher voltage (415 V here). Between one phase and neutral there is the lower (240 V).

    A load of 3.6 kW at 240 V draws 15 A from *its* phase and nothing from the others. The breaker watches each phase on
    its own. So a PDU can be half empty by its total and full on one phase. The outlets are usually marked, or colored in
    three groups.

[The recipe on rack PDUs](../../../howto/pdu-phases.md) goes further: outlet banks, and what happens when one feed fails.

## The ports nobody counted

Each shelf has a monitoring module, and it wants to talk to something:

```pycon
>>> # The power meter's own ports
>>> monitor = equipment("pmm")
>>> [(jack.count, jack.type, jack.carries) for jack in monitor.controls]
[(2, 'rj-45', 'RS-485 Modbus')]
```

It looks like an Ethernet jack and isn't: this one carries RS-485 Modbus from shelf to shelf, up to the rack's own
management device. That device needs a port on your management network. So do the cooling units, the busway meters,
the leak detectors and the rack PDUs. Count them now:

| Equipment | Ask for | Where it stands |
| --- | --- | --- |
| A GPU rack's management device | How many ports, and which network | In every GPU rack |
| A cooling unit | One or two ports, or a serial link to a gateway | At the end of a run of racks |
| A busway's end feed or meter | A port, often at tray height | Over the end of the row |
| Tap boxes with meters | How they are gathered: wired or by radio | Over every rack |
| Leak detection | A panel for each row or zone | On a wall or a column |

None of these figures is in the library. They are the question to ask, and the answers belong in your port count and
your cable schedule.

## What goes wrong

**The management switch has no free ports when the facilities team arrives.** Their equipment comes last, and by then
the fabric's own management has taken every port. Leave a switch's worth of room in the count for each pod, on a
network that the facilities team may use and that is kept apart from the servers'.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| The rack's shelves | Two of 72 kW, by the Open Compute specification | The rack's maker |
| What the rack does with a shelf lost | Not known here | The rack's maker |
| The feed of a network rack | 415 V, 30 A, this page's own | Electrical engineer |
| Ports for building systems | Not counted here | Mechanical and electrical engineers |

## Sources

The shelf, its modules and the monitoring module are from the Open Compute Project's Open Rack V3 HPR V2
specifications, revision 1.0.0, in [`rack_equipment.toml`](../../../reference/data/rack_equipment.md). A maker's GB200
rack may have other shelves. The loads per phase are from [`power.phases`](../../../reference/power/phases.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
