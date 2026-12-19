`av.equipment` racks an A/V system's head-end devices from an `av.signal` graph: `rack` stacks
them as generic rack devices from `data/av_equipment.toml` in a `spaces.racks` rack, which
`spaces.racks.elevation` draws, and `rack_devices` picks a room's rackable devices.
`cable_schedule` and `device_schedule` give the cable and device schedules as tables.
`schematic.av.av_riser` draws the rooms and the cables between them, bundled by signal (#411,
step 12). All values are pending validation.
