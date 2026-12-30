# Weight limits, and how trays fail

Trays rarely fall on the day they are filled. They bend a little, the cables settle into the bend, and the next ones go
in on top. OSHA has warned of trays that broke, or pulled their supports down, after years of added cables.

![Four ways a tray gives way, in section or from the side: the sides spread, a rail buckles sideways, the bottom sags between the rails, and the run sags between supports](images/tray-failures.svg)

## Why the sides matter

The side rails *are* the beam. Under load the top edge of each is squeezed and the bottom edge is stretched. Three
things take their strength away:

1. **The sides spread.** Cables piled high push outward. A solid or basket tray with no stiff top edge opens like a book,
   and as it opens it gets shallower and weaker. Deep, light trays do it first.
2. **A rail buckles.** The squeezed top edge kicks sideways, all at once. Long spans, tall rails and thin metal make it
   likelier. A dent or a notch starts it.
3. **The bottom sags.** Heavy cables bend the rungs or wires between the rails and pull the rails in at the top.

What prevents them:

- **Never cut or notch a rail**, and never drill it away from the maker's holes. A cable leaves over the side or between
  rungs, not through the rail.
- **Fill below the top of the sides.** Cables heaped above them push on nothing.
- **Fix the tray to each support** with clamps, so both rails stay upright. A cover, clamped down, also ties the tops
  together, though its maker may not count on it.
- **Reinforce a cut basket.** Each turn made on site has lost the wires that carried it. Splice it, and support both sides.
- **Splice both rails**, with every bolt.
- **Support it within 2 ft** (0.6 m) of a fitting. A fitting has no strength of its own between spans.

## How the rating works

A rating is a load per length **at a span**. It is found on a single span, and then divided by 1.5 for safety. At a
longer span it falls with the *square* of the length, so a third more span costs almost half of the load:

```pycon
>>> from ictdesign.pathways.tray import LOAD_CLASSES, rating_at_span
>>> # The same tray carries less on a longer span
>>> ladder = LOAD_CLASSES["12B"]
>>> for span_m in (3.66, 4.9, 6.1):
...     kg = rating_at_span(ladder.load_kg_per_m, ladder.span_m, span_m)
...     print(f"{span_m} m: {kg:.0f} kg/m")
3.66 m: 111 kg/m
4.9 m: 62 kg/m
6.1 m: 40 kg/m
```

## A load in one place

A splice case, a drop of conduit or an installer's foot loads one point. In the middle of a span it does as much as
twice its weight spread over the span:

```pycon
>>> # A load in the middle bends a tray like twice that load spread along it
>>> def as_spread(load_kg, span_m):
...     return 2 * load_kg / span_m
>>> print(f"90 kg in the middle of 3.6 m counts as {as_spread(90, 3.6):.0f} kg/m")
90 kg in the middle of 3.6 m counts as 50 kg/m
```

A tray is not a walkway. Say so on the drawing and on the tray.

## How far apart may the trapezes be?

It is the least of three distances: what the tray carries, what one trapeze carries, and the usual span. The same 40 kg/m
on each type:

```pycon
>>> from ictdesign.pathways.trapezes import trapeze_spacing
>>> # The farthest apart trapezes may stand, and the part that sets it
>>> for kind in ("ladder", "ventilated", "solid", "basket"):
...     s = trapeze_spacing(f"generic:{kind}-12x4", 40)
...     print(f"{kind}: {s.max_mm / 1000:.2f} m, set by {s.governs}")
ladder: 3.66 m, set by the tray's usual support span
ventilated: 3.66 m, set by the tray's usual support span
solid: 3.66 m, set by the tray's usual support span
basket: 1.52 m, set by the tray's usual support span
```

As the load grows, something else takes over. This is a 24 in ladder of class 12C:

```pycon
>>> from ictdesign.pathways.tray import LoadInput
>>> # A heavier load brings them closer together
>>> strong = LoadInput(load_class="12C")
>>> for kg_per_m in (30, 80, 110, 148):
...     s = trapeze_spacing("generic:ladder-24x4", kg_per_m, rating=strong)
...     print(f"{kg_per_m} kg/m: {s.max_mm / 1000:.2f} m, set by {s.governs}")
30 kg/m: 3.66 m, set by the tray's usual support span
80 kg/m: 2.96 m, set by the anchors
110 kg/m: 2.15 m, set by the anchors
148 kg/m: 1.60 m, set by the anchors
```

The hanger next to the end of a run takes up to a quarter more than its share, because the tray runs on over it, and the
distances allow for that. A heavier ladder would not help there. More trapezes, or two anchors in place of one, would.

## Trapezes made to suit

A trapeze can have a strut for each tier, rods in the middle for a wide tray, double strut, or strut of fiberglass where it
must not conduct or corrode. Name what you want and check it the same way:

```pycon
>>> from ictdesign.pathways.trapezes import TrapezeParts
>>> # The same tray on steel strut, and on fiberglass
>>> plain = trapeze_spacing("generic:ladder-24x4", 40)
>>> fiberglass = trapeze_spacing(
...     "generic:ladder-24x4", 40, made_of=TrapezeParts(profile="41x41-frp-vinylester")
... )
>>> for name, s in (("Steel strut", plain), ("Fiberglass strut", fiberglass)):
...     print(f"{name}: {s.max_mm / 1000:.2f} m, set by {s.governs}")
Steel strut: 3.66 m, set by the tray's usual support span
Fiberglass strut: 0.98 m, set by the strut's sag
```

Heat takes strength from fiberglass, and its bolts and rods have ratings of their own. Read the maker's page for the
temperature where it hangs.

## Review the whole route

`route` weighs every run against its rating, and every trapeze against its load. Give it what each pathway will carry
when it is full:

```pycon
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.review import Carried, mark, route
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # A main tray with one branch
>>> room = Layout(Floor("Room", rect(0, 0, 12000, 6000), ceiling_mm=3600))
>>> room.pathways += [
...     Pathway("Main", ((500, 1500), (11500, 1500)), 609.6, product="generic:ladder-24x4"),
...     Pathway("Row", ((6000, 1500), (6000, 5500)), 304.8, product="generic:basket-12x4"),
... ]
>>> # Review it empty first, then with its load in kg/m
>>> tray = route(room, ["Main", "Row"])
>>> tray.review()
[]
>>> issues = tray.review(Carried(kg_per_m={"Main": 100, "Row": 30}))
>>> for issue in issues:
...     print(issue.problem.message)
Main carries 100 kg/m, over the 74 kg/m it is rated for at a 3.66 m span: use a heavier class, or a second tray.
Main, 2: rod-1: the beam clamp holds 153.7 kg, over its 149.7 kg rating.
Main, 2: rod-2: the beam clamp holds 153.7 kg, over its 149.7 kg rating.
>>> # Draw the plan, with each finding marked on it
>>> plan = mark(pathway_plan(room), issues)
```

<!-- output: plan as overloaded.svg -->
![A ladder and a basket in plan, with the overloaded run marked along its length, and the hanger over its rating](images/overloaded.svg)

## Keep it safe after the first day

- **Write the limit on the tray**: the most kg/m, or the height of cable that equals it.
- **Take out dead cable** before adding live ones. Abandoned cable is a main cause of overloaded trays.
- **Add a second tray** before the first is full.
- **Look again** at the anchors, and at any run that has begun to sag or lean.

---

Sources: OSHA, [safety and health information bulletin 01-16-2009](https://obis.osha.gov/dts/shib/shib011609.html); ABB
Thomas & Betts, [metal cable tray technical
information](https://tnb.ca.abb.com/en/pdf-catalogues/cable-tray-systems/tnb-cable-tray/Technical_information.pdf),
pp. A17, A18, A24 and A26; [`pathways.trapezes`](../../../../reference/pathways/trapezes.md). How the sides give way is a
description of ordinary beam behavior and not a maker's test.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
