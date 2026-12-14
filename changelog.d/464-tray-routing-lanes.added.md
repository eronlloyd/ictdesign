Cable routing through tray pathways, phase 2a (#464): lanes. `route_cables(lanes=...)` divides a
pathway's trays into `Lane`s (a name, a width or the width left, and the cable types that go in
it); each cable takes the lane it names, else its type's lane, else the one general lane, and
every lane's fill is worked out and checked on its own (`Stretch.lanes`, `LaneFill`).
`fill_plan` shades trays lane by lane, with dividers and lane names.
