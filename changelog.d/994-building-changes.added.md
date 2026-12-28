[Layouts that know their building](https://docs.ictdesign.dev/howto/building-changes/): a hall read
from an IFC file, and every layout planned in it, names the building's file, story and room
(`Layout.building`), and a mirrored layout names the one it came from (`Layout.mirrored_from`).
`planning.floor.recheck` lists saved layouts by hall with their pods and fullest tray, and checks each
in a newer model of the building: what the architect changed in the hall, and which cabinets, trays,
posts, reserved areas and doors no longer fit. `ictutils hall-check` does both, and
`spaces.floor_move.moved` moves a whole layout (#994, #980).
