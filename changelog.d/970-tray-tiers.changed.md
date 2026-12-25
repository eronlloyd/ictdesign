Stacked tray is a *tray tier*, never a level: `planning.trays` routes report `tray_tiers`
(was `levels`), `paths_needed` takes `tray_tiers=`, the cap is `MAX_TRAY_TIERS`, hall
templates have `row_tray_tiers` and `backbone_tray_tiers`, and the `tray-levels` convention
and warning are now `tray-tiers`. The fiber scaling post says "switch tier" or "tray tier"
every time.
