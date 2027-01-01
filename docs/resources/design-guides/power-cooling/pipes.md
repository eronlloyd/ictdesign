# Pipes, hoses and couplings

This page settles how large the pipes over a row are, and what connects them to a rack. The mechanical engineer sizes
them. You need the outside sizes, because they are the largest things you will have to share the ceiling with.

## The header over a row

A **row header** is a pair of pipes along the row, one for supply and one for return. The fullest row has 20 GPU racks:

```pycon
>>> from ictdesign.spaces.cooling import branch_line_for, flow_lpm, fluid
>>> # 20 GPU racks on one row's pipe, at a rise of 10 °C
>>> row_lpm = flow_lpm(20 * 102, 10, fluid("pg25"))
>>> row_lpm
3023.2
```

A pipe's size follows from how fast the liquid may go. Too fast, and it wears the pipe and takes too much pressure. The
library's branch lines are sized at 2.3 m/s. Here are its two row headers:

```pycon
>>> from math import pi
>>> from ictdesign.data import rows
>>> # Speed = flow / area of the bore
>>> def speed_m_per_s(lpm, pipe):
...     bore_m = (pipe["od_in"] - 2 * pipe["wall_in"]) * 0.0254
...     return lpm / 60_000 / (pi / 4 * bore_m**2)
>>> # The larger sizes are mains, which join the rows
>>> for pipe in rows("row_services", "pipe"):
...     if pipe.get("main"):
...         continue
...     od_mm = pipe["od_in"] * 25.4
...     print(f"{pipe['slug']}: {od_mm:.0f} mm across, {speed_m_per_s(row_lpm, pipe):.1f} m/s")
dn100: 114 mm across, 5.5 m/s
dn150: 168 mm across, 2.5 m/s
```

The 4 in pipe is out of the question for this row. The 6 in pipe is a little over 2.3 m/s if everything enters at one end.
Feed it from both ends, or from the middle, and each half carries half:

```pycon
>>> # Two pipes share the flow, so each runs at half
>>> dn150 = next(pipe for pipe in rows("row_services", "pipe") if pipe["slug"] == "dn150")
>>> f"{speed_m_per_s(row_lpm / 2, dn150):.1f} m/s"
'1.2 m/s'
```

Where the cooling units stand decides which of these it is. Units in the middle of the row make smaller pipes than units at
its end, and the layout is your drawing.

!!! mep "MEP for ICT: pipe sizes"

    A pipe is named by its **nominal** size: 6 in, or DN150. Neither is a measurement. A 6 in steel pipe is 168 mm across
    outside. Then add the insulation, if it has any, and the clamps. Couplings between lengths are wider still, and flanges
    are wider again: a 6 in flange is close to 280 mm across.

    Ask for the **outside size over insulation**, and for where the flanges and valves are. Those are the places that hit a tray.

    **Headers** run along a row, **branches** or **drops** go to a rack, and a **manifold** shares the flow inside the rack.

## The branch to one rack

```pycon
>>> # The hose to one rack of 102 kW
>>> line = branch_line_for(102)
>>> line.name, line.heat_kw
('2 in / DN50 branch line', 214)
```

Two hoses of about 2 in for each rack, supply and return. A 1 in line stops at 56 kW. A 2 in hose is about 67 mm across and
needs a bend of roughly 270 mm. It leaves the header, turns and enters the roof, in the same half meter where your cables
come down.

## The couplings

At each tray a **quick disconnect** joins the tray to the manifold. It shuts itself when it is pulled, and it takes
some pressure to push coolant through it:

```pycon
>>> from ictdesign.spaces.rack_cooling import coupling_drop_kpa
>>> # The pressure lost in a coupling grows fast with the flow
>>> for lpm in (5, 10, 15, 17.79):
...     print(f"{lpm:>5} L/min: {coupling_drop_kpa('uqd-08', lpm)} kPa")
    5 L/min: 1.0 kPa
   10 L/min: 3.8 kPa
   15 L/min: 8.6 kPa
17.79 L/min: 12.1 kPa
```

Twice the flow takes four times the pressure. The cooling unit's pump has to supply that through both couplings of a tray, the
manifold, the hoses and the headers together. This is the other half of what the coolant rise decides: less rise, more
flow, much more pressure.

!!! mep "MEP for ICT: pressure is the loss budget of a pipe"

    You add up decibels for connectors, splices and fiber, and compare the sum with what the transceiver can stand. A
    mechanical engineer does the same with **pressure drop**: so much for each coupling, so much for each meter, and the
    sum has to stay under what the pump gives.

    One difference matters. A connector's loss doesn't depend on how much data goes through it. A coupling's does depend on
    the flow, with its square.

## What it weighs

Water is heavy. The pipes are full from the day they are filled:

```pycon
>>> # Steel at 8,000 kg/m³, full of coolant at 1,020
>>> def full_kg_per_m(pipe):
...     od_m, bore_m = pipe["od_in"] * 0.0254, (pipe["od_in"] - 2 * pipe["wall_in"]) * 0.0254
...     return pi / 4 * ((od_m**2 - bore_m**2) * 8000 + bore_m**2 * 1020)
>>> f"{2 * full_kg_per_m(dn150):.0f} kg for each meter of row, supply and return"
'70 kg for each meter of row, supply and return'
```

That is about a third of what the eight busways weigh, and [it all hangs from somewhere](weight-overhead.md).

## What goes wrong

**The pipe is drawn as a line.** On the ceiling plan it crosses your tray at one point. In the hall it is 168 mm of steel with a
280 mm flange just there, and the pipefitters came first. Ask for the pipes as a model, or at least for their outside sizes
and heights, and put them in your section before the tray goes up.

The library sizes the pipes over one row. Pipes across a whole hall, from the cooling units to the building's risers, are
planned.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| The flow's speed | 2.3 m/s, from a white paper's branch lines | Mechanical engineer |
| Header sizes and weights | Schedule 10S steel, not yet checked against the standard | Mechanical engineer |
| Flange, clamp and insulation sizes | About 280 mm for a 6 in flange | Mechanical engineer |
| Hose size and bend | A stand-in | The hose's maker |
| Couplings and their count | UQD08, by the Open Compute specification | The rack's maker |

## Sources

Pipes are rows of [`row_services.toml`](../../../reference/data/row_services.md), after ASME B36.19M. The branch lines are from
the Open Compute Project's white paper on a modular technology cooling system, section 3.8, and the couplings from its
[Universal Quick Disconnect
specification](https://www.opencompute.org/wp-content/uploads/2026/10/OCP-Design-Spec_UQD_v2.0.0.pdf), version 2.0.0, both in
[`cooling.toml`](../../../reference/data/cooling.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
