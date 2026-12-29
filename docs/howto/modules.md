---
index: 311
group: "Spaces and data halls"
summary: "a module of racks with its power, cooling and fiber taken from the catalog, stamped across a floor, rolled up against the utility, fitted until something breaks, shipped by road, written to IFC and sized into halls by the planner."
---

# Stamp a pod across a data hall

A modular data center is designed once and built many times: a pod of racks with its power,
cooling and fiber is drawn, checked and priced as one unit, then stamped across a hall as often
as the hall's power allows. This recipe does that with
[`modules`](../reference/modules/index.md): it takes a pod from the catalog, stamps eight copies
on a hall floor, rolls up their loads against the building's utility, finds how many copies the
hall really takes, checks that a prefab block ships by road, writes the copies to IFC, and lets
the planner size halls in whole pods. It builds on [Lay out a data hall](floor-plan.md) for the
floor and on [Size a data hall from a compute requirement](planning.md) for the planner.

This is the [modules plan](https://github.com/eronlloyd/ictdesign/issues/548). Every module in
[`modules.toml`](../reference/data/modules.md) is a generic planning type: its ratings are
assumptions to replace with the project's own.

## The pod

[`module`](../reference/modules/catalog.md) gives a type from the catalog. The AI pod is two
rows of five 40 kW racks back to back on a hot aisle, with its services declared as interfaces
on its boundary: two power feeds on separate paths, a liquid loop and its fiber:

```pycon
>>> from ictdesign.modules import module, module_plan
>>> # A pod that comes with the library
>>> pod = module("pod-ai-10x40")
>>> pod.name, pod.size_mm
('AI pod, 10 racks at 40 kW', (3000.0, 4540.0))
>>> # What it needs from the building
>>> for i in pod.interfaces:
...     print(i.name, i.kind, i.path or "-")
PWR-A power A
PWR-B power B
TCS liquid -
FIBER network -
>>> d = module_plan(pod)
```

<!-- output: d as modules-pod.svg -->
![The pod's plan: two rows of five racks facing out from a shared hot aisle, with its power, liquid and fiber interfaces marked on its outline](images/modules-pod.svg)

## Stamp it on the floor

[`grid`](../reference/modules/stamps.md) places copies row by row. With `mirror_rows` every
second row is mirrored, so the two rows of pods meet back to back. Each copy is an occurrence
under its own key, and its racks are named after it:

```pycon
>>> from ictdesign.modules import grid, stamped_plan
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> # Eight copies in a hall
>>> hall = Layout(Floor("Data hall 1", rect(0, 0, 12000, 9080)))
>>> copies = grid(pod, 2, 4, names="POD-{n}", mirror_rows=True)
>>> [c.key for c in copies][:3]
['module:POD-1', 'module:POD-2', 'module:POD-3']
>>> d = stamped_plan(hall, copies, title="Data hall 1: eight pods")
```

<!-- output: d as modules-stamped.svg -->
![Eight pods stamped on the data hall in two rows of four, each outlined and labeled, with their interfaces on their boundaries](images/modules-stamped.svg)

[`flatten`](../reference/modules/stamps.md) puts the copies' racks into the layout itself, as
`POD-1/A1` and so on, so every check, drawing and export that works on a layout works on them.

## Roll up the loads

[`rollup`](../reference/modules/rollup.md) totals the copies through
[`spaces.capacity`](../reference/spaces/capacity.md), against the building's design basis:

```pycon
>>> from ictdesign.modules import rollup
>>> from ictdesign.spaces.capacity import Basis
>>> # What the building provides
>>> basis = Basis(utility_kw=4000, pue=1.3, power_redundancy="2N")
>>> # Add up the copies
>>> r = rollup(copies, basis=basis)
>>> r.racks, r.it_kw, r.liquid_kw, r.air_kw, r.facility_kw
(80, 3200.0, 2400.0, 800.0, 4160.0)
>>> # Too much power for the building
>>> for p in r.problems:
...     print(p.severity, p.message)
error Facility load at PUE 1.3: 4,160 kW over the 4,000 kW provided.
```

Each copy keeps its own totals, and its balance of what its racks need against what it
supplies:

```pycon
>>> # One copy's share
>>> pod1 = r.copies[0]
>>> pod1.name, pod1.it_kw, pod1.liquid_kw, pod1.weight_kg
('POD-1', 400.0, 300.0, 14000)
```

[`check`](../reference/modules/checks.md) finds the same problem, with every other one a set of
copies can have: copies that overlap, leave the floor or stand on a keepout, exhaust blown into
another copy's intakes, and supplies that fall short.

## How many pods the hall takes

Eight pods fit the floor, but not the utility. [`fit`](../reference/modules/checks.md) adds
copies one at a time while nothing new goes wrong, and says what stopped it:

```pycon
>>> from ictdesign.modules import fit
>>> # How many fit, and what stops the next one
>>> f = fit(pod, hall, basis=basis, names="POD-{n}")
>>> f.count, f.limit
(7, 'power')
>>> print(f.stopped_by[0].message)
Facility load at PUE 1.3: 4,160 kW over the 4,000 kW provided.
```

## Ship a prefab block

A prefab module is built and shipped as one piece. The 2 MW power block sits in a 40 ft
container footprint; [`transport`](../reference/modules/transport.md) tries each trailer in
[`transport.toml`](../reference/data/transport.md) against the US federal envelope and picks
the first one that needs no permit:

```pycon
>>> from ictdesign.modules.transport import transport
>>> # Can it go by road as it is?
>>> block = module("power-block-2mw")
>>> haul = transport(block, height_mm=2896, weight_kg=20000)
>>> haul.trailer.name, haul.road_height_mm, haul.legal
('53 ft step deck (lower deck)', 3912.0, True)
```

On a flatbed the same block stands too tall for the road:

```pycon
>>> # On another trailer it is too high, and needs a permit
>>> haul = transport(block, height_mm=2896, weight_kg=20000, trailer_slugs=["flatbed-48"])
>>> haul.permits
('oversize height',)
```

Doors and shafts on the way in are `Opening`s, and `pick_kg` checks the crane.

## Write the copies to IFC

[`module_ifc`](../reference/modules/ifc.md) writes the floor with its copies. A logical module
like the pod becomes an `IfcGroup` of its racks, a prefab one an `IfcElementAssembly`, each
with its roll-up in an `ICT_Module` property set:

```pycon
>>> from ictdesign.modules import module_ifc
>>> # The hall as a building model, one group for each pod
>>> model = module_ifc(hall, copies, project="Study", site="Campus", building="DC 1")
>>> pods = [g for g in model.groups if g.object_type == "MODULE"]
>>> len(pods), pods[0].name, len(pods[0].members)
(8, 'POD-1', 10)
```

Each row of a pod is a group of its own as well, `POD-1 A` and `POD-1 B`.

## Plan halls in whole pods

[`plan_halls`](../reference/modules/halls.md) asks the planner for the halls a compute
requirement needs and builds them of copies of one module. 1,152 GPUs take 16 racks, two pods,
the second with one rack in its second row:

```pycon
>>> from ictdesign.modules import plan_halls
>>> from ictdesign.planning import Requirement
>>> # Start from the need: how many pods does it take?
>>> need = Requirement(
...     "Study", system="dgx-gb200", gpus=1152, availability="F3", utility_kw=20000, phases=1
... )
>>> halls = plan_halls(need, pod, copy_prefix="POD")
>>> # The pods and rows it placed
>>> [c.key for c in halls.copies["DH-1"]]
['module:POD-1', 'module:POD-2']
>>> [(row.name, row.racks.value) for row in halls.plan.spaces[0].rows]
[('POD-1 A', 5), ('POD-1 B', 5), ('POD-2 A', 5), ('POD-2 B', 1)]
```

## Keep a project's own modules

A project changes a type with a variant, which keeps its slug, so its copies stay copies of one
module. [`dumps`](../reference/modules/catalog.md) and `loads` keep modules in TOML, in the same
form as the catalog:

```pycon
>>> from ictdesign.modules import Override
>>> from ictdesign.modules.catalog import dumps, loads
>>> # A pod with one rack left out
>>> short = pod.variant(Override("B5"))
>>> len(short.members), short.slug
(9, 'pod-ai-10x40')
>>> # Save it, and read it back
>>> list(loads(dumps([short])))
['pod-ai-10x40']
```

## See also

- [`modules` reference](../reference/modules/index.md)
- [Lay out a data hall](floor-plan.md)
- [Size a data hall from a compute requirement](planning.md)
- [Keep a building's capacity plan in one file](capacity-plan.md)
- [Model a telecom room in IFC](ifc.md)
