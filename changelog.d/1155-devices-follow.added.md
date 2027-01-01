**Hall planner:** planned cameras, access points and lights go along when the layout changes.
`planning.floor.device_moves.move_devices` takes a camera with its door, a device over an aisle with
the aisle and any other with the nearest cabinet, then says what no longer holds. `check_cameras`,
`check_access_points` and `check_lights` work out what devices do from where they hang already
(#1155).
