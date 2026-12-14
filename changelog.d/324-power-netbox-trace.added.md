Power in NetBox and on a TRACE power plane (#324, step 8). `spaces.racks` gains NetBox power
port and power outlet templates (`PowerPortTemplate`, `PowerOutletTemplate`) on a
`DeviceType`, sent by `to_netbox` and read from `data/racks.toml` (the generic PDU and 1U
server have them). `power.netbox.PowerPlan` holds power panels, feeds and power cables
(`feed PP-1A-12`, `PDU-A outlet 3`, `SRV-1 power PSU1`), exports them as NetBox objects,
works out each feed's allocated draw as NetBox does, and traces each power supply to its
feed through the PDUs, so a device whose supplies all reach one feed is flagged. TRACE gains
an optional power plane (Annex C, rules PW-1 to PW-5): a record's `feeds`, power
connections checked by `Trace.problems`, kept out of data paths, shown in the schedule as
`power`, and read into a `PowerPlan` by `Trace.power_plan`.
