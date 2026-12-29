# Walls, floors and bonding

Hooks stop at a wall. Only the cables go through, so the opening is sized for them.

## Through a rated wall

```pycon
>>> from ictdesign.ifc.model import ifc_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.spaces.floor import Floor, Keepout, Layout, Pathway, rect
>>> # A line of J-hooks by size: 1, 2 or 4 in
>>> def hooks(name, size_in, points, z=2700):
...     return Pathway(name, points, size_in * 25.4, z, product=f"generic:jhook-{size_in}")
>>> # A 3D view, without the room itself or labels
>>> def look(layout, azimuth_deg=40, elevation_deg=20):
...     model = ifc_model(layout, detail="fine")
...     model.spaces = []
...     return model_view(model, azimuth_deg=azimuth_deg, elevation_deg=elevation_deg, labels=False)
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.detail import pathway_plan
>>> from ictdesign.pathways.drops import Sleeve
>>> from ictdesign.pathways.firestop import RatedBarrier, penetrations
>>> from ictdesign.pathways.review import mark, route
>>> level = Layout(Floor("Level 2", rect(0, 0, 12000, 4000), ceiling_mm=3600))
>>> level.pathways.append(hooks("H-1", 4, ((500, 2000), (11500, 2000))))
>>> # Hooks through a wall with a 2-hour fire rating, and no sleeve yet
>>> level.barriers.append(RatedBarrier("Corridor wall", ((7000, 0), (7000, 4000)), rating_h=2))
>>> issues = route(level, "H-1").review()
>>> for issue in issues:
...     print(issue.problem.message)
H-1 crosses the 2 h Corridor wall at (7000, 2000) with no sleeve or opening there.
>>> # Draw the plan, with each finding marked on it
>>> before = mark(pathway_plan(level), issues)
```

<!-- output: before as wall-before.svg -->
![A line of J-hooks crossing a two hour wall with no sleeve, marked where it crosses](images/wall-before.svg)

Size the sleeves for the bundle as conduits are sized, and add one that stays empty:

```pycon
>>> from ictdesign.pathways.transitions import conduits_for
>>> # How the cables split over 3 in sleeves
>>> [sum(line.count for line in held) for held in conduits_for([CableLine.of("cat6a", 60)], "emt-78")]
[30, 30]
>>> # Add a rated sleeve where they cross, and the finding goes away
>>> level.pathway_items.append(Sleeve("S-1", 7000, 2000, diameter_mm=78, rated=True))
>>> route(level, "H-1").review()
[]
>>> # The schedule of openings: what goes through each one, and the rating it needs
>>> for p in penetrations(level):
...     print(f"{p.tag}: {p.penetrant}, {p.category}, F {p.f_rating_h:g} h, in {p.sleeve}")
FS-1: cables, W-L-3xxx, F 2 h, in S-1
```

In a category, `W-L` is a framed wall and the 3000s are cables with no pipe around them. A **re-enterable** sleeve, with a
seal that opens and closes by itself, pays for itself in an office where cables change every month.

[Penetrations and firestop](../tray/penetrations.md) has the ratings, and what a listed system limits.

The sleeves may be firestop devices instead: [compare the two](../tray/penetrations.md#stop-short-and-use-sleeves).

## Floors

Cables go through a floor in a sleeve that stands a few inches above it, and are held by a grip or tied to a rack on both
sides. See [risers](elevations.md#up-a-wall).

## A wall with no rating

A bushed sleeve keeps the bundle off the edge of the board or the stud. Seal it where the wall is built to stop sound.

## Bonding

There is nothing to bond along a line of hooks: they are separate pieces that touch nothing. What does need it:

- A **metal sleeve** or a conduit where the hooks end.
- The **shields** of shielded cable, at the panel.
- The **strut or the racking** that the hooks hang from, as the building's own steel.

## Watch for

- **The last hook too far from the wall.** The bundle hangs on the edge of the sleeve. Keep it within a foot or so.
- **Air spaces.** Hooks and ties above a ceiling used for return air are listed for it, as the cable is.
- **Old cables** left in the sleeve. Take them out before counting the room that is left.

---

Sources: NFPA 70, 300.21, 300.22 and Article 800; UL's system categories; ANSI/TIA-607 (bonding); [`pathways.firestop`](../../../../reference/pathways/firestop.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
