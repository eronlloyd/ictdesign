[`pathways.arrays.conduit_array`](https://docs.ictdesign.dev/reference/pathways/arrays/) copies a conduit into columns and rows that turn together, with
concentric bends or one bend radius for all of them. `Pathway.corner_radii_mm` gives each turn of a pathway a
radius of its own, and `pathway_plan(layout, share=True)` draws the trapezes that pathways share (#1083).
