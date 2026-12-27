# Power and cooling for a dense hall

This guide takes one hall of liquid-cooled racks from its load to a layout that can be powered and
cooled. It is about the numbers that move racks: how many busways hang over a row, how many cooling
units stand among the cabinets, and how many pods are left once they do. Every number is worked out by
code you can run, and every plan is drawn by it.

![One rack's energy: 120 kW comes in from the utility through the UPS and a busway, 102 kW leaves by liquid through a cooling unit and 18 kW by air through an air handler, and all of it ends outdoors](images/energy-path.svg)

## Who it is for

Data center, electrical, mechanical and telecommunications designers who share one hall and need to see
each other's limits. You don't need another guide first. To run the code, [install
ictdesign](../../../intro/install.md); the pages also read well without it.

## The hall

The guide works on the library's example hall: a room of 50 by 26 m, with pods of 32 GB200 NVL72 racks at
120 kW each. The [hall planner](../../../howto/plan-a-hall.md) finds its layouts. This guide takes them from
there.

| What | In this hall | Where it is worked out |
| --- | --- | --- |
| One pod | 44 racks, 4.0 MW | [The load](load.md) |
| Over its fullest row | 8 busways of 1,000 A | [Busways over a row](busways.md) |
| Cooling units for one pod | 3 and a spare at a 10 °C rise, 2 and a spare at 14 °C | [How many cooling units](cooling-units.md) |
| Pods that fit | 8 without cooling, 5 or 6 with it | [The price of cooling, in pods](price-in-pods.md) |

## Contents

1. [Power and cooling fundamentals](fundamentals.md): where the energy goes, and the words for it.
2. [The load](load.md): what each rack draws, and what it does with the heat.
3. [Busways over a row](busways.md): how many, how big and how heavy.
4. [How many cooling units](cooling-units.md): why the flow sets the count, not the heat.
5. [The price of cooling, in pods](price-in-pods.md): what the cooling units cost on the floor.

## What it is based on

The racks' power is [NVIDIA's figure](https://docs.nvidia.com/dgx/dgxgb200-user-guide/hardware.html).
The cooling unit is the one that the Open Compute Project's
[Project Deschutes](https://www.opencompute.org/documents/ocp-specification-deschutes-v1-0-pdf) specifies, and
the busway sizes come from [one maker's data
sheet](https://www.vertiv.com/4ad770/globalassets/shared/vertiv-powerbar-impb-data-sheet-sl-70397_en_na.pdf).
Each page ends with its sources and with the values nobody has confirmed yet. Get the final numbers from the makers of what you buy,
and check your local codes: this is a worked example, not a construction document.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
