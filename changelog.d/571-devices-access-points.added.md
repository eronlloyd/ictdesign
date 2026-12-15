`cabling.devices` places the devices that outlets serve: a `Device` (phone, camera, card reader,
display, computer, printer, building controller) on jacks of an outlet, with its type from the
new `data/devices.toml`, and an `AccessSwitch` in a rack of the floor. `services` patches each
device to a switch port in the rack its cable reaches, `poe_budget` works out each switch's PoE
budget with each cable as long as its estimated link, and `check` flags missing outlets and
jacks, jacks used twice, devices on the wrong kind of outlet, full switches, classes a switch
can't give and switches over budget. `network.wireless.wifi` adds `AccessPointType` and `Radio`
(generic Wi-Fi 6, 6E and 7 rows in the new `data/access_points.toml`, needs validation) and
`AccessPoint`, a device on the plan. Device, access point and PoE budget schedules come as
tables and CSV, and `floor_plan` draws devices (`devices=True`): an access point as a ring marked
AP, any other device as a square with its kind's letter, tethered to its outlet (#571, step 4).
