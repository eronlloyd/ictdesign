# Power and cooling fundamentals

This page settles what the rest of the guide counts. It follows the energy of one rack from the utility to
the outdoor air and names each step on the way.

## Power in, heat out

A computer does no work in the sense an engineer means. It lifts nothing and moves nothing, so every
kilowatt that goes in as power comes out as heat. Power and cooling are the same number, counted twice:

![One rack's energy: 120 kW comes in from the utility through the UPS and a busway, 102 kW leaves by liquid through a cooling unit and 18 kW by air through an air handler, and all of it ends outdoors](images/energy-path.svg)

So a hall has two supply chains, and it is only as large as the weaker one. A row with power it can't cool is
as useless as a row it can cool and not power.

## One number, three units

The 120 kW is amps to the electrician. The 102 kW that leaves by liquid is liters a minute to the pipe
fitter, and the 18 kW that leaves by air is cubic meters an hour to whoever moves the air:

```pycon
>>> from math import sqrt
>>> from ictdesign.spaces.cooling import airflow_m3_per_h, flow_lpm, fluid
>>> # One 120 kW rack: its current, its coolant and its air
>>> amps = 120_000 / (sqrt(3) * 415)
>>> coolant_lpm = flow_lpm(102, 10, fluid("pg25"))
>>> air_m3_per_h = airflow_m3_per_h(18, 12)
>>> f"{amps:.0f} A, {coolant_lpm:.0f} L/min and {air_m3_per_h:,} m³/h"
'167 A, 151 L/min and 4,473 m³/h'
```

- **Amps** follow from the voltage: here 415 V between the lines of a three-phase supply, at a power factor
  of 1.
- **Liters a minute** follow from how much warmer the coolant comes back, here 10 °C.
- **Cubic meters an hour** follow from how much warmer the air comes back, here 12 °C.

All three have the same form: the load divided by what each unit of flow carries. Raise the voltage or
the temperature difference and less has to move. Most of this guide is about those two choices.

!!! mep "MEP for ICT: power is a link budget turned around"

    A link budget starts with what the transmitter gives and takes the losses away. A power budget starts at the load and adds: the rack's
    120 kW, then the pumps, the fans, and what the transformers and the UPS lose. So the utility's figure is always larger than the hall's. The building's total
    divided by its IT load is called **PUE** (power usage effectiveness). At 1.2, a hall of 20 MW needs 24 MW from the utility.

    Two units look alike. **kW** is what does the work and becomes heat. **kVA** is volts times amps, which is what cables and transformers have to carry. The ratio
    between them is the **power factor**. Modern power supplies are close to 1, so the two are nearly the same here. In an old building they may not be.

## Two ways out for the heat

Air can't cool a rack like this one alone. If it took all of the heat, this much would have to pass through
one cabinet:

```pycon
>>> # The same rack cooled by air alone
>>> airflow_m3_per_h(120, 12)
29821
```

That is more than eight cubic meters every second. So a coolant takes most of the heat from the chips
through cold plates, and air takes the rest from the parts that have none: power supplies, network adapters
and drives. The liquid's part is the **liquid share**, taken as 85 % here. The other 18 kW is easy to
forget, and is more than many whole racks used to draw.

## Words to know

| Word | Meaning |
| --- | --- |
| **Path** | One complete chain of equipment from the source to the rack. Two paths share nothing that can fail |
| **Redundancy** | What is there beyond what the load needs, so that something can fail or be serviced |
| **Busway** | An enclosed set of bars that runs over a row, in place of many cables |
| **Tap box** | A box with a breaker that plugs into a busway and feeds one rack |
| **CDU** | Coolant distribution unit, called a cooling unit here: pumps and a heat exchanger between the racks' coolant and the building's water |
| **Rise** | How much warmer the coolant or the air is when it comes back |
| **PG25** | Water with 25 % propylene glycol, a common coolant in the racks' loop |
| **Containment** | Doors and panels that close an aisle, so cold and hot air don't mix |
| **Pod** | Here, 32 GPU racks and their network racks, which share one compute network |

## What reaches your drawing

| Of the chain | What you draw because of it |
| --- | --- |
| Busway and tap boxes | A tray that keeps clear of them, and cords from two paths to each switch |
| Cooling units | Fewer cabinet positions, and network ports for their controls |
| Pipes and hoses | Trays beside them or over them, never where a leak would run |
| Air | Closed aisles, sealed cable openings, blanking panels |
| Meters, sensors and breakers | A network of its own, which has to work when the power doesn't |

## Who settles what

| Decision | Who | What it changes |
| --- | --- | --- |
| The rack and its load | Owner | Everything after it |
| Voltage, paths and spares | Electrical engineer | Busways, their weight and their height |
| Coolant, its rise and spares | Mechanical engineer, with the rack's maker | Cooling units, pipes and the pods that fit |
| Which positions stay open | You, if you draw the layout | Whether the cooling units have a place to stand |
| What hangs over a row, and where | All of them, together | Whether it fits under the ceiling |

## What goes wrong

**The spare is counted as capacity.** Two paths of 100 kW each make a good feed for a 100 kW rack, not for
one of 200 kW. The larger rack works for years, until the first path fails and takes the second with it. The
rule for every step in the picture is to take away what may fail, and only then compare with the load.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Liquid share | 85 %, an assumption | The rack's maker |
| Coolant rise | 10 °C, a planning default | Mechanical engineer |
| Air rise | 12 °C, a planning default | Mechanical engineer |
| Voltage | 415 V, a planning default | Electrical engineer |

## Sources

The coolant's properties are from the Open Compute Project's *Thermal Boundaries in AI Infrastructure*
and are rows of [`cooling.toml`](../../../reference/data/cooling.md), as are those of air. The rack's
120 kW is NVIDIA's, and [the page on the load](load.md) says where it comes from.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
