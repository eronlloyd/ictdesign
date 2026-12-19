`planning.trays.tray_capacity()` takes `backbone_paths` and `row_paths`, the parallel paths a
route is split over, and sizes each path on its own (`RouteLoad.paths`), so a plan reads as so
many paths of so many tray levels; and `trunk_pairs`, which pools the MDA trunks between one
pair of patch fields (or a few) instead of one set per network-rack and spine-rack pair.
