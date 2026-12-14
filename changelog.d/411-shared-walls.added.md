`spaces.walls`, the plan model of walls and openings that every discipline shares: `walls()`
numbers an outline's walls from 1, each with its compass side; `WallOpening` is a door, window
or other opening by wall number, with its position along the wall, its leaves, hinge end and
swing for drawing a door, and a `tag` that links it to its door schedule entry; and
`shared_run_mm` measures how far two walls run along each other. `av.rooms` uses it, with
`Opening` as its name there (#411, #412).
