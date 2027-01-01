`routing.tray_changes` keeps a tray study current: `read_changes` reads closed tickets from a CSV
export (install, decommission, remove, move), `apply` carries them into the study file and reports each
row that doesn't fit, `history` gives the trays' fill on any date, `move_steps` checks a move with the
old and new cables both in place, and `reclaimable` says what pulling decommissioned cables would
gain. A cable in a study file has a `status`. `ictutils tray-study` gains `--changes`, `--through`,
`--column`, `--save` and `--standing` (#969).
