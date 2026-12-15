`pathways.firestop` finds where the horizontal pathway passes through fire-rated barriers: a
`RatedBarrier` (a wall along a line of the plan or a floor over an area, in `layout.barriers`,
with its hourly rating and construction) and `penetrations`, each pathway crossing a rated wall
and each sleeve, slot, core or poke-through on a rated barrier, with the UL through-penetration
firestop system category it needs (such as `W-L-3xxx`) from the new `data/firestop.toml` (UL's
numbering, needs validation) and the least F rating. `check` flags a pathway crossing a rated wall
with no opening, a sleeve in a rated barrier that isn't marked rated, and a rated sleeve on no
rated barrier. The firestop schedule comes as a table and CSV, and `floor_plan` draws rated
barriers with their ratings and each penetration (`barriers=True`) (#571, step 7).
