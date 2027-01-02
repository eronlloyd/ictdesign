Layers of your own (#1466): `draw.layers.LayerTable`, in code or in a TOML file, renames, merges and
reorders layers, and sets each one's label, color, and whether it starts hidden, locked or left out
of print. `SheetSet(layers=...)` uses it on every page, and `LayerTable.apply` on one drawing.
`draw.graphics.read_graphic` takes a `layer`, so static graphics can be grouped, such as on
`static/photos` and `static/details`.
