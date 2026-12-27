`supports.racking.analyze_racking` finds out whether a racking would fall sideways under its load. It took
the beams as unable to bend, which overstated what a post can carry: a two-post frame of the usual
tubes falls sideways at about half the load it assumed. It now solves each frame again, leaning under its own load with reduced stiffness, by
the direct analysis method of ANSI/AISC 360 Chapter C. The factors are in
[`data/racking.toml`](https://www.ictdesign.dev/reference/data/racking/) (#1110).
