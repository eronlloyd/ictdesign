# Power and cooling for a dense hall

You lay out the cabinets, trays and trunks of a data hall, and somebody hands you a drawing with cooling units where your racks were and
eight busways where your tray was. This guide is for that moment, and better still for the months before it. It explains
power and cooling to the people who design the network, on one hall of liquid-cooled racks, from the load to a layout that works.

![One rack's energy: 120 kW comes in from the utility through the UPS and a busway, 102 kW leaves by liquid through a cooling unit and 18 kW by air through an air handler, and all of it ends outdoors](images/energy-path.svg)

## Who it is for

ICT designers and engineers: people who know cabinets, pathways, switches and links, and share the hall with electrical and mechanical
engineers. You won't size their equipment after reading it. You will know what they are deciding, which of their answers move your
racks and trays, and what to ask while there is still time. Electrical and mechanical engineers can use it to see what their choices do to the
network.

Each page starts with what it settles and ends with what still has to be confirmed, and by whom. Two things come back throughout:

- **MEP for ICT**, a sidebar with the background that MEP (mechanical, electrical and plumbing) engineers take for granted.
- **What goes wrong**, a mistake that people make, and how to catch it.

Every number is worked out by code that you can run, and every plan is drawn by it. To run it, [install ictdesign](../../../intro/install.md). The pages
also read well without it.

!!! mep "MEP for ICT: what the letters stand for"

    **MEP** is mechanical, electrical and plumbing. In a data hall, mechanical means cooling: chillers, pumps, pipes and air. Electrical runs from the
    utility to the outlet at your rack. Plumbing is mostly drains, and fire protection is usually a discipline of its own. ICT is the newcomer, and on some projects
    it is still drawn on the electrical sheets. Ask at the start whose sheets carry the racks. Whoever draws the racks sees every conflict first.

## The hall

The guide works on the library's example hall: a room of 50 by 26 m, with pods of 32 GB200 NVL72 racks at 120 kW each. The [hall
planner](../../../howto/plan-a-hall.md) finds its layouts. This guide takes them from there.

| What | In this hall | What it means for your design | Worked out in |
| --- | --- | --- | --- |
| One pod | 44 racks, 4.0 MW | A quarter of the racks are yours, and a twentieth of the load | [The load](load.md) |
| Over its fullest row | 8 busways of 1,000 A | One tray along the row, and it has to share | [Busways over a row](busways.md) |
| Cooling units for one pod | 4 at a 10 °C rise, 3 at 14 °C, one of them spare | 12 or 9 cabinet positions gone, and longer trunks | [How many cooling units](cooling-units.md) |
| Pods that fit | 8 without cooling, 5 or 6 with it | A smaller network than the one first asked for | [The price of cooling](price-in-pods.md) |
| The next racks | Fit on the floor, not under the ceiling | Reserve height now | [The next rack](next-rack.md) |

## Contents

**Part 1. Before you draw**

1. [Power and cooling fundamentals](fundamentals.md): where the energy goes, and the words for it.
2. [The load](load.md): what each rack draws, and what it does with the heat.
3. [The order of decisions](order-of-decisions.md): which answers move your racks, and which can wait.

**Part 2. Power**

4. [Paths and redundancy](paths.md): what may fail, and where your two cords go.
5. [Busways over a row](busways.md): how many, how big and how heavy.
6. [Inside the rack](inside-the-rack.md): from the tap box to the chips, and the ports in between.
7. [Racks fed with DC](power-racks.md): what 800 V changes in the rows.
8. [What stands behind the busway](upstream.md): the UPS, the generators and the rooms you share with them.

**Part 3. Liquid cooling**

9. [Two loops and the coolant rise](two-loops.md): the racks' coolant, the building's water, and what keeps them apart.
10. [How many cooling units](cooling-units.md): why the flow sets the count, not the heat.
11. [Pipes, hoses and couplings](pipes.md): how large, how heavy, and what they do to a tray.
12. [When the coolant stops](coolant-stops.md): how long the racks last, and what has to stay on.

**Part 4. Air**

13. [The heat left to the air](air-share.md): 18 kW a rack that is easy to forget.
14. [Closing the aisles](closed-aisles.md): which aisle, and what crosses its roof.
15. [Airflow panels in a raised floor](airflow-panels.md): panels, and the holes that your cables make.

**Part 5. Fitting it together**

16. [Heat density by pod](heat-density.md): one map for the mechanical engineer.
17. [The price of cooling, in pods](price-in-pods.md): what the cooling units cost on the floor.
18. [Services over a row](over-a-row.md): one section with everything in it.
19. [Tray against busway](tray-and-busway.md): what happens where they cross.
20. [Weight overhead](weight-overhead.md): what to tell the structural engineer.

**Part 6. The finished design**

21. [What a failure leaves](failures.md): one thing lost at a time.
22. [Growing, and the next rack](next-rack.md): what gives out first.
23. [Assumptions and sign-off](sign-off.md): who has agreed to what.
24. [The finished hall](finished-hall.md): the layout, its numbers and its sheets.

The [quick reference](quick-reference.md) has the formulas, the questions for each engineer and a glossary. Take it to the meeting.

Short of time? Read chapters 1, 3, 17 and 18, and then the quick reference.

## What it is based on

The racks' power is [NVIDIA's figure](https://docs.nvidia.com/dgx/dgxgb200-user-guide/hardware.html). The cooling unit is the one that the Open Compute
Project's [Project Deschutes](https://www.opencompute.org/documents/ocp-specification-deschutes-v1-0-pdf) specifies, and the busway sizes come from [one maker's data
sheet](https://www.vertiv.com/4ad770/globalassets/shared/vertiv-powerbar-impb-data-sheet-sl-70397_en_na.pdf). Each page ends with its sources and with the values nobody has
confirmed yet. Get the final numbers from the makers of what you buy, and check your local codes: this is a worked example, not a construction document.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
