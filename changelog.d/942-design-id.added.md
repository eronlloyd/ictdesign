`provenance.stamped` writes the design's id in a CSV schedule or label file (a last column, `Design`),
in NetBox objects (the custom field `design_id`) and in a drawing's SVG or PDF metadata, and
`provenance.designs_of` reads it back, so you can tell whether two outputs came from the same design.
A sheet set with a `stamp` now carries it in its files' metadata too (#942).
