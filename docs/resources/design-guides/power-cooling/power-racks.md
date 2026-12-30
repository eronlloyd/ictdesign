# Racks fed with DC

This page settles what changes on your drawings if the racks take DC instead of AC. The owner and the rack's maker
choose it. GB200 racks are sold for AC, so this is a look at the next generation on the same floor, and a check on
whether the rows you draw today could take it.

## The idea

The power shelves [inside the rack](inside-the-rack.md) take rack units, and at 50 V the busbar is close to its limit. So the
conversion moves out of the rack. A **power rack** beside the GPU racks takes AC from the busways and gives out ±400 V
DC, which is 800 V between its two conductors:

```pycon
>>> from math import sqrt
>>> # The same 120 kW as AC and as DC
>>> ac_a = 120_000 / (sqrt(3) * 415)
>>> dc_a = 120_000 / 800
>>> f"{ac_a:.0f} A in each of three AC conductors, {dc_a:.0f} A in each of two DC conductors"
'167 A in each of three AC conductors, 150 A in each of two DC conductors'
```

!!! mep "MEP for ICT: AC, DC and why 800 volts"

    **AC** is easy to transform to another voltage and easy to switch off, because it passes through zero many times a
    second. **DC** has no phases to balance and suits batteries and chips, but an arc in DC doesn't put itself out.
    Its breakers, connectors and working rules are different.

    You know DC at −48 V, which is safe enough to work beside. **800 V DC is not.** It is treated like the building's
    high-energy circuits: covered, interlocked, and opened only by people who are qualified for it. Keep your work away
    from it by design, with a clear side of the rack for data.

## Count the power racks

`supply="dc"` feeds the GPU racks that way:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import RackLoad, Services, open_places, power_and_cooling
>>> # Lay out the example hall, then feed it with AC and with DC
>>> hall = example()
>>> pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": 16})
>>> found = search(**replace(hall, pods=pods).request()).best
>>> places = open_places(found.cabling.plan, kept="SERVICE")
>>> network = RackLoad.network("*")
>>> ac = power_and_cooling(found.layout, [RackLoad.of_system("*-GPU*", "dgx-gb200"), network], places)
>>> dc = power_and_cooling(
...     found.layout, [RackLoad.of_system("*-GPU*", "dgx-gb200", supply="dc"), network], places
... )
>>> pod = dc.pods[-1]
>>> pod.power_racks, pod.power_racks_needed, pod.places_needed
(5, 4, 17)
```

Four power racks carry a pod and a fifth is the spare. With the cooling units, a pod now needs 17 positions and not
12. The 16 that were kept, and a few that happened to be free, are just enough.

## The busways move, they don't go away

```pycon
>>> # The most loaded row of each
>>> for name, plan in (("AC", ac), ("DC", dc)):
...     row = max(plan.rows, key=lambda r: r.load_kw)
...     print(name, row.name, f"{row.load_kw:,.0f} kW,", row.paths * row.busways_per_path, "busways")
AC Row 7 2,480 kW, 8 busways
DC Row 3 4,307 kW, 12 busways
```

The rows of GPU racks lose their AC busways. The rows where the power racks stand get far more than before,
because all of a pod's power now comes in at a few cabinets. If your main tray runs over that row, it has to share
its space with twelve busways.

## Keep the DC short

```pycon
>>> # The check warns of a long DC run; then the longest one, in mm
>>> print(next(p for p in dc.check() if p.kind == "dc-run"))
warning (dc-run): Pod 1 has a rack 10.7 m from its nearest power rack: the drop of its cable is budgeted for 5 m.
>>> max(p.dc_run_mm for p in dc.pods if p.dc_run_mm)
14403.5
```

The power racks took the positions that were left, at the end of the rows. The Open Compute Project budgets the voltage
drop for a run of 5 m, so here most of the pod is too far away. A hall that may go to DC needs its positions *among*
the GPU racks, not at the end of them. That is a floor plan decision, and it is yours to raise.

## What it means over the row

One DC busbar takes the place of eight busways over a row of GPU racks. [The page on the space over a
row](over-a-row.md) draws both. The size of that busbar is a stand-in in the library, because no data sheet with
sizes for one was found. Don't plan a tray around it yet.

## What goes wrong

**The hall is called "ready for DC" because the power is there.** The power may be, and the positions aren't. Ask for
three numbers before anyone writes that sentence: power racks for each pod, the longest run allowed, and the room each
one needs in front.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| The power rack | 1.1 MW, one of three published sizes | The power rack's maker |
| Its efficiency | 96.5 %, the least the specification allows | The power rack's maker |
| The longest DC run | 5 m, what the voltage drop is budgeted for | Electrical engineer |
| The DC busbar's size | A stand-in | The busbar's maker |

## Sources

The power rack is from the Open Compute Project's Mt. Diablo Disaggregated Power Rack Specification, version 1.0.0,
in [`rack_equipment.toml`](../../../reference/data/rack_equipment.md). The planning defaults are in
[`planning.toml`](../../../reference/data/planning.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
