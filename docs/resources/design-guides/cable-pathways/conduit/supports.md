# Supports, strength and movement

A conduit is strong for its size. What gives way is the clamp, the rod or the thing the rod hangs from.

## What holds it up

The code sets the greatest distance between supports. The clamp or hanger has a load rating of its own, and a large
conduit full of cable can pass it even at the right distance:

```pycon
>>> from ictdesign.pathways.conduit_supports import check_support, supports_for
>>> from ictdesign.cabling.cables import CableLine
>>> # Compare every support made for a full 4 in conduit
>>> full = [CableLine.of("cat6a", 90)]
>>> for slug in supports_for("conduit:rmc-103"):
...     held = check_support("conduit:rmc-103", slug, full)
...     print(f"{slug}: {held.load_kg:.0f} of {held.rated_kg:.0f} kg {[p.kind for p in held.problems]}")
strut-clamp: 62 of 181 kg []
cushion-clamp: 62 of 159 kg []
break-apart-clamp: 62 of 91 kg []
hanger: 62 of 104 kg []
stainless-hanger: 62 of 181 kg []
```

Conduits that run side by side share a trapeze, which
[`pathways.trapezes`](../../../../reference/pathways/trapezes.md) checks with the weight of them all.
[Hold up conduit](../../../../howto/conduit-supports.md) has the clamps, and the loads by size.

A tray's [rated load](../tray/strength.md) has no match here. The pipe isn't rated for a load of cable, because the code's
distance between supports already keeps it well within its strength.

## One trapeze, a strut for each row


The rows don't need trapezes of their own. Each row rests on its own strut, and all the struts hang from one pair of rods:

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.pathways.components import product
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A conduit by its size: 53 is metric size 53, or 2 in
>>> def conduit(name, points, kind="emt-53", z=2700):
...     od_mm = product(f"conduit:{kind}").outer_mm
...     return Pathway(name, points, od_mm, z, product=f"conduit:{kind}")
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=30, elevation_deg=30):
...     model = ifc_model(layout, detail="fine", share=True)
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.pathways.arrays import conduit_array
>>> # Two rows of four conduits on shared trapezes
>>> straight = Layout(Floor("Corridor", rect(0, 0, 3000, 3000), ceiling_mm=3500))
>>> run = conduit("C", ((200, 600), (2800, 600)), "emt-103", z=2600)
>>> straight.pathways += conduit_array(run, columns=4, rows=2, spacing_mm=160, row_spacing_mm=200)
>>> model = ifc_model(straight, detail="fine", share=True)
>>> model.spaces = []
>>> # Look along the run (azimuth 90, elevation 0) to see a section
>>> section = model_view(model, azimuth_deg=90, elevation_deg=0, labels=False)
```

<!-- output: section as array-section.svg -->
![Section through the array: two struts on one pair of rods, each under a row of four conduits](images/array-section.svg)

The rods and what holds them carry every row, so they set how many rows one trapeze can take. Fill each conduit with 90
Cat 6A cables and check it:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.trapezes import check_trapezes
>>> # Add a row at a time, and see which part of the trapeze gives out first
>>> first = conduit("C", ((400, 600), (4200, 600), (6000, 2400), (6000, 5600)), "emt-103", z=2600)
>>> kg_per_m = CableLine.of("cat6a", 90).weight_total_kg_per_m
>>> for rows in (1, 2, 3, 4):
...     tall = Layout(Floor("Corridor", rect(0, 0, 7200, 6000), ceiling_mm=4500))
...     tall.pathways += conduit_array(first, columns=4, rows=rows, spacing_mm=160, row_spacing_mm=200)
...     # Weigh every conduit as if it were full
...     found = check_trapezes(tall, share=True, kg_per_m={w.name: kg_per_m for w in tall.pathways})
...     # The most used strut, rod and beam clamp, whichever trapeze they are on
...     strut = max(c.used_pct for _, r in found for c in r.checks if c.kind != "rod-load")
...     rod = max(c.used_pct for _, r in found for c in r.checks if c.kind == "rod-load")
...     clamp = max(a.load_kg / a.rated_kg for _, r in found for a in r.anchors)
...     print(f"rows {rows}: strut {strut:.0f}%, rods {rod:.0f}%, beam clamps {clamp:.0%}")
rows 1: strut 26%, rods 17%, beam clamps 38%
rows 2: strut 26%, rods 34%, beam clamps 74%
rows 3: strut 26%, rods 50%, beam clamps 111%
rows 4: strut 26%, rods 67%, beam clamps 148%
```

The strut never changes, since each one carries a single row. The beam clamps give out first, at the third row. Hang
the trapezes closer together, use heavier rods and clamps, or split the bank in two.

A bank in the ground or in concrete has no trapezes: spacers hold its rows apart.

## Let it move

PVC grows about five times as much as steel. Indoors it is often ignored; on a roof or a parking structure it pulls joints
apart. An expansion fitting takes up the movement, set open by an amount that depends on the day's temperature:

```pycon
>>> from ictdesign.pathways.conduit_supports import expansion
>>> # PVC grows with heat: 30 m of it between -10 and 40 °C
>>> run = expansion("conduit:pvc40-103", 30, low_c=-10, high_c=40)
>>> print(
...     f"{run.change_mm:.0f} mm in 30 m, {run.fittings} fitting, open {run.opening_mm(install_c=20):.0f} mm at 20 °C"
... )
91 mm in 30 m, 1 fitting, open 36 mm at 20 °C
```

Put an expansion fitting where the building has an expansion joint too, of the kind that also bends.

## Watch for

- **Within 3 ft (0.9 m) of every box**, for EMT: a clamp near each end keeps the connector tight.
- **Two metals.** Aluminum pipe on a steel strut in a damp place needs a cushioned clamp.
- **Someone else's rods.** A trapeze sized for four conduits is soon asked to hold six. Put its limit on the drawing.

---

Sources: NFPA 70, 344.30, 352.30 and 358.30; [`data/conduit_supports.toml`](../../../../reference/data/conduit_supports.md), with the source of each figure; [`pathways.trapezes`](../../../../reference/pathways/trapezes.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
