`pathways.drops` models the horizontal pathway between the ceiling and the outlets, held in
`layout.pathway_items`: a `Drop` (in a wall, a conduit stub, surface raceway, a pole or from the
ceiling) with its length to the lowest outlet, a `Sleeve` through a wall or the floor (sleeve,
slot, core or poke-through, marked fire-rated where firestop goes), `SurfaceRaceway` and a
`PullBox` on a conduit pathway. Each carries the cables of the outlets it names, so `check`
works its fill from the model and flags sleeves, raceway and conduit drops past their fill, J-hook
pathways spaced past the most an open pathway's supports may be, and conduit longer or with more
bends than allowed between pull points (`pull_sections`), with limits in the new
`data/drops.toml` (ANSI/TIA-569 as specifications reproduce it, needs validation). The
horizontal pathway schedule comes as a table and CSV, and `floor_plan` draws the elements
(`pathway_items=True`) (#571, step 6).
