# Supports and fasteners

A tray hangs from a trapeze every few feet. A hook *is* the support, so everything depends on its fastener and on what the
fastener holds.

## What to hang it from

The clip is often weaker than the hook. Choose it for the structure you have, then check its rating:

```pycon
>>> from ictdesign.pathways.jhooks import fasteners
>>> # One maker's fasteners, by the structure they fix to
>>> for one in fasteners():
...     if one.maker == "nvent":
...         print(f"{one.structure}: {one.name.lower()}, {one.load_kg:.1f} kg")
beam flange: beam clamp with a set screw, 27.2 kg
beam flange: hammer-on flange clip, 27.2 kg
purlin: purlin clip, 27.2 kg
threaded rod or wire: clip for a threaded rod or wire, 6.8 kg
wall, slab or wood: angle bracket, screwed or pinned, 27.2 kg
strut: clip for strut channel, 27.2 kg
floor pedestal: clamp for a raised floor's pedestal, 6.8 kg
ceiling grid: clip for a ceiling grid's tee, 27.2 kg
```

Those are one maker's figures. A ceiling grid's own wires don't count as support: a hook on the grid needs a wire that
carries nothing else.

## Strength

The hook, the fastener and the structure make a chain. Check the weakest one. Here is the same run on two fasteners, with
90 cables:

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
>>> from ictdesign.pathways.jhooks import check_hooks
>>> run = Layout(Floor("Level 1", rect(0, 0, 9000, 3000), ceiling_mm=3300))
>>> # One line of 90 cables, checked with two fasteners
>>> run.pathways.append(hooks("H-1", 4, ((400, 1500), (8600, 1500))))
>>> cables = {"H-1": [CableLine.of("cat6a", 90)]}
>>> for fastener in ("beam-clamp", "rod-clip"):
...     (one,) = check_hooks(run, cables, fastener=fastener, maker="nvent")
...     print(fastener, [problem.message for problem in one.problems])
beam-clamp []
rod-clip ['H-1: the clip for a threaded rod or wire is made for hooks up to 2 in, not 4 in.']
```

## Watch for

- **Shot-in pins and drop-in anchors** need a sound slab, and a scan where it is post-tensioned.
- **Purlins and trusses** have places where nothing may hang. Ask the structural engineer.
- **Rods shared with other trades.** Theirs was sized for a pipe.
- **Seismic areas** ask for more than a hook that can swing.

---

Sources: nVent, *CADDY* catalog (F1185B-NAEN); [`data/jhooks.toml`](../../../../reference/data/jhooks.md); NFPA 70, 300.11.

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
