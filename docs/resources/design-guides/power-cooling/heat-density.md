# Heat density by pod

This page settles where in the room the heat is. The mechanical engineer needs it to place cooling. For you it is the drawing that
starts the conversation, and it takes one line of code from a layout you already have.

## Kilowatts for each square meter

A rack's load says little about a room until it is divided by floor. The usual figure is the load over the floor area. It depends
entirely on which area you count:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import (
...     RackLoad,
...     Services,
...     add_heat,
...     open_places,
...     power_and_cooling,
... )
>>> # Lay out the example hall, with its racks' loads
>>> hall = example()
>>> pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": 16})
>>> found = search(**replace(hall, pods=pods).request()).best
>>> loads = [RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")]
>>> plan = power_and_cooling(found.layout, loads, open_places(found.cabling.plan, kept="SERVICE"))
>>> # The same heat, over a larger and a smaller area
>>> f"{plan.heat_kw / (50 * 26):.1f} kW/m² over the whole hall"
'15.7 kW/m² over the whole hall'
>>> f"{120 / (0.6 * 1.068):.0f} kW/m² over one cabinet's own footprint"
"187 kW/m² over one cabinet's own footprint"
>>> for pod in plan.pods:
...     print(f"{pod.name}: {pod.heat_kw:,.0f} kW on {pod.area_m2} m², {pod.heat_kw_per_m2} kW/m²")
MDA A: 128 kW on 20.9 m², 6.1 kW/m²
MDA B: 128 kW on 13.9 m², 9.2 kW/m²
Pod 1: 4,032 kW on 106.7 m², 37.8 kW/m²
Pod 2: 4,032 kW on 128.8 m², 31.3 kW/m²
Pod 3: 4,032 kW on 77.7 m², 51.9 kW/m²
Pod 4: 4,032 kW on 76.5 m², 52.7 kW/m²
Pod 5: 4,032 kW on 111.4 m², 36.2 kW/m²
```

The same hall is a 16, a 38 or a 187 kW/m² hall. When somebody quotes a density, ask what it was divided by. Here a pod's area
is its rows with half of the aisles around them.

!!! mep "MEP for ICT: watts for each square foot"

    In the United States a density is often given in watts for each square foot of *raised floor* or *white space*, which is the room
    where the racks stand. 1 kW/m² is 93 W/ft². A hall at 100 to 150 W/ft² was a normal design for many years. This one is at
    about 1,460 W/ft².

    It is why a dense pod can't simply move into an older hall. The floor has room for it, and nothing else does.

## Draw it

```pycon
>>> from ictdesign.spaces.floor import floor_plan
>>> # Color the plan by heat
>>> density = add_heat(floor_plan(plan.layout, clearances=False, problems=False), plan)
```

<!-- output: density as heat-density.svg -->
![Plan of the hall with five pods shaded by heat density from light to dark, each pod's load and flow written in its aisle, with blue cooling units among the racks](images/heat-density.svg)

All five pods have the same load, and their densities differ by two thirds, because some have short rows and wide spaces around them.
The darkest are where air will be short first.

## What it says to each discipline

| Who | Reads it for |
| --- | --- |
| Mechanical engineer | Where the air has to go, and which pods share a run of pipes |
| Electrical engineer | Which rows need the most busway, and from which wall to feed them |
| Structural engineer | Heat and weight go together: the darkest rows are the heaviest |
| You | Where the cables are densest |

The last line is worth a thought. A GPU rack brings its fibers with it, so the darkest pod on this plan has the fullest trays. If the
air's path and your largest tray cross there, move one of them now.

## What goes wrong

**The hall's average is used for every row.** The average is 16 kW/m². The densest pod has 53. Equipment sized for the average works in
the MDA's corner and fails where the money is.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| The area a density is counted on | A pod's rows and half of the aisles around them | Agree on it with the mechanical engineer |
| Each rack's load | From [the page on the load](load.md) | Owner and the rack's maker |

## Sources

The shading is made by [`planning.power_cooling`](../../../reference/planning/power_cooling.md). The older densities are from general
experience of the trade and not from a survey.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
