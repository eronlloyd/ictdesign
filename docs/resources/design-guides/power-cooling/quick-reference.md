# Quick reference

The words, the formulas and the questions of this guide on one page, for the meeting.

## Formulas

| To find | Formula | In this hall |
| --- | --- | --- |
| Three-phase current | A = W ÷ (1.73 × volts × power factor) | 120 kW at 415 V: 167 A |
| DC current | A = W ÷ volts | 120 kW at 800 V: 150 A |
| What a busway carries | kW = 0.8 × 1.73 × volts × amps ÷ 1000 | 1,000 A: 575 kW |
| Coolant flow | L/min = kW × 60 ÷ (kg/L × kJ/kg °C × rise) | 102 kW at 10 °C: 151 L/min |
| Quick coolant flow, PG25 | L/min ≈ 14.8 × kW ÷ rise | The same |
| Airflow | m³/h = kW × 3600 ÷ (1.2 × 1.006 × rise) | 18 kW at 12 °C: 4,473 m³/h |
| Quick airflow | m³/h ≈ 3,000 × kW ÷ rise | 4,500 m³/h |
| Load left on each path | kW = load ÷ (paths − lost) | 120 kW, four paths, one lost: 40 kW |

Check them against the library:

```pycon
>>> from ictdesign.spaces.cooling import airflow_m3_per_h, flow_lpm, fluid
>>> # The library's answer beside the rule of thumb
>>> flow_lpm(102, 10, fluid("pg25")), round(14.8 * 102 / 10, 1)
(151.2, 151.0)
>>> airflow_m3_per_h(18, 12), 3000 * 18 / 12
(4473, 4500.0)
```

## Units

| | | |
| --- | --- | --- |
| 1 kW | 3,412 BTU/h | 0.284 tons of cooling |
| 1 ton of cooling | 12,000 BTU/h | 3.517 kW |
| 1 gpm | 3.785 L/min | |
| 1 cfm | 1.699 m³/h | |
| 1 kW/m² | 92.9 W/ft² | |
| 1 kg/m | 0.672 lb/ft | |
| A rise of 10 °C | A rise of 18 °F | |

## Questions for the electrical engineer

1. How many paths are there, what are they called, and how many can be lost?
2. Where is the last point that they share?
3. What voltage, and how many busways over the fullest row? What size are they, tap boxes included?
4. Where are the end feeds, and what working space do you need over the racks?
5. Which of my rooms are on the UPS, and for how many minutes?
6. How many network ports do your meters and controls need, where, and by when?
7. Could the racks go to DC later? What would you need in the rows?

## Questions for the mechanical engineer

1. What coolant rise are you designing for, and has the rack's maker agreed to it in writing?
2. How many cooling units for each pod, how many of them spare, and may they stand in the rows?
3. What are the outside sizes of the pipes over a row, with insulation and flanges? Where are the valves?
4. Which pipes are colder than the room's dew point?
5. What takes the heat that the coolant leaves in the air? Will there be rear doors?
6. Which aisle is closed, and how high is its roof?
7. When is the loop flushed, and which aisles do you need for it?
8. How many network ports do your units, sensors and controls need? What do they do without the network?

## Questions for the structural engineer

1. What may hang from the ceiling, for each square meter and at one point?
2. What may stand on the floor under one foot, and roll over it?
3. Is there a seismic requirement, and who designs the bracing?

## Questions for the rack's maker

1. What does the rack draw at work, and at its peak?
2. What share of the heat does the coolant take?
3. What is the least flow at your supply temperature, and what does the rack do when it gets less?
4. How many feeds does it have, and what happens when one is lost?
5. Where are the openings for power, coolant and data, and which way does the air go?
6. How many management ports, on which networks?

## Words

| Word | Meaning |
| --- | --- |
| **Approach** | How much warmer the coolant is than the building water that cools it |
| **ATS, STS** | Transfer switches that move a load from one source to another, the second without a gap |
| **BMS** | Building management system: what watches and runs the plant |
| **Busway** | An enclosed set of bars that runs over a row and feeds it |
| **CDU** | Coolant distribution unit, called a cooling unit here |
| **Containment** | Doors, panels and a roof that close an aisle |
| **CRAH, CRAC** | Room air coolers, with a water coil or with their own compressor |
| **Dew point** | The temperature under which a surface gets wet |
| **End feed** | The box at the end of a busway where its cables arrive |
| **FWS, TCS** | The building's water loop and the racks' coolant loop |
| **Header, branch, manifold** | The pipe along a row, the line to a rack, and what shares the flow inside it |
| **IST** | Integrated systems test: everything together, while things are made to fail |
| **Liquid share** | The part of a rack's heat that the coolant takes |
| **MDA** | Main distribution area, where the hall's trunks meet |
| **N, N+1, 2N** | What the load needs; that and one more; two complete sets |
| **Path** | One complete chain of power from the source to the rack |
| **PG25** | Water with 25 % propylene glycol |
| **Plenum** | A space that carries air, such as the one under a raised floor |
| **Quick disconnect** | A coupling that closes itself when it is pulled |
| **RDHx** | Rear door heat exchanger: a coil in place of a rack's rear door |
| **RFI, submittal** | A written question to the design team, and the product sent for its approval |
| **Rise** | How much warmer the coolant or air comes back. Engineers write ΔT |
| **Tap box** | A box with a breaker that plugs into a busway and feeds a rack |
| **Working space** | Clear space kept in front of electrical equipment, for a person |

## Sources

The formulas are those of the pages before this one. The units are standard conversions, rounded.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
