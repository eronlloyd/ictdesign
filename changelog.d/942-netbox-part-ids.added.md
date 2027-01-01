`spaces.netbox.to_netbox` keeps the id of each space, rack group, rack and device in the custom field
`part_id`: define it in NetBox before you import. `netbox.with_ids` adds the id to the racks, devices
and cables of any other export, such as a GPU fabric's or an A/V system's, with the definition of the
field (#942).
