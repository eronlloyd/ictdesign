**Hall planner:** Wi-Fi access points and lights over a planned hall, from `[wireless]` and
`[lights]` tables in the hall's file. `planning.floor.hall_wifi.place_access_points` hangs as few
access points as give the open floor its signal, and `planning.floor.lights.place_lights` lines
every aisle and corridor with as few lights as reach the level, then works out how bright each place
is with the shadows of cabinets and trays. `ictutils hall-plan` draws a plan of each. The guide
[Hang cameras, access points and lights](https://docs.ictdesign.dev/howto/hall-devices/) shows all
three.
