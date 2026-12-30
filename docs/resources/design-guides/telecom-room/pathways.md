# Pathways and firestop

A hundred and sixty-eight cables leave the room, half to each side. This page sizes what carries them,
checks the heat of the power inside them, and closes the holes they make in the fire-rated walls.

## The tray

The rule is to fill a tray to a quarter at first and never past a half. Cables always get added, and those at
the bottom can't be reached under a full load. [`pathways.tray`](../../../reference/pathways/tray.md) works
out the fill for the 84 cables on each side:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.tray import calculate
>>> from ictdesign.units import in_to_mm
>>> # Half of the floor's cables in each width of basket
>>> bundle = [CableLine.of("cat6a", 84)]
>>> for width_in in (4, 6, 8, 12):
...     result = calculate("tia", "basket", in_to_mm(width_in), in_to_mm(4), bundle)
...     print(f"{width_in:2} in wide, 4 in deep: {result.fill_pct:.0f} % full")
 4 in wide, 4 in deep: 37 % full
 6 in wide, 4 in deep: 25 % full
 8 in wide, 4 in deep: 19 % full
12 in wide, 4 in deep: 12 % full
```

A basket tray 6 in (152 mm) wide is just inside a quarter. It is the size this guide uses on both sides.

## From the tray to the desks

Along the rows, the cables hang in J-hooks. Each row of nine desks has 18 cables, and an access point adds two
more here and there. J-hooks are filled like conduit, to about 40 %:

```pycon
>>> from math import pi
>>> from ictdesign.pathways.components import products
>>> # 40 % of the space in a hook, over the area of one cable
>>> cable_mm = bundle[0].od_mm
>>> for slug in ("generic:jhook-2", "generic:jhook-4"):
...     hook = products()[slug]
...     hook_mm2 = pi * (hook.depth_mm / 2) ** 2
...     print(
...         f"{hook.depth_mm:.0f} mm hook: {int(0.40 * hook_mm2 / (pi * (cable_mm / 2) ** 2))} cables"
...     )
51 mm hook: 17 cables
102 mm hook: 71 cables
>>> round(hook.spacing_m, 2)
1.22
```

A 2 in hook is too small for a row, so the rows use 4 in hooks. They stand every 1.2 m, on supports of their
own. Cables must never lie on the ceiling tiles or hang from the wires that hold them.

## Heat in the bundle

An access point draws up to half an ampere over each pair of its cable, and the cables warm each other. A
bundle is safe while its center stays within 15 °C of the room:

```pycon
>>> from ictdesign.power.poe import bundle as heat, max_bundle
>>> # 24 cables in a bundle, each wire with 0.6 A on it
>>> result = heat(24, 0.6, awg=23, ambient_c=30)
>>> result.rise_c, result.conductor_c, result.passes
(1.67, 31.7, True)
>>> # The largest bundle that stays cool enough
>>> max_bundle(0.6, awg=23)
205
```

That is the worst case, with all 24 cables powering a large device. On this floor, only eight do. Tie the cables
in bundles of 24 at most and mix the access points among the desks.

## Through the walls

The room's walls are rated for one hour. Each tray that crosses one needs an opening the size of the tray, and
the gaps around the cables filled with a tested firestop system. The model finds the crossings and names the
category of system each needs:

```pycon
>>> from ictdesign.pathways.drops import Sleeve
>>> from ictdesign.pathways.firestop import RatedBarrier, check, penetrations
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, Space, floor_plan, rect
>>> # The room, with a tray through each of its rated walls
>>> room = Space("telecommunications-room", "TR-3", rect(18000, 10000, 4200, 3600))
>>> level = Layout(Floor("Level 3", rect(12000, 7000, 16000, 9000)), spaces=[room])
>>> level.pathways += [
...     Pathway("T-1 west", ((18600, 11700), (13000, 11700)), width_mm=152, carrier="basket"),
...     Pathway("T-2 east", ((21600, 11700), (27000, 11700)), width_mm=152, carrier="basket"),
... ]
>>> level.barriers += [
...     RatedBarrier("TR-3 west wall", ((18000, 10000), (18000, 13600)), 1),
...     RatedBarrier("TR-3 east wall", ((22200, 10000), (22200, 13600)), 1),
... ]
>>> # Nothing seals the walls yet
>>> for p in check(level):
...     print(p.message)
T-1 west crosses the 1 h TR-3 west wall at (18000, 11700) with no sleeve or opening there.
T-2 east crosses the 1 h TR-3 east wall at (22200, 11700) with no sleeve or opening there.
>>> # Add a rated slot where each tray goes through
>>> for tag, x in (("S-1", 18000), ("S-2", 22200)):
...     level.pathway_items.append(
...         Sleeve(tag, x, 11700, kind="slot", width_mm=200, depth_mm=150, rated=True)
...     )
>>> check(level)
[]
>>> # What the firestop has to do at each one
>>> for p in penetrations(level):
...     print(p.tag, p.via, p.category, f"{p.f_rating_h:g} h")
FS-1 T-1 west W-L-4xxx 1 h
FS-2 T-2 east W-L-4xxx 1 h
>>> from ictdesign.spaces.walls import WallOpening, plan_shapes, walls
>>> door = WallOpening(3, 900, 2100, name="Door", hinge="end", swing="out", offset_mm=300)
>>> shell = plan_shapes(walls(room.outline), [door], wall_width=50)
>>> plan = floor_plan(level, title="TR-3: trays and rated walls").add(*shell)
```

<!-- output: plan as firestop-plan.svg -->
![The trays out of TR-3 to the west and the east, each through a slot in a wall rated for one hour, with the two firestop penetrations marked](images/firestop-plan.svg)

W-L-4xxx is a class of systems: a cable tray through a wall of gypsum board. Pick a listed system from that
class, follow its drawing exactly, and label it on both sides. A hole opened for one more cable and left open is
the fault that inspectors find most often.

## What to agree with the other trades

- Trays need about 300 mm free above and on one side, so that cables can be laid in and not pulled.
- Keep data cables away from power cables and motors. The distances are in ANSI/TIA-569.
- Ask for the ceiling heights early. Ducts and pipes are bigger than trays and usually win.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
