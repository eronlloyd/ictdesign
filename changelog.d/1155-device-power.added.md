**Hall planner:** power over the cables of planned cameras and access points.
`planning.floor.device_power` checks each one over its own cable length and adds up, for every rack,
what its switches must keep for them. `[cameras]` takes a `type` from `data/devices.toml`, and
`[cameras]` and `[wireless]` the switch's port type, `pse` (#1155).
