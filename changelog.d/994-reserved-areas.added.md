`planning.floor.areas`: `FloorGrid` names the tiles of a hall's floor (`B2`, `AA14`), with any tile
size, a start that matches the real floor, and tiles split into finer units. A `ReservedArea` keeps
floor free for a parked lift, staging or later growth, by tiles, by an exact corner and size in
millimeters or feet and inches, or near a door (`place_near`). `check_areas` names what each area is in
the way of: cabinets and their working floor, columns, doors, corridors, other areas, walks and the
floor's rating. The search for a hall's layout keeps cabinets off the areas, `ictutils hall-plan` and
the `hall_plan` tool read them from the hall file's `[grid]` and `[[area]]` tables, and floor plans
draw them, with the grid (`add_grid`), on layers of their own. `open_floor.floor_left_m2` adds up all
the open floor. Racking stands no post in an area, and its beams run over it. A how-to guide,
[Reserve areas of a hall's floor](https://docs.ictdesign.dev/howto/reserve-floor-areas/), goes with it
(#980, #994).
