---
index: 304
group: "Spaces and data halls"
summary: "a site survey for a 120 kW liquid cooled rack: what to measure, the limit for each answer worked out from the rack, and what stands in the way."
---

# Survey a hall for 120 kW racks

A hall built for 10 kW racks has to change before a 120 kW one arrives. The rack may not fit the
lift, the floor may not hold it, and the room's air can't cool it alone. This recipe makes the
list of what to measure from the rack itself, then checks what you found. It uses
[`spaces.survey`](../reference/spaces/survey.md) and
[`spaces.cooling`](../reference/spaces/cooling.md).

## Describe the rack

Take these from the maker's data sheet. The values here are an example:

```pycon
>>> from ictdesign.spaces.survey import SurveyRack, survey
>>> # The rack you want to bring in
>>> rack = SurveyRack(
...     kw=120,
...     weight_kg=1400,
...     height_mm=2300,
...     width_mm=600,
...     depth_mm=1100,
...     liquid_fraction=0.85,
... )
```

`liquid_fraction` is the share of the heat its cold plates take. The rest still goes into the
room.

## Print the list

```pycon
>>> # What to find out, and what it needs
>>> for q in survey(rack):
...     print(f"{q.group}: {q.question} [{q.limit_text}]")
Way in: Narrowest clear opening from the dock to the hall [at least 600 mm]
Way in: Lowest clear height from the dock to the hall [at least 2300 mm]
Way in: Rated load of the lifts, ramps and floor on the way [at least 1400 kg]
Floor: Rated uniform load of the floor at the rack [at least 2121 kg/m²]
Power: Power to the rack from feed A, with feed B down [at least 120 kW]
Power: Power to the rack from feed B, with feed A down [at least 120 kW]
Power: Is there a written lockout procedure for the rack's feeds? [yes]
Cooling: Coolant flow at the rack's connections [at least 146.9 L/min]
Cooling: Is there leak detection at the rack and under the pipes? [yes]
Cooling: Heat the room's air can take from this rack [at least 18 kW]
Cooling: Air temperature at the rack's intake [18 to 27 °C]
Space: Clear depth in front of the rack [at least 900 mm]
Pathways: Clear height above the cable tray [at least 304.8 mm]
Pathways: Does the tray have room and load rating left for the fabric's cables? [yes]
Grounding: Is there a bonding conductor at the rack's position? [yes]
```

The two cooling lines come from the split between liquid and air:

```pycon
>>> from ictdesign.spaces.cooling import split
>>> # The coolant it takes, and the heat left in the air
>>> heat = split(rack.kw, rack.liquid_fraction)
>>> heat.flow_lpm, heat.air_kw, heat.airflow_m3_per_h
(146.9, 18.0, 4473)
>>> # The room's air can't carry that heat
>>> heat.room_air_enough
False
```

Even with 85 % of the heat in the water, this rack leaves 18 kW to the air. That is more than a
contained aisle usually handles, so plan rear door coolers or in-row units too.

## Check what you found

Answer by each question's `slug`:

```pycon
>>> from ictdesign.spaces.survey import check
>>> # What you measured on site
>>> found = {
...     "door-width": 910,
...     "door-height": 2130,
...     "path-load": 1800,
...     "floor-load": 1200,
...     "feed-a": 140,
...     "feed-b": 140,
...     "lockout": True,
...     "coolant-flow": 0,
...     "leak-detection": False,
...     "air-cooling": 15,
...     "intake": 24,
...     "front-clear": 1200,
...     "tray-headroom": 150,
...     "tray-room": True,
...     "bonding": True,
... }
>>> # Where the building falls short
>>> for problem in check(rack, found):
...     print(problem)
error (short): Lowest clear height from the dock to the hall: 2130 mm, and it needs at least 2300 mm.
error (short): Rated uniform load of the floor at the rack: 1200 kg/m², and it needs at least 2121 kg/m².
error (short): Coolant flow at the rack's connections: 0 L/min, and it needs at least 146.9 L/min.
warning (short): Is there leak detection at the rack and under the pipes? No.
error (short): Heat the room's air can take from this rack: 15 kW, and it needs at least 18 kW.
warning (short): Clear height above the cable tray: 150 mm, and it needs at least 304.8 mm.
```

A question with no answer is a problem as well, so a half-finished survey can't pass:

```pycon
>>> # A question with no answer is listed too
>>> del found["floor-load"]
>>> [p.refs[0] for p in check(rack, found) if p.kind == "unanswered"]
['floor-load']
```

## Know who decides

- **Floor.** The limit is the rack's weight over its own footprint, the hardest case. A
  structural engineer decides what the slab or raised floor takes, and what the casters do to
  it.
- **Tray headroom.** The 12 in (305 mm) above a tray is common in owner standards and new in the
  2026 NEC as 392.18(F), with exceptions that can cover IT equipment rooms. Ask your inspector
  which edition applies.
- **Power.** Each feed must carry the whole rack alone:
  [check the failover](pdu-phases.md) phase by phase.
- **Weight in the tray.** [Follow the cable weight to the hanger](cable-weight.md) before you say
  yes to the tray question.

## Learn more

The [busbar and liquid loop sheet](../resources/reference-sheets.md#power) has the current and coolant flow
for racks from 15 to 140 kW on one page.
