---
index: 205
group: "Spaces and data halls"
summary: "a hut's heat and air conditioners, lights, generator and fuel, a budget from your own price list, and the work on a calendar with its critical path and hold points."
---

# Plan the services and the schedule of a small telecom building

A telecom hut has everything a data hall has, in one room: heat to carry away, a generator, lights,
a budget, and trades that must arrive in the right order. In a large building an engineer owns each
of these. In a hut the ICT designer usually works them out first and hands them over to be checked.
This recipe does that for a 12 × 20 ft hut that serves a neighborhood with fiber.

Every rating below is an example. Take yours from the data sheets, and have the mechanical and
electrical design of a real building done by engineers licensed where it stands.

## Add up the heat

[`spaces.heatgain`](../reference/spaces/heatgain.md) takes the envelope surface by surface. The sun
makes the roof hotter than the air, so it gets a temperature of its own from `sun_air_c`. The
equipment's heat is what the [UPS](../reference/power/ups.md) takes in, because its losses stay in
the room:

```pycon
>>> from ictdesign.power.ups import Ups
>>> from ictdesign.power.ups import calculate as ups_result
>>> from ictdesign.spaces.heatgain import CoolingUnit, Surface, heat_gain, sun_air_c
>>> from ictdesign.spaces.heatgain import check as check_cooling
>>> # The UPS gives off heat as well
>>> ups = ups_result(Ups("UPS-A", 3, 3, efficiency=((1.0, 0.92),)), [1171])
>>> # Sun makes the roof hotter than the air
>>> roof_c = sun_air_c(35, sun_w_per_m2=900, absorbed_fraction=0.7)
>>> # What the building is made of: area and heat let through
>>> envelope = [
...     Surface("Walls", 48.1, 0.45),
...     Surface("Door", 2.1, 2.0),
...     Surface("Roof", 19.4, 0.25, outside_c=roof_c),
...     Surface("Floor", 19.4, 0.4, outside_c=20),
... ]
>>> # Add up all the heat
>>> gain = heat_gain(
...     envelope, inside_c=24, outside_c=35, equipment_w=ups.input_w, lighting_w=120, air_m3_h=25
... )
>>> # List where it comes from
>>> for name, watts in gain.parts:
...     print(f"{name:12} {watts:7.1f} W")
Walls          238.1 W
Door            46.2 W
Roof           233.3 W
Floor          -31.0 W
Outdoor air     92.1 W
Equipment     1272.8 W
Lighting       120.0 W
>>> # The total, in W and in BTU/h
>>> gain.total_w, gain.total_btu_per_h
(1971.5, 6727.0)
```

The equipment is most of it. Each air conditioner has to carry the room alone, so `check` takes the
largest out:

```pycon
>>> # Two air conditioners, one of them a spare
>>> units = [CoolingUnit("AC-1", 2800), CoolingUnit("AC-2", 2800)]
>>> # An empty list: one is enough
>>> check_cooling(gain, units, spares=1)
[]
```

Use the maker's *sensible* capacity at your temperatures, which is less than the nominal one.

## Light the room

[`spaces.lightlevel`](../reference/spaces/lightlevel.md) gives the fixtures for an average light level by
the lumen method, and where an even grid puts them:

```pycon
>>> from ictdesign.spaces.lightlevel import Fixture, average_lux, fixtures_for, grid
>>> # One light, from its data sheet
>>> strip = Fixture("LED strip, 1200 mm", light_lm=4000, input_w=30)
>>> # How many for 400 lux?
>>> n = fixtures_for(400, strip, area_m2=19.4, utilization_factor=0.65, loss_factor=0.8)
>>> # The number, and the light they really give
>>> n, average_lux(strip, n, area_m2=19.4, utilization_factor=0.65, loss_factor=0.8)
(4, 428.9)
>>> # Where to hang them
>>> grid(5792, 3354, columns=2, rows=2)
((1448.0, 838.5), (4344.0, 838.5), (1448.0, 2515.5), (4344.0, 2515.5))
```

## Size the generator

A generator's running load is the easy part. What decides its size is usually the motor that starts
while everything else runs. [`power.generator`](../reference/power/generator.md) starts the loads in
steps, here the UPS and lights first and then one air conditioner at a time:

```pycon
>>> from ictdesign.power.generator import Generator, GeneratorLoad, recharge_w
>>> from ictdesign.power.generator import calculate as generator_result
>>> # Filling the batteries again takes power too
>>> recharge = recharge_w(8000, hours=10, efficiency=0.85)
>>> # Everything the generator feeds, and what starts when
>>> loads = [
...     GeneratorLoad("UPS and recharge", ups.input_w + recharge, power_factor=0.95),
...     GeneratorLoad("Lights", 120, power_factor=0.9),
...     GeneratorLoad("AC-1", 1100, power_factor=0.85, starting_va=7000, step=2),
...     GeneratorLoad("AC-2", 1100, power_factor=0.85, starting_va=7000, step=3),
... ]
>>> # This one is too small
>>> small = Generator("G-1", kw=8, kva=8, step_kva=6)
>>> [p.message for p in generator_result(small, loads).problems]
['Step 2 (AC-1) starts at 7.0 kVA; G-1 takes 6 kVA in one step: start them apart, or soft-start the largest.', 'Step 3 (AC-2) starts at 7.0 kVA; G-1 takes 6 kVA in one step: start them apart, or soft-start the largest.']
>>> # A larger one, with its fuel use and tank
>>> chosen = Generator(
...     "G-1", kw=10, kva=10, step_kva=9, fuel_l_per_h=((0.5, 2.6), (1.0, 4.2)), tank_l=200
... )
>>> # Does it run for 72 hours?
>>> r = generator_result(chosen, loads, runtime_target_h=72)
>>> # Load, hardest start and hours on one tank
>>> r.running_w, r.load_pct, r.hardest_step, r.runtime_h, r.passes
(4534.0, 45.3, 2, 76.9, True)
```

## Price the bill of materials

The library ships no prices. Keep your own list as CSV, and
[`parts.prices`](../reference/parts/prices.md) joins it to the bill of materials. Whatever it can't price
is named, so a budget never leaves something out in silence:

```pycon
>>> from datetime import date
>>> from ictdesign.parts.prices import BomLine, PriceList, budget_table, price_bom
>>> # Prices from your own list
>>> prices = PriceList.from_csv("""part,unit,unit_price,currency,date
... CAB-42U,each,1000.00,USD,2026-11-02
... FE-4U,each,400.00,USD,2026-11-02
... RUNWAY-12,m,50.00,USD,2026-02-10
... """)
>>> # What to buy
>>> lines = [
...     BomLine("CAB-42U", 4, description="Cabinet, 42U, 600 × 1070 mm"),
...     BomLine("FE-4U", 4, description="Fiber enclosure, 4U"),
...     BomLine("RUNWAY-12", 5.3, "m", "Cable runway, 12 in"),
...     BomLine("G-1", 1, description="Generator, 10 kW"),
... ]
>>> # Leave out prices over 180 days old
>>> budget = price_bom(lines, prices, on=date(2026, 12, 22), max_age_days=180)
>>> # The total isn't complete yet
>>> budget.totals, budget.complete
({'USD': Decimal('5865.00')}, False)
>>> # What is missing
>>> [p.message for p in budget.problems]
['RUNWAY-12 is priced as of 2026-02-10, 315 days before 2026-12-22: get a new price.', 'G-1 has no price: add it to the price list.']
```

`budget_table(budget)` draws it as a schedule for a sheet, and its `csv()` gives a spreadsheet.

## Put the work in order

[`planning.deployment`](../reference/planning/deployment.md) puts tasks on the calendar. A task names
what it comes `after`, and a `hold` is an inspection that must pass before the next task starts. A
lead time in weeks is five working days for each:

```pycon
>>> from ictdesign.planning.deployment import Task, gantt, schedule
>>> # The jobs, how long they take, and what waits for what
>>> tasks = [
...     Task("permit", "Permit", 20, phase="Prepare", hold="Permit issued"),
...     Task("ac", "Air conditioners: lead time", 30, phase="Prepare"),
...     Task("gen", "Generator: lead time", 60, phase="Prepare"),
...     Task(
...         "slab", "Slabs, conduits and ground ring", 8, ("permit",), "Build", hold="Before the pour"
...     ),
...     Task("shell", "Building shell and roof", 15, ("slab",), "Build"),
...     Task("power", "Electrical service and lights", 8, ("shell",), "Build", hold="Electrical"),
...     Task("cool", "Air conditioners", 3, ("power", "ac"), "Build"),
...     Task("racks", "Runway, cabinets and bonding", 4, ("power",), "Fit out", hold="Bond test"),
...     Task("fiber", "Enclosures, splicing, OTDR", 8, ("racks",), "Fit out", hold="Fiber accepted"),
...     Task("genset", "Set and connect the generator", 3, ("gen", "power"), "Fit out"),
...     Task("active", "UPS, network, OLTs, security", 5, ("racks", "cool"), "Fit out"),
...     Task(
...         "test", "Power failure and load test", 2, ("genset", "active"), "Turn up", hold="Witnessed"
...     ),
...     Task("live", "First subscriber", 0, ("test", "fiber"), "Turn up"),
... ]
>>> # Give it a start day and the holidays
>>> plan = schedule(tasks, start=date(2027, 3, 1), holidays=[date(2027, 5, 31)])
>>> # The last day, the working days, and the jobs that can't slip
>>> plan.finish.isoformat(), plan.days, plan.critical
('2027-05-28', 65, ('gen', 'genset', 'test', 'live'))
>>> # Draw the schedule
>>> chart = gantt(plan, title="Telecom hut")
```

<!-- output: chart as small-building-schedule.svg -->
![A bar chart of thirteen tasks in four phases over working days, the critical path in red with a dark outline, a diamond at each hold point, and a date at each week](images/small-building-schedule.svg)

Here the generator's lead time sets the finish, not the site. The rows give each task's float: how long
it can slip before the end does. With a generator from stock, the building is what everyone waits for:

```pycon
>>> # What if the generator comes from stock?
>>> stock = [
...     Task("gen", "Generator: from stock", 10, phase="Prepare") if t.id == "gen" else t for t in tasks
... ]
>>> # Two days sooner, and now the permit sets the pace
>>> plan2 = schedule(stock, start=date(2027, 3, 1), holidays=[date(2027, 5, 31)])
>>> plan2.finish.isoformat(), plan2.critical
('2027-05-26', ('permit', 'slab', 'shell', 'power', 'racks', 'fiber', 'live'))
```

`schedule_table(plan)` gives the same schedule as a table, for a sheet or, with `csv()`, a
spreadsheet.

## Next

- [Bond the building](bonding.md) and [draw its single line](schematics.md).
- [Power a rack on two feeds](../topics/power.md) and see [what one failure leaves](dc-power.md).
- [Put the drawings on sheets](drawing-sets.md).
