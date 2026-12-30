# Assumptions and sign-off

This page settles who has agreed to what. Every number in this guide that nobody has confirmed is on it. Put the same list on your own drawings, because a number without
an owner becomes a fact by the third revision.

## Let the plan list them

`power_and_cooling` keeps every value it had to assume, with its source and the discipline that settles it:

```pycon
>>> from dataclasses import replace
>>> from ictdesign.planning.floor.hall_file import example
>>> from ictdesign.planning.floor.search import search
>>> from ictdesign.planning.power_cooling import RackLoad, Services, open_places, power_and_cooling
>>> # Lay out the example hall
>>> hall = example()
>>> pods = replace(hall.pods, network={"SPINE": 4, "SERVICE": 10})
>>> found = search(**replace(hall, pods=pods).request()).best
>>> places = open_places(found.cabling.plan, kept="SERVICE")
>>> loads = [RackLoad.of_system("*-GPU*", "dgx-gb200"), RackLoad.network("*")]
>>> plan = power_and_cooling(found.layout, loads, places)
>>> # Every value the plan assumed, and who should confirm it
>>> for name, value in plan.assumptions.items():
...     print(f"{name:<24}{value.value:>6g}  {value.owner}")
rise_c                      10  mechanical
cdu_spare                    1  mechanical
voltage_v                  415  electrical
utilization_pct             80  electrical
paths                        4  electrical
spare_paths                  1  electrical
it_kw of *-GPU*            120  owner
it_kw of *                  16  owner
power_factor                 1  electrical
busway_gap_mm              100  electrical
busway_above_tray_mm     304.8  electrical
```

Give a value that somebody has confirmed, and it leaves the list:

```pycon
>>> # Give the values yourself, and they are no longer assumptions
>>> signed = Services(rise_c=14, cdu_spare=1, voltage_v=415, paths=4, spare_paths=1)
>>> after = power_and_cooling(found.layout, loads, places, signed)
>>> list(after.assumptions)
['utilization_pct', 'it_kw of *-GPU*', 'it_kw of *', 'power_factor', 'busway_gap_mm', 'busway_above_tray_mm']
```

What is left is what the next meeting is about.

## Everything assumed in this guide

| Value | Used | Settled by | If it is wrong |
| --- | --- | --- | --- |
| A GPU rack's load | 120 kW | Owner, rack's maker | Everything changes |
| Its liquid share | 85 %, no maker states it | Rack's maker | Air cooling, less so the cooling units |
| A network rack's load | 16 kW | You | Little |
| Coolant rise | 10 or 14 °C | Mechanical, rack's maker | **Pods**: five or six |
| Coolant supply | 40 °C | Mechanical, rack's maker | Outdoor equipment, and sweating pipes |
| Spare cooling units | One a pod | Owner | Three positions a pod for each |
| Paths | Four, one spare | Owner, electrical | Busways, and your cord schedule |
| Voltage and loading | 415 V, 80 % | Electrical | Busways |
| Power factor | 1 | Rack's maker | Busways, slightly |
| Busway size and weight | One maker's data sheet | Busway's maker | The section and the steel |
| Pipe sizes | 6 in, schedule 10S | Mechanical | The section and the steel |
| DC busbar | A stand-in | Busbar's maker | The DC section |
| Openings in the roof | A generic cabinet's | Rack's maker | Whether anything gets in |
| Height of the racks | 2.0 m in the pictures | Rack's maker | Every height over them |
| Tray and cable weight | 40 kg/m | You | The steel |
| Distance from data to power | None given | You, from ANSI/TIA-569 | The section |
| Air under a raised floor | 12.5 Pa | Mechanical | Airflow panels |

!!! mep "MEP for ICT: submittals, RFIs and who may change what"

    A **submittal** is what a contractor sends to show the product they mean to use: a data sheet, a shop drawing. The engineer whose discipline it is approves
    it. A busway that is approved without you may be wider than the one in your section, so ask to be copied on the submittals for busways, cooling units, pipes,
    containment and racks.

    An **RFI** (request for information) is a written question to the design team, with a number and a date for the answer. When a height doesn't fit on
    site, an RFI is the way to change it. A conversation on a ladder isn't.

## The meeting

One hour, one plan and one section. Go through the table from the top. For each row there are three possible answers: *confirmed*, with a name and a document; *a range*, with the
worst end drawn; or *by this date*. "It should be fine" is a range.

The [quick reference](quick-reference.md) has the questions for each engineer on one page.

## What goes wrong

**The assumption was right and has expired.** The rise was confirmed for one rack, in one revision, a year ago. Put the revision of the maker's document next to the number, and
look again when it changes.

## Sources

The planning defaults are rows of [`planning.toml`](../../../reference/data/planning.md). Rows of the library's data that a person still has to check are marked *needs validation* in their source.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
