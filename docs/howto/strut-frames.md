---
index: 431
group: "Pathways"
summary: "a strut arm on a wall with what its bolts hold, a brace for a heavier one, stands on the floor and on top of cabinets, a hung display, and each of them in plan, from the side, in 3D and in IFC."
---

# Build brackets, stands and frames of strut

Not everything overhead can hang on a pair of rods. Against a wall there is an arm; where nothing may be
fixed to the ceiling there is a stand on the floor, or a frame on top of a cabinet. All are made of
[the same channel and nuts as a trapeze](pathway-assemblies.md), and the library checks them the same way.

!!! note "For trays, look at the makers' arms first"

    A bracket bought for a tray has its maker's rating, and
    [`pathways.tray_supports`](../reference/pathways/tray_supports.md) picks one by the tray's width:
    see [hold trays from a wall or one rod](tray-supports.md). Build your own for what isn't a tray, or
    where no bought one fits.

## An arm on a wall

A [`Bracket`](../reference/supports/brackets.md) is an arm of channel with a plate at its end. A load on it
is a `Load` on `arm`, measured from the wall:

```pycon
>>> from ictdesign.supports.brackets import Bracket, analyze_bracket
>>> from ictdesign.supports.checks import Load
>>> # A 600 mm arm with a 450 mm tray that weighs 60 kg here
>>> arm = Bracket("B1", arm_mm=600, z_mm=2700)
>>> result = analyze_bracket(arm, [Load("arm", 60, 80, 530, "Tray")])
>>> result.problems
()
>>> # What each bolt in the wall has to hold
>>> for f in result.fixings:
...     print(f"{f.name}: {f.down_kg} kg down, {f.pull_kg} kg out")
top bolt: 30.8 kg down, 209.0 kg out
bottom bolt: 30.8 kg down, 0.0 kg out
```

The pull on the top bolt is over three times the weight on the arm, because the arm is long and the plate is
short. That number, more than the weight, decides the anchor. The library has no rating for anchors in a wall:
give these to the structural engineer.

Put 250 kg on a 900 mm arm and it is over:

```pycon
>>> heavy = [Load("arm", 250, 80, 830, "Tray")]
>>> for problem in analyze_bracket(Bracket("B2", 900, 2700), heavy).problems:
...     print(problem)
error (bending): B2: its arm's bending reaches 1126.7 N·m, over the 459.0 N·m rating.
warning (sag): B2: its arm sags 13.9 mm, over the 7.5 mm limit of span/240.
```

A brace back to the wall takes the bending out of it. `brace_mm` is how far out it meets the arm:

```pycon
>>> from ictdesign.supports.frame_views import elevation
>>> braced = Bracket("B2", 900, 2700, brace_mm=700)
>>> result = analyze_bracket(braced, heavy)
>>> result.problems
()
>>> # From the side, with the tray's box and what the wall has to hold
>>> d = elevation(braced, result, carried={"Tray": (80, 2700, 830, 2800)}, text_mm=32)
```

<!-- output: d as strut-bracket.svg -->
![A strut arm on a wall from the side with a tray on it and a brace at 45 degrees under it; the arm pulls 164 kg out of the wall and the brace pushes in](images/strut-bracket.svg)

## A stand on the floor

`stand` puts a strut under each tier between two posts, as `trapeze` does between two rods. A post's channel
carries less the taller it is, and far less when its top can sway:

```pycon
>>> from ictdesign.supports.checks import analyze
>>> from ictdesign.supports.frames import Tier, stand
>>> # Two 600 mm trays, one over the other, 120 kg each on this stand
>>> tiers = (Tier(2400, 600), Tier(2000, 600))
>>> loads = [Load("tier-1", 120, 127, 727), Load("tier-2", 120, 127, 727)]
>>> print(analyze(stand("S1", tiers), loads).problems[0].message)
post-1: Strut channel, 1-5/8 x 1-5/8 in, 12 gauge: no rating as a post past 3658 mm. Its top can sway, so its 2400 mm count twice: hold the top sideways.
```

`braced=True` says that something holds the top sideways: a wall, or trays fixed to one. Then it holds, and
`feet` is what each post puts on the floor:

```pycon
>>> s1 = stand("S1", tiers, braced=True)
>>> result = analyze(s1, loads)
>>> result.problems
()
>>> [(foot.name, foot.stands_on, foot.load_kg) for foot in result.feet]
[('post-1', 'floor', 129.2), ('post-2', 'floor', 129.2)]
>>> # From the end of the trays, with the load under each post
>>> trays = {"Tray 1": (-300, 2400, 300, 2500), "Tray 2": (-300, 2000, 300, 2100)}
>>> d = elevation(s1, result, carried=trays)
```

<!-- output: d as strut-stand.svg -->
![A strut stand from the end of two trays: two posts with a strut under each tray and 129 kg under each post](images/strut-stand.svg)

Posts need that space on the floor, and a row of them carries a whole pod better as
[racking of steel tube](pod-racking.md).

## A frame on top of a cabinet

The same frame stands on a cabinet, with a pair of posts near its front and another near its back. Short posts
need nothing to hold their tops:

```pycon
>>> # On a cabinet 2,200 mm tall, a 450 mm tray at 2,600 mm
>>> top = stand("R1", (Tier(2600, 450),), 2200, bars_mm=(-400, 400), stands_on="cabinet")
>>> result = analyze(top, [Load("tier-1-1", 40, 127, 577), Load("tier-1-2", 40, 127, 577)])
>>> result.problems
()
>>> # What the cabinet's top has to carry at each corner
>>> {foot.load_kg for foot in result.feet}
{22.1}
```

Ask the cabinet's maker whether its top is rated for that.

## Hang a display

[`planning.floor.hang`](../reference/planning/floor/hang.md) finds a clear place for
[cameras, access points and lights](hall-devices.md). `display_body` gives it a display, by its picture's size
and the weight on its maker's sheet:

```pycon
>>> from ictdesign.av.display import Image
>>> from ictdesign.planning.floor.hang import Overhead, check_drops, display_body, drop
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> # A control room, and a 55 in display that weighs 25 kg with its mount
>>> room = Layout(Floor("Control room", rect(0, 0, 8000, 6000), ceiling_mm=3600))
>>> screen = display_body("Status 1", Image.from_diagonal(diagonal_in=55), 25)
>>> # Its bottom at 2,200 mm
>>> spot = Overhead(room).place(screen, (4000, 1000), 2200)
>>> check_drops([("Status 1", screen, spot)])
[]
>>> hung = drop("Status 1", screen, spot)
>>> print(len(hung.hangers), "rods under", hung.members[0].name, hung.members[0].length_mm, "mm long")
2 rods under tier-1 1501.6 mm long
```

Many makers and codes ask for more in reserve over people's heads than the rods' own rating has: check the
mount, the display's fixing points and the anchors with them.

## See any of them in 3D, and in IFC

`frame_model` puts frames and brackets in a model of their own, each an assembly of its pieces with their true
sections. `model_view` draws it:

```pycon
>>> from ictdesign.ifc.frames import frame_model
>>> from ictdesign.ifc.view import model_view
>>> from ictdesign.parts.assembly import Placement
>>> # The stand, the frame for a cabinet's top and the bracket side by side
>>> model = frame_model(
...     [(s1, Placement(0, 0)), (top, Placement(1500, 0, -1200)), (braced, Placement(2500, 0, -900))]
... )
>>> d = model_view(model, title="Strut frames")
```

<!-- output: d as strut-frames.svg -->
![Three strut frames in 3D: a stand with two tiers, a low frame on four posts, and a braced wall arm](images/strut-frames.svg)

`ifc.write.model_to_ifc` writes it, and `frame_elements` gives the same elements to add to a layout's model:

```pycon
>>> from ictdesign.ifc.write import model_to_ifc
>>> model_to_ifc(model).write("frames.ifc")
```

A frame counts like any assembly too, with its channel by length:

```pycon
>>> from ictdesign.parts.assembly import Occurrence, bom
>>> for qty, unit, _, name, _ in bom([Occurrence("support:S1", s1)]):
...     print(qty, unit, name)
6.508 m Strut channel, 1-5/8 x 1-5/8 in, 12 gauge, slotted
2 each Post base for strut channel
8 each Channel nut, 1/2 in
8 each Hex bolt, 1/2 in
```

## What isn't checked

Earthquakes and any other push from the side, the anchors in a wall or floor, the plates, and what stands under
a frame. `result.unchecked` has the list. The ratings are in [`data/strut.toml`](../reference/data/strut.md)
with their sources and need validation; only one channel has a rating as a post so far.
