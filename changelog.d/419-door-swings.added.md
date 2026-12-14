`spaces.walls` draws door swings: each `Wall` carries its outward `normal`;
`WallOpening.swings` gives each leaf of a single door or a pair in plan, standing open at 90
degrees into or out of the room, as a `Swing` (hinge, closed and open points, the arc's angles
and the `box` of floor it sweeps); `WallOpening.tag_point` is where the door's tag goes; and
`plan_shapes` draws walls with their openings cut out and each leaf and arc on
`spaces/walls` and `spaces/doors` (#419).
