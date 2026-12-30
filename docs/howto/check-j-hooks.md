---
index: 161
group: "Pathways"
summary: "how many cables a J-hook holds and what it and its fastener are rated for, by maker, checked together at the distance between hooks, for one hook, a stack of them, and every J-hook run in a layout; and the same for loops, U-hooks, slings and bridle rings."
---

# Check J-hooks for count and load

A J-hook has a cable count in its maker's table, and a load rating in another. A run can meet the first and
fail the second, and the clip that holds the hook up is often weaker than the hook itself.
[`pathways.jhooks`](../reference/pathways/jhooks.md) checks all three at the distance between hooks that
you build.

## Check one hook

Here are 300 Cat 5e cables, the count Eaton lists for its 4 in hook, on hooks 5 ft apart:

```pycon
>>> from ictdesign.cabling.cables import CableLine
>>> from ictdesign.pathways.jhooks import check_hook
>>> # 300 cables in 4 in hooks, 1.524 m (5 ft) apart
>>> cables = [CableLine.of("cat5e", 300)]
>>> found = check_hook(4, cables, spacing_m=1.524, maker="eaton")
>>> print(found.cables, "of", found.holds, "cables,", found.cable_kg, "of", found.hook_kg, "kg")
300 of 300 cables, 14.97 of 13.61 kg
>>> for problem in found.problems:
...     print(problem.kind)
hook-load
fastener-load
```

The count is met and the load is not. At 4 ft, the library's usual distance, each hook carries less cable:

```pycon
>>> check_hook(4, cables, maker="eaton").problems
()
```

## Leave the maker open

Makers disagree on how many cables the same size holds. With no `maker`, every check takes the lowest figure
on file, so the design holds whichever hook is bought:

```pycon
>>> from ictdesign.pathways.jhooks import hook_count, makers
>>> # How many cables each maker allows, and the lowest of them
>>> for maker in (*makers(), ""):
...     counts = [hook_count(2, cable, maker) for cable in ("cat5e", "cat6", "cat6a")]
...     print(f"{maker or 'lowest':<9}{counts}")
nvent    [90, 60, 35]
panduit  [55, 46, 30]
eaton    [80, 50, 25]
lowest   [55, 46, 25]
```

`holds` gives the count for a mix of cables. An owner's standard may set a fill limit instead, such as 25 %:

```pycon
>>> from ictdesign.pathways.jhooks import holds
>>> # A mix of cables, at the usual fill and at 25 %
>>> mix = [CableLine.of("cat6", 30), CableLine.of("cat6a", 10)]
>>> holds(2, mix), holds(2, mix, fill_pct=25)
(38, 16)
```

A cable that no maker lists may fill 40 % of the hook's round cross section.

## Choose the fastener by what it holds to

`fasteners` has the clips and clamps for a beam flange, purlin, threaded rod or wire, wall or slab, strut, floor
pedestal and ceiling grid. One maker's catalog rates its pedestal clamp at 60 lb with a hook on it and 15 lb
on its own, so the library uses the lower until the maker explains it:

```pycon
>>> # The fastener can be the weak part
>>> full = [CableLine.of("cat6a", 98)]
>>> for problem in check_hook(4, full, fastener="pedestal-clamp").problems:
...     print(problem)
error (fastener-load): J-hook: 7.1 kg of cable on its clamp for a raised floor's pedestal, over the 6.8 kg rating: bring the hooks closer or use another fastener.
>>> for problem in check_hook(4, [], fastener="rod-clip").problems:
...     print(problem)
warning (hook-fastener): J-hook: the clip for a threaded rod or wire is made for hooks up to 2 in, not 4 in.
```

## Stack hooks in a tree

A **tree** is two to four tiers of hooks on one bracket, on one side or both. It keeps data, security and A/V
cables apart on one line of supports. Each hook has its own limit, and the whole tree has another that
depends on how it is fastened. List the tiers from the top, with the hooks on each:

```pycon
>>> from ictdesign.pathways.jhooks import check_tree
>>> # Four levels of hooks on one support
>>> data, security = [CableLine.of("cat6a", 140)], [CableLine.of("cat6", 100)]
>>> tiers = [[(4, data), (4, data)]] * 3 + [[(4, security), (4, security)]]
>>> for tree in ("ceiling-3/8", "ceiling-3/16"):
...     found = check_tree(tree, tiers, spacing_m=1.524, maker="nvent")
...     print(tree, found.cable_kg, "of", found.tree_kg, "kg", [p.kind for p in found.problems])
ceiling-3/8 88.0 of 217.76 kg []
ceiling-3/16 88.0 of 81.65 kg ['tree-load']
```

## Use loops, U-hooks, slings and rings

`open_supports` lists the other supports for open cable, each with its maker's counts and load:

```pycon
>>> from ictdesign.pathways.jhooks import open_supports
>>> # Every open support, with its Cat 6A count and load
>>> for one in open_supports().values():
...     load = f"{one.load_kg:.1f} kg" if one.load_kg else "no load published"
...     print(f"{one.slug:<19}{dict(one.counts).get('cat6a', '-'):>4} Cat 6A, {load}")
u-hook-8            215 Cat 6A, no load published
u-hook-12           325 Cat 6A, no load published
double-jhook-7       30 Cat 6A, no load published
sling-6x4           210 Cat 6A, 45.4 kg
sling-6x4-pedestal  210 Cat 6A, 22.7 kg
loop-2                - Cat 6A, 11.3 kg
loop-2-1-2            - Cat 6A, 11.3 kg
loop-5                - Cat 6A, 34.0 kg
bridle-ring-1-1-4     - Cat 6A, 6.8 kg
bridle-ring-2         - Cat 6A, 6.8 kg
```

`check_open` checks one the same way as a hook. No load is published for the U-hooks and the double J-hook,
and the check says so with a warning:

```pycon
>>> from ictdesign.pathways.jhooks import check_open
>>> # The cables fit, but the maker publishes no load
>>> found = check_open("u-hook-8", [CableLine.of("cat6a", 200)])
>>> print(found.cables, "of", found.holds)
200 of 215
>>> print(found.problems[0])
warning (load-unknown): U-hook, 8 in: its maker publishes no load rating, and it carries 14.5 kg: ask for one.
```

The loops are listed for Cat 5 cables only, and the bridle rings for none. Cables that aren't listed may fill
40 % of the loop or ring. Each support is also a product, such as `generic:u-hook-8`, for a pathway or a J-hook run.

## Check every run in a layout

`check_hooks` takes a layout and the cables in each J-hook pathway. It uses the hooks as they are laid out, and
reports the most loaded one of each. Hooks that line up, one above another, share a bracket:

```pycon
>>> from ictdesign.pathways.jhooks import check_hooks
>>> from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
>>> # Two lines of hooks at two heights
>>> office = Layout(Floor("Level 2", rect(0, 0, 20000, 6000), ceiling_mm=3500))
>>> for name, elevation_mm in (("Data", 2900), ("Security", 2700)):
...     office.pathways.append(
...         Pathway(
...             name,
...             ((1000, 3000), (19000, 3000)),
...             product="generic:jhook-4",
...             elevation_mm=elevation_mm,
...         )
...     )
>>> load = {"Data": [CableLine.of("cat6a", 98)], "Security": [CableLine.of("cat6", 120)]}
>>> # Check both lines at once
>>> for hook in check_hooks(office, load, fastener="rod-clip", maker="eaton"):
...     print(hook.name, hook.cables, "of", hook.holds, [p.message for p in hook.problems])
Data 98 of 98 ['Data with Security: 12.6 kg of cable on one clip for a threaded rod or wire, over the 11.3 kg rating: bring the hooks closer or use another fastener.']
Security 120 of 185 ['Security with Data: 12.6 kg of cable on one clip for a threaded rod or wire, over the 11.3 kg rating: bring the hooks closer or use another fastener.']
```

The router that lays out [horizontal runs over a ceiling](horizontal-pathways.md) uses the same counts and hook loads.
For cables in conduit, see [Hold up conduit](conduit-supports.md).

The figures are in [`data/jhooks.toml`](../reference/data/jhooks.md), each with its maker's document and page.
They need validation against the product you buy.
