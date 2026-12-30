# Branches, tiers and crossings

A bundle divides anywhere. There is no tee to buy, which is why it is easy to do badly.

## A branch

Divide the bundle *at* a hook, so that both parts start from something that holds them:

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
>>> # A 4 in line splits into two 2 in lines
>>> split = Layout(Floor("Level 1", rect(0, 0, 9000, 5000), ceiling_mm=3300))
>>> split.pathways += [
...     hooks("H-1", 4, ((400, 1500), (4058, 1500))),
...     hooks("H-1 on", 2, ((4058, 1500), (8600, 1500))),
...     hooks("H-2", 2, ((4058, 1500), (4058, 4600))),
... ]
>>> view = look(split, 30, 30)
```

<!-- output: view as branch.svg -->
![A line of 4 in J-hooks that divides into two lines of 2 in hooks](images/branch.svg)

The hooks get smaller after the branch, as a tray gets narrower. That is worth it only when the smaller hooks are really
cheaper to buy *and* the count will never grow back.

## Several systems on one line

A **tree** holds up to four tiers of hooks on one bracket. It keeps data, security and A/V apart on one line of supports.
Every hook has its limit, and the bracket has one for them all. Two runs that line up, one above the other, are checked as
a tree:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.jhooks import check_hooks
>>> office = Layout(Floor("Level 2", rect(0, 0, 5000, 4000), ceiling_mm=3300))
>>> # Three lines on one support, 200 mm apart in height
>>> for n, name in enumerate(("Data", "Security", "A/V")):
...     office.pathways.append(hooks(name, 4, ((500, 2000), (4000, 2000)), 2900 - 200 * n))
>>> cables = {
...     "Data": [CableLine.of("cat6a", 80)],
...     "Security": [CableLine.of("cat6", 60)],
...     "A/V": [CableLine.of("cat6a", 40)],
... }
>>> # Compare the cables in each line with what its hooks hold
>>> for one in check_hooks(office, cables, fastener="angle-bracket"):
...     print(one.name, one.cables, "of", one.holds, [p.kind for p in one.problems])
A/V 40 of 98 []
Data 80 of 98 []
Security 60 of 180 []
>>> tree = look(office, 35, 15)
```

<!-- output: tree as tree.svg -->
![Three tiers of J-hooks on one line of rods](images/tree.svg)

Put the largest and least often changed system at the top, and keep the tier that changes most within reach.

## Crossing

Two hook runs cross one above the other, with a hand's space between the bundles. Put a hook close to the crossing on each
side, so that the upper one doesn't sag onto the lower.

## Watch for

- **One hook for everything** at a branch. It holds both bundles and turns one of them. Use two.
- **Power on the same tree.** It has supports of its own.

---

Sources: [`data/jhooks.toml`](../../../../reference/data/jhooks.md) (trees); [`pathways.jhooks`](../../../../reference/pathways/jhooks.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
