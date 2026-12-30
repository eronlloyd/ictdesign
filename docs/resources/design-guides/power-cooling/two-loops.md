# Two loops and the coolant rise

This page settles which liquids run where in the building, and how warm each one is. The mechanical engineer decides
it with the rack's maker. For you it answers a practical question: which of the pipes on the ceiling plan may cross a
tray, and which may drip on one even when nothing leaks.

## Two loops that never mix

![Two closed loops side by side: rack coolant goes to the racks at 40 °C and returns to the cooling unit at 50 °C; building water comes to the cooling unit at 35 °C and leaves at 45 °C to the dry coolers outdoors](images/two-loops.svg)

- **The rack loop** carries coolant from the cooling unit to the racks and back. It is small, clean and filtered, because
  the channels in a cold plate are narrower than a hair is thick in some designs. Engineers call it the **technology
  cooling system**, or TCS.
- **The building loop** carries the heat from the cooling units to the equipment outdoors. It is large and holds ordinary
  treated water. It is the **facility water system**, or FWS.

The cooling unit stands between them. Heat crosses its heat exchanger, and liquid doesn't.

!!! mep "MEP for ICT: supply, return, rise and approach"

    **Supply** is the pipe that brings the cold side to the equipment, and **return** takes the warm side back. On drawings
    they are often `CHWS` and `CHWR` for chilled water, `FWS` and `FWR` for facility water, `TCS-S` and `TCS-R` for the rack loop.

    The **rise** (engineers write ΔT, "delta T") is return minus supply. The **approach** is how much warmer the rack loop's
    supply is than the building water that cools it. A heat exchanger always needs some. Here it is 5 °C.

## The one formula

The heat a liquid carries is its flow, times what each liter takes for each degree, times the rise. So for a given heat,
half the rise needs twice the flow. For one rack:

```pycon
>>> from ictdesign.spaces.cooling import flow_lpm, fluid
>>> # The flow for one 102 kW rack, at four rises
>>> for rise_c in (5, 10, 15, 20):
...     print(f"{rise_c:>2} °C: {flow_lpm(102, rise_c, fluid('pg25')):.0f} L/min")
 5 °C: 302 L/min
10 °C: 151 L/min
15 °C: 101 L/min
20 °C: 76 L/min
```

```pycon
>>> from ictdesign.draw.chart import Axis, LineChart, Series
>>> # PG25 and water over the same range
>>> rises_c = tuple(range(5, 21))
>>> flow_by_rise = LineChart(
...     rises_c,
...     (
...         Series("PG25", tuple(flow_lpm(102, r, fluid("pg25")) for r in rises_c)),
...         Series("Water", tuple(flow_lpm(102, r, fluid("water")) for r in rises_c), dash=True),
...     ),
...     x_axis=Axis("Coolant rise (°C)"),
...     y_axis=Axis("Flow for one rack (L/min)", lo=0),
...     title="The flow that 102 kW needs",
...     markers=False,
... )
```

<!-- output: flow_by_rise as flow-by-rise.svg -->
![Line chart of the flow one rack needs against the coolant rise: about 300 L/min at 5 °C, 151 at 10 °C and 76 at 20 °C, with water a little under PG25](images/flow-by-rise.svg)

The curve is steep on the left and flat on the right. Going from 5 to 10 °C saves half of the flow, and from 15 to 20 °C
only a quarter of what is left. Below about 10 °C every degree is expensive in pumps, pipes and cooling units.

## Water or glycol

PG25 is water with 25 % propylene glycol. It keeps things from growing in the loop and from freezing on the way to the
site. It carries a little less heat than water and is a little harder to pump. The rack's maker chooses it. Mixing in
anything else can cost the warranty of every rack on the loop, so nobody tops it up from a tap.

## Warm on purpose

Coolant at 40 °C sounds like a mistake. It is the point: a chip runs far hotter than that, and water that comes back at
45 °C can lose its heat to outdoor air in most climates without a chiller.

It also decides whether a pipe sweats. Water condenses on any surface colder than the air's **dew point**:

```pycon
>>> from math import log
>>> # The Magnus formula: the air's water vapor sets the dew point
>>> def dew_point_c(air_c, humidity_pct):
...     x = log(humidity_pct / 100) + 17.62 * air_c / (243.12 + air_c)
...     return 243.12 * x / (17.62 - x)
>>> f"{dew_point_c(27, 50):.1f} °C and {dew_point_c(27, 60):.1f} °C"
'15.7 °C and 18.6 °C'
```

In a room at 27 °C and half humid, anything under about 16 °C gets wet. The 40 °C rack loop never does. Chilled water at
7 °C always does unless it is insulated without a gap. So the question to ask about a pipe over your tray isn't only "can it
leak". It is "how cold is it, and who insulates it".

!!! mep "MEP for ICT: the pipes you will meet"

    | Pipe | About how warm | Sweats? | What to ask |
    | --- | --- | --- | --- |
    | Rack loop | 30 to 50 °C | No | Where are its joints and valves? |
    | Facility water for cooling units | 25 to 45 °C | Seldom | The same |
    | Chilled water for air handlers | 7 to 18 °C | Yes, if the insulation has a gap | Who checks the insulation? |
    | Condensate drain | Room | It carries water by design | Does it fall away from the racks? |
    | Sprinkler | Room | No | Is it wet or dry until a fire? |

    The temperatures are typical ranges. Take the design's own.

## What it means for your design

- Keep trays **beside** pipes and not under them. Where one has to cross, cross where the pipe has no joint, valve or drain.
- Ask for a drip pan under every pipe that has to run over a tray, and say so on your sheet.
- Leave the valves reachable. A valve above a full tray gets reached by somebody standing on the tray.
- Fiber in warm air is fine, and patch cords have a limit: check your cable's rated temperature against the air at the back
  of a rack, not against the room.

## What goes wrong

**The coolant's supply is lowered to "help" a hot row.** Under the dew point of the room, every hose, coupling and manifold
starts to drip, inside racks that nobody opens. A cooling unit should refuse to go there. Ask how it knows the room's
humidity, because that sensor is a port on your network.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Coolant supply and return | 40 and 50 °C, this page's own | Mechanical engineer and the rack's maker |
| Building water | 35 and 45 °C, this page's own | Mechanical engineer |
| The coolant | PG25 | The rack's maker |
| The room's air | 27 °C at most, 50 % humidity as an example | Mechanical engineer |

## Sources

The fluids are rows of [`cooling.toml`](../../../reference/data/cooling.md). PG25's values are from the Open Compute Project's
[Thermal Boundaries in AI
Infrastructure](https://www.opencompute.org/wp-content/uploads/2026/10/Thermal-Boundaries-in-AI-Infrastructure.pdf). The
dew point is the Magnus formula with the constants the World Meteorological Organization uses. The highest air
temperature, 27 °C, is the top of ASHRAE's recommended intake range as the US Department of Energy's guide gives it.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
