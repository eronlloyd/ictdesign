# Splicing, expansion and bonding

A tray run is only as good as its joints. Each one has to hold the load, let the metal move, and carry a fault to
ground. All three are often left off the drawings.

## Where a splice goes

- **Near a quarter of the span**, between a support and the middle. There the tray bends least. Moving splices from
  over the supports to the quarter points can reduce the sag in the middle several times.
- **Never at the middle of a span, and never on a support.**
- **At most one between two supports.** A section should be at least as long as the span.
- **No splice in the end spans**, where the tray carries the most.
- **Both sides, every bolt.** Heads go inside and nuts outside, so threads can't cut the cables.

## Baskets

Baskets are joined with clamps on the wires. How many depends on the width. One maker asks for 3 bolted splices up to 8 in
wide, 4 up to 24 in, 5 at 30 in and 6 at 36 in. Push-on splices are quick, but the same maker lists only the bolted
ones for bonding.

## Long runs move

Metal grows as it warms. On a straight run with no bends the movement has to go somewhere:

```pycon
>>> from ictdesign.pathways.joints import growth_mm, longest_run_m
>>> # How far 100 m of tray moves for a change of 14 °C
>>> for material in ("aluminum", "stainless-steel", "black-steel"):
...     moves = growth_mm(material, length_m=100, change_c=14)
...     far = longest_run_m(material, change_c=14)
...     print(f"{material}: 100 m moves {moves:.0f} mm; an expansion splice every {far:.0f} m")
aluminum: 100 m moves 32 mm; an expansion splice every 79 m
stainless-steel: 100 m moves 22 mm; an expansion splice every 115 m
black-steel: 100 m moves 16 mm; an expansion splice every 155 m
```

That is for a change of 14 °C (25 °F), as indoors. Outdoors the change can be several times that, and the distance
shrinks to match. An **expansion splice** takes about 1 in (25 mm). Fix the tray down at the support nearest the
middle between two of them, and let it slide in guides at the rest. Put a support close to each side of the splice.
[Below](#bonding-joint-by-joint), the library works out which support is which.

## Bonding, joint by joint

Bonding makes the whole route one conductor, back to the room's busbar. A cable tray that carries no power is bonded
too. The question at every joint is whether the metal still conducts:

```pycon
>>> from ictdesign.pathways.joints import joint_kinds
>>> # The kinds of joint, and the jumpers each needs
>>> for row in joint_kinds().values():
...     print(f"{row['label']} (jumpers: {row.get('jumpers', 0)}). {row['why']}")
Splice between sections (jumpers: 0). A plate or clamp the maker lists for bonding, tight on bare metal, carries the fault; a painted one doesn't until the paint is off.
Expansion splice (jumpers: 2). Its plates slide in slotted holes, so they can't be counted on to conduct: one jumper on each side.
Hinged splice (jumpers: 0). The makers we read list theirs as bonded without a jumper. Check yours, and add one on each side if it isn't listed.
Basket turned or joined on site (jumpers: 1). The wires that carried the current were cut to make the turn.
Gap in the tray (jumpers: 1). Two trays that stop short of each other, at a wall or between levels, are two separate pieces of metal.
Expansion splice at a joint of the building (jumpers: 2). The two parts of the building move apart, so the tray has to slide there: its plates can't be counted on to conduct, and take one jumper on each side.
```

[Plan around a building's expansion joint](../../../../howto/building-expansion-joints.md) shows how a planned hall
gets that last one.

The library finds every joint of a layout. Here are a ladder 99 m long and a basket that stops at a wall and goes on
beyond it:

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.joints import joints
>>> from ictdesign.pathways.review import Carried, mark, route
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A tray 99 m long, and two short ones with a gap between them
>>> hall = Layout(Floor("Hall", rect(0, 0, 100000, 6000), ceiling_mm=3600))
>>> hall.pathways += [
...     Pathway("Long", ((500, 1000), (99500, 1000)), 304.8, product="generic:ladder-12x4"),
...     Pathway("Room", ((500, 3000), (5000, 3000)), 304.8, product="generic:basket-12x4"),
...     Pathway(
...         "Hallway", ((5400, 3000), (9000, 3000), (9000, 5000)), 304.8, product="generic:basket-12x4"
...     ),
... ]
>>> # Every joint in the layout, with its bonding jumpers
>>> found = joints(hall)
>>> sum(joint.jumpers for joint in found)
4
>>> # Review them for the 30 kg/m of cable planned in each
>>> planned = Carried(kg_per_m={"Long": 30, "Room": 30, "Hallway": 30})
>>> for issue in route(hall, ["Long", "Room", "Hallway"]).review(planned):
...     print(issue.problem.message)
Long runs straight for 99 m and moves 32 mm over 14 °C: put in 1 expansion splice, each with two bonding jumpers.
Room and Hallway stop short of each other: bond across the gap with a jumper.
```

The long ladder has an expansion splice in the middle, so each half is clamped down at one support and slides in guides
at the others:

```pycon
>>> from collections import Counter
>>> from ictdesign.pathways.joints import held
>>> # How each support of the long run holds it
>>> Counter(held(hall).values())
Counter({'guide': 26, 'fixed': 2})
```

Close up, the ends of the two baskets and the turn made on site:

```pycon
>>> # Draw the two short trays on their own, large enough to read
>>> near = Layout(Floor("Wall", rect(0, 0, 10000, 6000), ceiling_mm=3600))
>>> near.pathways += hall.pathways[1:]
>>> # Draw the plan, with each finding marked on it
>>> plan = mark(pathway_plan(near), route(near, ["Room", "Hallway"]).review())
```

<!-- output: plan as joints.svg -->
![Two baskets in plan that stop short of each other, with the gap to bond across marked](images/joints.svg)

Ask for the bonding, and the jumpers join the model and the bill of materials. Jumpers are green here:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.assemblies import bom
>>> # Order the expansion splices, guides and jumpers with the tray
>>> for quantity, unit, part, name, level in bom(hall, bonding=True):
...     if "xpansion" in name or "jumper" in name:
...         print(f"{quantity:g} {name}")
1 Expansion splice kit (two slotted plates)
52 Expansion guide (tray slides along its support)
4 Bonding jumper, 16 in
>>> model = ifc_model(near, detail="fine", bonding=True)
>>> model.spaces = []
>>> bonded = model_view(model, azimuth_deg=30, elevation_deg=30, labels=False)
```

<!-- output: bonded as bonded.svg -->
![The two baskets with a green jumper across the gap between them and another under the turn](images/bonded.svg)

A sold jumper can be as short as 16 in (400 mm), so measure the gap before you order one.

## A bonding checklist

- **Each end** of the route is bonded to a busbar, and long routes at points between. One maker says about every 60 ft
  (18 m) for basket.
- **Each jumper is listed**, tight, and sized. In telecommunications spaces 6 AWG is the usual least size. For
  power trays the NEC sizes it from the circuit's overcurrent device.
- **Paint and coatings** are taken off under every lug and splice that has to conduct, or a listed piercing part is used.
- **Metals match.** Copper on aluminum or bare galvanized steel corrodes. Use tinned lugs and a joint compound.
- **It is measured.** One guide specification asks for no more than 0.00033 ohm across a splice, tested end to end.
- **The tray is an equipment grounding conductor** only if it is marked as one, with enough metal for the circuit. A
  steel tray can't serve above 600 A, whatever its size.

The [telecommunications room guide](../../telecom-room/index.md) has the busbars and the conductors that lead to them.

---

Sources: ABB Thomas & Betts, [metal cable tray technical
information](https://tnb.ca.abb.com/en/pdf-catalogues/cable-tray-systems/tnb-cable-tray/Technical_information.pdf),
pp. A19 and A26 to A29; Panduit, [wire basket overhead cable tray
guide](https://www.panduit.com/content/dam/panduit/en/wire-routing-management-protection/documents/frag01-sa-eng-wire-basket-overhead-cable-tray/wire-basket-overhead-cable-tray-web-frag01-sa-eng.pdf);
Snake Tray, [aluminum cable tray
accessories](https://www.snaketray.com/product-catalog/aluminum-cable-tray/accessories/); Eaton, [cable tray guide
specification](https://eaton.com/content/dam/eaton/products/support-systems/cable-management/full-cable-tray-specification-document.pdf),
2.02 and 3.02; NFPA 70, 392.60; ANSI/TIA-607;
[`data/tray_joints.toml`](../../../../reference/data/tray_joints.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
