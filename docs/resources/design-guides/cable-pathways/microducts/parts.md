# Every tube and fitting

## Tube cables for indoors

Each number is a path. Label both ends of a tube cable with its name, and the tubes keep their numbers or colors from end to
end:

```pycon
>>> from ictdesign.pathways.blown_fiber_views import sections
>>> from ictdesign.pathways.microducts import Product
>>> # "md" is a single tube, and "fp" a cable of several
>>> def riser(ways):
...     return Product.make("md" if ways == 1 else "fp", ways, microduct="8.5-6", jacket="riser")
>>> view = sections([riser(ways) for ways in (1, 2, 3, 4, 7, 12, 19, 24)])
```

<!-- output: view as tube-cables.svg -->
![One microduct, and tube cables of 2, 3, 4, 7, 12, 19 and 24, cut across at one scale](images/tube-cables.svg)

The jacket isn't round. It is drawn tight over the tubes, so the shape shows how many there are: two make an oval, three a
rounded triangle, four a square. Seven and nineteen come nearest to a circle: one in the middle, six around it, twelve around
those. That is why a 7-way is only a little larger than a 4-way. A clamp, a sleeve or a firestop has to fit the shape, not
only the size.

## Which jacket

| Jacket | Where | Watch for |
| --- | --- | --- |
| **HDPE** | Outdoors: in a trench, a duct or on poles | It burns. It stops at the entrance |
| **Riser** | Between floors, and in ordinary spaces | Not above a ceiling that carries air |
| **Plenum** | Anywhere inside, and the only one where air moves | Costs the most |
| **Low-smoke, zero-halogen** | Ordinary spaces, where the owner or the country asks for it | Not a riser or a plenum jacket |
| **Armored** | Outdoors, where rodents or rocks are a danger | Its metal has to be bonded |

The jacket is a matter of fire code: NEC Article 770 lists which goes where, and the authority having jurisdiction has
the last word. The same 7-way in each:

```pycon
>>> from ictdesign.pathways.microducts import JACKETS
>>> from ictdesign.precision import fmt
>>> # The same 7-way cable in each jacket
>>> for jacket, name in JACKETS.items():
...     tube = Product.make("fp", 7, microduct="8.5-6", jacket=jacket)
...     kg = tube.weight_kg_per_m
...     print(f"{name}: {fmt(tube.size_mm[0], 'mm')} across, {kg:.2f} kg/m")
HDPE: 28.7 mm across, 0.31 kg/m
Riser: 28.7 mm across, 0.37 kg/m
Plenum: 26.9 mm across, 0.34 kg/m
Low-smoke, zero-halogen: 28.7 mm across, 0.36 kg/m
Armored: 33.3 mm across, 0.47 kg/m
```

## Sizes for outdoors

Larger tubes take larger cables, and are made for the trench between buildings:

```pycon
>>> # The same cable made of larger and larger tubes
>>> outside = [Product.make("fp", 7, microduct=size) for size in ("5-3.5", "8.5-6", "12.7-10", "18-14")]
>>> view = sections(outside)
```

<!-- output: view as outdoor.svg -->
![Four 7-way tube cables for outdoors, from 5/3.5 mm to 18/14 mm tubes, cut across at one scale](images/outdoor.svg)

They also come flat, for a narrow trench: see [`pathways.microtrench`](../../../../reference/pathways/microtrench.md).

## Fittings

| Part | What it does | Where |
| --- | --- | --- |
| **Straight coupler** | Joins two tubes of one size | Where tube cables meet, indoors |
| **Gas block** | Joins them, and seals around the cable | At the building entrance, always |
| **End cap** | Closes an empty tube | Both ends of every spare |
| **Transition coupler** | Joins two sizes | Avoid it. The cable's tip can catch |
| **Duct seal** | Closes a microduct round the cable in it | Both ends of every cable |
| **Distribution box** | Holds many couplers in one place, on a wall | Where tube cables branch |
| **Enclosure connector** | Takes a tube cable into a box | Each way in and out |
| **Bulkhead connector** | Takes one microduct through a panel | Where the tubes end in a panel |
| **Wall plate and top brackets** | Hold microducts in rows of 8 | Where they end on a wall |
| **Drop-out or breakout** | Lets a few tubes leave the jacket | At a branch |

The library counts all but the last. [`blown_fiber.bom`](../../../../reference/pathways/blown_fiber.md) has the couplers,
gas blocks and caps, and `blown_fiber.hardware` the rest, once you say which places are boxes, panels or brackets. The
maker we read lists this hardware for 8.5 mm tubes only, and a line for another size says so.

---

Sources: Dura-Line, *FuturePath* data sheet DL.FP-10.22 and *Enterprise* brochure (7.2023); NFPA 70, Article 770;
[`data/microducts.toml`](../../../../reference/data/microducts.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
