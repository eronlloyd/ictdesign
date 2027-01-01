# What stands behind the busway

This page settles what you need to know about the plant behind the wall: the UPS, the batteries, the generators and the
drawing that shows them. The electrical engineer designs all of it. You need it because your telecom rooms hang from the
same plant, and because its spaces and ducts compete with yours.

## The chain

From the outside in:

1. **Utility** and its transformers, which bring the voltage down.
2. **Generators**, which start in seconds when the utility fails and run for as long as there is fuel.
3. **Switchgear**, which chooses between the two and feeds the rest.
4. **UPS** and batteries, which hold the load for the seconds or minutes until the generators take over.
5. **Distribution**: the switchboards that feed the busways.

!!! mep "MEP for ICT: why there is a UPS when there are generators"

    A generator needs about ten seconds to start and take the load. A server's own power supply rides through one
    or two hundredths of a second. The UPS fills that gap, and its batteries only need to last until the generators have
    started, tried again once if they fail, and taken the load.

    So a data hall's batteries are often sized for a few minutes. A telecom room on a −48 V plant is often sized for
    hours, because there may be no generator behind it. Same word, different job: ask which one feeds your room.

## What a hall asks for

The hall draws 21.9 MW with its five pods, from [the page on the load](load.md). With UPS modules of 1,250 kW, a planning
default, and two complete sets of them:

```pycon
>>> from math import ceil
>>> from ictdesign.planning.reference import default
>>> # UPS modules for the whole hall, then twice as many for a full spare set
>>> module_kw = default("ups-module-kw").value
>>> hall_kw = 21_896
>>> one_set = ceil(hall_kw / module_kw)
>>> one_set, 2 * one_set
(18, 36)
>>> # With four paths, three carry the hall, so each set is smaller
>>> ceil(hall_kw / 3 / module_kw) * 4
24
```

Two sets take 36 modules, and four paths of which three carry the load take 24. That is the saving behind the four
paths, and it is why an owner accepts eight busways over a row. The modules stand in electrical rooms beside the
hall. If those rooms aren't on your floor plan yet, your cable routes to the hall go through a wall that will be full
of theirs.

## The room you own

The same plant feeds your telecom room, or a smaller UPS stands in it. Its load is small and its needs are not. Here is a
main distribution area with switches, a firewall pair and the management network:

```pycon
>>> from ictdesign.power.batteries import Battery, DischargeTable
>>> from ictdesign.power.ups import Ups, calculate
>>> # Minutes of runtime, and the power a cell gives for each
>>> table = DischargeTable((5, 10, 15, 30, 60), (420, 290, 225, 140, 80), end_v_per_cell=1.75)
>>> # Three 10 kW modules, one of them spare
>>> ups = Ups(
...     "MDA UPS",
...     module_kw=10,
...     module_kva=10,
...     modules=3,
...     redundancy="N+1",
...     battery=Battery("MDA battery", cells=192, table=table),
... )
>>> # What the UPS feeds, in watts
>>> loads = [8000, 5000, 3000]
>>> result = calculate(ups, loads, runtime_target_min=10)
>>> result.load_w, result.utilization_pct, result.failed_module_pct, result.passes
(16000.0, 80.0, 80.0, True)
>>> round(result.runtime_aged_min)
43
```

The battery table has example values: take the maker's. What matters is the shape of the check. It takes away a module
and lets the battery age before it answers. `from_ups` draws the single line that goes on your sheet:

```pycon
>>> from ictdesign.schematic.models import from_ups
>>> single_line = from_ups(
...     ups, loads, result=result, names=("Core switches", "Firewalls", "Management")
... )
```

<!-- output: single_line as mda-ups.svg -->
![Single line of a UPS with three modules, one of them spare, its battery and bypass, and three loads: core switches, firewalls and management](images/mda-ups.svg)

!!! mep "MEP for ICT: reading a single line"

    A **single line** drawing shows a three-phase system with one line in place of three or four. Read it from the
    top: source, transformer, breakers, UPS, distribution, load. A small gap or a square on the line is a breaker. **ATS** is
    an automatic transfer switch, which moves a load from one source to another. **STS** does it fast enough that
    computers don't notice.

    Look for two things. First, the point where A and B come from the same bar, which is where they stop being two paths.
    Second, your own equipment: if the MDA's panel isn't on the drawing, nobody has planned its power.

## What to ask for in the building

| You need | Because |
| --- | --- |
| The telecom rooms on UPS power, and their cooling on generator power | A switch that is up in a room at 45 °C isn't up for long |
| The same runtime for the network as for the servers | Otherwise the servers run with nobody to talk to |
| Routes that don't cross the electrical rooms | Codes keep other systems out of the space around their equipment |
| A path for your fibers to the generator yard and the chiller plant | Their controls are on your network |

## What goes wrong

**The network is on a different UPS from the servers, and nobody compared the runtimes.** The servers' batteries last ten
minutes and the network's last five. In the sixth minute, twenty megawatts of computers are up, and can't reach each
other or be told to shut down.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| UPS modules | 1,250 kW, a planning default | Electrical engineer |
| The battery's discharge table | Example values | The battery's maker |
| Loads of the MDA | This page's own | Network designer |
| Where the UPSs and generators stand | Not placed here | Electrical engineer |

A source that takes medium voltage and gives out 800 V DC directly, a solid state transformer, is being planned by several
makers. [Feed the DC at medium voltage](../../../howto/power-and-cooling.md#feed-the-dc-at-medium-voltage) counts
them for this hall and draws their single line.

## Sources

The UPS check is [`power.ups`](../../../reference/power/ups.md), and [the recipe for a telecom
room](../../../howto/idf-ups.md) works through a smaller one. The module size is a planning default of
[`planning.toml`](../../../reference/data/planning.md). The times to start a generator and to ride through are common
planning figures, to be confirmed by the electrical engineer.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
