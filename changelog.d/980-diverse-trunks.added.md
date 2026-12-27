`planning.floor.diverse_paths`: check that the trunks of a hall's MDAs run apart. It names the trays, in
any tray tier, and the main corridors that two MDAs' trunks share, how far apart the MDAs stand, and
the pods that losing one tray or one fitting takes off both. Diverse paths are preferred, so these are
warnings, or errors with `problems(required=True)` where the hall's availability requirement asks for
them; `add_shared_trays` colors them on a plan.
`ictutils hall-plan` and the `hall_plan` tool say it of the best layout, and a rule file can limit or rank
the shared length with the measure `shared_tray_m`. `routing.diverse.shared` names the shared risks of
two groups of routes already chosen. A how-to guide,
[Check that two MDAs' trunks run apart](https://docs.ictdesign.dev/howto/diverse-trunks/), goes with
it (#980).
