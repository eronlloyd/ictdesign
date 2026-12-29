# The order of decisions

This page settles which power and cooling answers you need before you draw racks, and which can wait. The
electrical and mechanical engineers own the answers. You own the drawing that breaks when one changes.

## Three kinds of change

A change in power or cooling reaches an ICT design in one of three ways:

- **It moves cabinets.** Cooling units take cabinet positions, so every trunk to those rows gets a new length.
- **It fills the space over the row.** Busways and pipes take height that a tray was going to use.
- **It changes nothing you draw.** The breaker is larger or the water is colder, and your sheets stay as they are.

Only the first kind sends you back to the floor plan. So find out which kind each open question is, and ask
for the first kind first.

## Try the open questions

Here is the example hall with five pods, from [the page on the price of cooling](price-in-pods.md). The
loop changes one answer at a time and reports two things: the positions that one pod needs for its cooling,
and the busways over the fullest row.

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import RackLoad, Services, open_places, power_and_cooling
>>> # One layout, used for every question below
>>> hall = example()
>>> pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": 16})
>>> found = search(**replace(hall, pods=pods).request()).best
>>> places = open_places(found.cabling.plan, kept="SERVICE")
>>> gpu, network = RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")
>>> # Change one thing, and see the positions and busways it takes
>>> def answer(what, rack=gpu, **services):
...     plan = power_and_cooling(found.layout, [rack, network], places, Services(**services))
...     row = max(plan.rows, key=lambda r: r.load_kw)
...     over = row.paths * row.busways_per_path
...     print(f"{what:<22} {plan.pods[-1].places_needed:>2} positions, {over:>2} busways")
>>> answer("As planned")
As planned             12 positions,  8 busways
>>> answer("Racks draw 135 kW", replace(gpu, it_kw=135))
Racks draw 135 kW      12 positions,  8 busways
>>> answer("Racks draw 200 kW", replace(gpu, it_kw=200))
Racks draw 200 kW      18 positions, 12 busways
>>> answer("Rise of 8 °C", rise_c=8)
Rise of 8 °C           15 positions,  8 busways
>>> answer("Rise of 14 °C", rise_c=14)
Rise of 14 °C           9 positions,  8 busways
>>> answer("Liquid share of 75 %", replace(gpu, liquid_fraction=0.75))
Liquid share of 75 %   12 positions,  8 busways
>>> answer("Two paths, one spare", paths=2, spare_paths=1)
Two paths, one spare   12 positions, 10 busways
>>> answer("480 V busways", voltage_v=480)
480 V busways          12 positions,  8 busways
>>> answer("Two spare units a pod", cdu_spare=2)
Two spare units a pod  15 positions,  8 busways
```

Read it by columns:

- The **coolant rise**, the **spares** and a much larger **rack load** move cabinets.
- The **number of paths** and the **rack load** fill the space overhead.
- The **voltage** and the **liquid share** change neither count in this hall. They still matter to the engineers,
  and to you only if they cross a step.

The steps are the point. A count of whole units doesn't move at all for a while, and then it moves by a whole
unit. Ask the engineer how close the answer is to the next step, not only what it is.

!!! mep "MEP for ICT: who is who"

    In a data hall the *mechanical* engineer owns
    cooling, from the chips' coolant to the equipment outdoors. The *electrical* engineer owns everything from the
    utility to the socket or tap box. *Plumbing* covers drains and water supply, and often the fire sprinklers are
    drawn by yet another firm.

    Their drawings are numbered by discipline: **M** sheets for mechanical, **E** for electrical, **P** for plumbing
    and **FP** for fire protection. Yours are the **T** sheets. When you coordinate a ceiling, ask for all of them.

## The order that works

| Step | Question | Who answers | What you can draw after it |
| --- | --- | --- | --- |
| 1 | Which rack, and how many in a pod? | Owner | A first count of rows |
| 2 | How much does it draw, and how much of that goes to the coolant? | Rack's maker | The load of a pod and of a row |
| 3 | What coolant rise, and how many spare units? | Mechanical | The positions to keep in every pod |
| 4 | Where do the pods, the MDAs and the units stand? | You, with all of them | **The floor plan**, and trunk lengths |
| 5 | How many paths, and what size of busway? | Electrical | The space over a row |
| 6 | Who hangs where? | You, with all of them | **The section**, and tray heights |
| 7 | What does the frame or the ceiling carry? | Structural | Hangers and posts |
| 8 | What is still assumed? | Everyone | The sheet that all of them sign |

Steps 3 and 5 are the two to push for. They are often answered late, because the engineers wait for a floor
plan before they size anything. Give them the pod's load from step 2 and ask for a range.

## When to go back

| If this changes | Go back to |
| --- | --- |
| The rack, or its load by more than about a tenth | Step 2 |
| The rise or the spares | Step 3 |
| The paths or the busway | Step 5 |
| The height of the ceiling, a beam or a duct | Step 6 |
| The voltage alone | Nowhere, until the engineer says that the count of busways changed |

## What goes wrong

**The cabling is priced after step 4 and the rise is settled after that.** The rise falls from 14 to 10 °C, each
pod needs three more positions, and every row shifts. The trunks were ordered to length. Order nothing cut to
length until steps 3 and 4 are both signed.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Coolant rise | 10 °C, a planning default | Mechanical engineer and the rack's maker |
| Spare cooling units | One for each pod | Owner and mechanical engineer |
| Paths | Four, one spare | Owner and electrical engineer |

## Sources

The order is this guide's own, from what the calculations above depend on. The planning defaults are rows of
[`planning.toml`](../../../reference/data/planning.md), each with its source.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
