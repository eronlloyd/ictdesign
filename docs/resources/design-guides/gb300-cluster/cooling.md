# Liquid cooling

A rack that turns 132 kW into heat can't be cooled by air alone: the air would have to pass through
it at gale force. Water carries far more heat in far less space, so most of the heat leaves in a
pipe. This page follows it out of the room and sizes each step.

## Why liquid

The same heat with the same 10 °C rise, in air and in water:

```pycon
>>> from ictdesign.spaces.capacity import fluid
>>> # Flow = heat / (density x specific heat x temperature rise)
>>> def flow_l_s(heat_kw, medium, rise_k):
...     density_kg_m3, specific_heat_kj_kg_k = fluid(medium)
...     return heat_kw / (density_kg_m3 * specific_heat_kj_kg_k * rise_k) * 1000
>>> air, water = flow_l_s(132, "air", 10), flow_l_s(132, "water", 10)
>>> print(f"air {air:,.0f} L/s, water {water:.2f} L/s: {air / water:,.0f} times less to move")
air 10,934 L/s, water 3.17 L/s: 3,452 times less to move
```

Eleven cubic meters of air every second, through the front of one rack, against a pipe you can close
your hand around.

## Two loops

The water that touches the equipment never leaves the hall. A **coolant distribution unit** (CDU)
keeps it apart from the building's water and passes only the heat between them:

![The two loops: the building's facility water runs from the heat rejection outdoors to the CDU's heat exchanger; the technology cooling loop runs from the CDU's pumps to the row manifold, the rack manifold and the cold plates and back](images/cooling-loops.svg)

- **Facility water** runs between the CDUs and the chillers, dry coolers or towers outside. It is
  ordinary building water and may be dirty.
- **The technology cooling loop** runs between the CDUs and the racks. It is small, filtered and
  treated, because the channels in a cold plate are finer than a millimeter. It holds either treated
  water or water with 25 % propylene glycol (PG25).
- **A cold plate** sits on each GPU and CPU, where the heat is made.

If a cold plate leaks, only the small loop's water is lost, and the CDU sees its pressure fall.

## How much heat goes which way

Lenovo gives the split for its GB300 rack as about 90 % to liquid and 10 % to air. The other racks
are cooled by air only:

```pycon
>>> # Eight racks of 132 kW, with 90 % of the heat taken by liquid
>>> racks, rack_kw, liquid_share = 8, 132, 0.90
>>> liquid_kw = racks * rack_kw * liquid_share
>>> room_kw = 1200  # NVIDIA's figure for the scalable unit
>>> air_kw = room_kw - liquid_kw
>>> print(f"liquid {liquid_kw:.0f} kW, air {air_kw:.0f} kW")
liquid 950 kW, air 250 kW
```

The air side is easy to forget and isn't small. A quarter of a megawatt is about 70 % of the whole
[H100 scalable unit](../h100-cluster/index.md), and it needs air handlers, containment and cold
aisles as that one did.

## Flow and pipes

With a 10 °C rise in the loop, one rack needs:

```pycon
>>> # One rack's flow, from liters per second to liters per minute
>>> rack_l_min = flow_l_s(rack_kw * liquid_share, "water", 10) * 60
>>> f"{rack_l_min:.0f} L/min, {rack_l_min / (rack_kw * liquid_share):.2f} L/min for each kW"
'171 L/min, 1.44 L/min for each kW'
```

The rise is a choice. A smaller one needs more flow, and a larger one gives hotter chips. PG25
carries a little less heat than water, so it needs a few percent more flow. The maker's flow table
governs.

A pipe is sized by speed. Too fast wears it away and wastes pump power. Taking 2.3 m/s as the limit,
which is the one the Open Compute Project's guidance on cooling loops uses:

```pycon
>>> from math import ceil, pi, sqrt
>>> # The bore that keeps the water to 2.3 m/s
>>> def bore_mm(flow_l_min, speed_m_s=2.3):
...     return sqrt(4 * flow_l_min / 60000 / (pi * speed_m_s)) * 1000
>>> for name, count in (("one rack", 1), ("a row of four", 4), ("both rows", 8)):
...     print(
...         f"{name:14} {count * rack_l_min:5.0f} L/min, at least {bore_mm(count * rack_l_min):3.0f} mm bore"
...     )
one rack         171 L/min, at least  40 mm bore
a row of four    684 L/min, at least  79 mm bore
both rows       1368 L/min, at least 112 mm bore
```

So a rack's hose needs a bore of about 40 mm, and the row's pipe the next common sizes up from 80
mm. They run twice, out and back.

## How many CDUs

HPE's in-row unit for this rack takes 1.3 MW and serves up to eight racks. One would do. But if it
stops, the GPUs overheat in well under a minute, so there must be a second that can carry it all:

```pycon
>>> from ictdesign.spaces.capacity import modules
>>> # Cooling units of 1,300 kW, without a spare and with one
>>> modules(liquid_kw, 1300, redundancy="N"), modules(liquid_kw, 1300, redundancy="N+1")
(1, 2)
```

Put them on the two power sources, one each, and their pumps on UPS. A server rides through a short
power failure on its batteries. A cold plate with no flow doesn't.

## Warm water is enough

The loop can be warm. Lenovo's rack takes water in at up to 45 °C, and this has two consequences:

- **It may need no chillers.** In many climates, dry coolers alone can make 40 °C water on the
  hottest day. The air side still needs something colder.
- **Never let the loop get too cold.** Below the room's dew point, water condenses on the pipes and
  drips on 50 V busbars. Keep the supply a few degrees above it, and let the CDU control this.

The dew point comes from the room's temperature and humidity. At 25 °C and 50 % relative humidity:

```pycon
>>> from math import log
>>> # The Magnus formula: the air's water vapor sets the dew point
>>> room_c, humidity = 25, 0.50
>>> g = log(humidity) + 17.62 * room_c / (243.12 + room_c)
>>> f"{243.12 * g / (17.62 - g):.1f} °C"
'13.9 °C'
```

A supply of 25 to 40 °C is well clear of it.

## What to design around it

- **Leaks.** Rope sensors under the manifolds and in the racks, joined to the out-of-band network
  and able to close a valve by themselves. Keep pipes below or beside power, never above it.
- **Valves at every rack**, so that one can be drained while seven run.
- **Quick couplings** that seal when they part. Know their size: Lenovo's rack has UQDB04 couplings
  on its manifold and 1 in connections to the CDU.
- **Filling and flushing.** The loop is flushed and tested before a rack is connected. Leave drains,
  fill points and time in the schedule.
- **Weight.** Water in the pipes counts against whatever holds them up.

Who does what is the hardest part. Mechanical contractors, the maker of the rack and the maker of
the CDU all touch the same loop, so write down where each one's work ends.

## Sources

The liquid share, inlet temperature and couplings are from Lenovo's [product
guide](https://lenovopress.lenovo.com/lp2357-lenovo-nvidia-gb300-nvl72-rack-scale-ai), and the CDU
from HPE's [QuickSpecs](https://www.hpe.com/us/en/collaterals/collateral.a50009244enw.html). The
pipe speed follows the Open Compute Project's white paper on modular technology cooling systems. The
properties of air and water are rows of [`capacity.toml`](../../../reference/data/capacity.md). The
dew point uses the Magnus formula. The 10 °C rise and two CDUs are this guide's own.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
