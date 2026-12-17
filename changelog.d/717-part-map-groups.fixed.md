A part drawn as a group with a `Meta` id now keeps its id when a sheet set folds its plan
into a view, so `SheetSet.part_map` and the map embedded in `SheetSet.pdf` list it; before,
only single shapes were found.
