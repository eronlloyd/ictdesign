# Growing, and the next rack

This page settles what the room can still take when the racks change. The owner knows that they will. You can tell them today which part of the hall gives out
first, and it isn't the one that people expect.

## The same floor, newer racks

The library holds the load of three generations. Here they are on the five-pod layout, with nothing moved:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import RackLoad, Services, open_places, power_and_cooling
>>> hall = example()
>>> pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": 16})
>>> found = search(**replace(hall, pods=pods).request()).best
>>> places = open_places(found.cabling.plan, kept="SERVICE")
>>> # The same floor, for another rack and another coolant rise
>>> def on_this_floor(system, rise_c):
...     loads = [RackLoad.of_system("*-GPU*", system), RackLoad.network("*")]
...     return power_and_cooling(found.layout, loads, places, Services(rise_c=rise_c))
>>> # Three generations of rack, at two rises
>>> for system in ("dgx-gb200", "dgx-gb300", "dgx-vera-rubin-nvl72"):
...     for rise_c in (10, 14):
...         plan = on_this_floor(system, rise_c)
...         row = max(plan.rows, key=lambda r: r.load_kw)
...         over = row.paths * row.busways_per_path
...         positions = plan.pods[-1].places_needed
...         print(
...             f"{system:<21}{rise_c} °C: {positions} positions, {over:>2} busways up to {row.top_mm:,.0f} mm"
...         )
dgx-gb200            10 °C: 12 positions,  8 busways up to 3,721 mm
dgx-gb200            14 °C: 9 positions,  8 busways up to 3,721 mm
dgx-gb300            10 °C: 15 positions,  8 busways up to 3,721 mm
dgx-gb300            14 °C: 12 positions,  8 busways up to 3,721 mm
dgx-vera-rubin-nvl72 10 °C: 21 positions, 12 busways up to 4,053 mm
dgx-vera-rubin-nvl72 14 °C: 15 positions, 12 busways up to 4,053 mm
```

A pod keeps 16 positions here, and some rows have a few more open. GB300 racks at 150 kW fit. The Vera Rubin racks at 250 kW fit too, if the rise goes to
14 °C. **The floor lasts for two more generations. The ceiling doesn't:**

```pycon
>>> # What the last one breaks on this floor
>>> later = on_this_floor("dgx-vera-rubin-nvl72", 14)
>>> for problem in later.check():
...     print(problem)
error (ceiling): The busways over 5 rows reach 4,053 mm, over the 4,000 mm ceiling.
warning (air): 236 racks leave more than 15 kW each to the room's air, up to 37.5 kW: give them rear doors or in-row coolers.
error (support): 46 trapezes are over their ratings on the largest rods and clamps, such as the one that holds 459 kg under Row 2 tray: hang them from inserts in the slab, or closer together.
```

A third layer of busways reaches 53 mm into a 4 m ceiling. That is before the tap boxes, the hangers, the sprinklers and your second tray. Half a meter more
height costs little while the building is on paper. Afterwards it can't be bought.

Twelve busways are also too heavy for clamps on the beams, where they share a trapeze. Inserts cast into the slab [would hold
them](../../../howto/power-and-cooling.md#see-what-holds-the-busways), and those go in before the concrete does.

!!! mep "MEP for ICT: day one and day two"

    Engineers design for a **day-one** load, which is what is installed at the opening, and for an **ultimate** load. Large things that can't be changed
    later are built for the ultimate: the height of the room, the pipes in the ground, the size of the electrical rooms, sleeves through walls. Things that
    can be added are bought when they are needed: UPS modules, cooling units, busways.

    Your work has the same two kinds. Penetrations, sleeves, the width of main trays and the MDA's floor are built for the ultimate. Trunks and switches are not.

## What to leave open

| Leave | Because | Its price today |
| --- | --- | --- |
| Height for one more layer over every GPU row | It is the first thing that runs out | Ceiling height |
| The positions of one more cooling unit in each pod | A cooler rise or a hotter rack takes them | Three cabinets a pod |
| Valves and capped branches on the pipes | A loop in use can't be cut open | A few fittings |
| Room for trunks to twice the switches | Every generation has had more ports for each GPU | A wider main tray |
| Sleeves in the walls, sealed and empty | Nobody drills beside live racks | Almost nothing |

Write each on the drawing as **reserved**, with who may use it. An empty space without a name is filled by whoever comes first.

## Opening pods one by one

A hall seldom opens all at once. If pod 1 runs while pod 3 is being built, then:

- The loop of pod 1 has to be separate, or be valved so that it can stay closed while pod 3's is flushed.
- Trunks to pod 3 pass over running racks. Pull them with pod 1, or keep a route that doesn't cross it.
- Dust from pod 3 gets into open connectors in pod 1. A temporary wall stands somewhere, so draw it.
- The load moves. The busways of pod 1 are balanced on their own, and not as a part of the whole.

The library doesn't plan phases yet. Draw one plan for each phase, with the same names on all of them.

## What goes wrong

**The next rack is wider.** Everything on this page assumes a cabinet of 600 mm. Racks of double width are published already, and their rows, drops and aisles are
different. Leave the pitch of the rows open to a change where you can, and don't cast anything into the floor at 600 mm.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Loads of the next racks | 150 and 250 kW, from NVIDIA's reference architectures | The rack's maker |
| Their liquid share | 85 %, assumed for all three | The rack's maker |
| Their size | 600 by 1,068 mm, assumed as for GB200 | The rack's maker |
| The ceiling | 4 m clear | Architect and structural engineer |

## Sources

The loads are rows of [`planning.toml`](../../../reference/data/planning.md), from NVIDIA's DGX SuperPOD reference architectures. A rack of double width is in
the Open Compute Project's Open Rack Wide specifications.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
