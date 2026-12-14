`source_id` on `Space`, `PlacedRack`, `Keepout` and `Pathway` (#222; #354, step 2): an
element's id in the model it came from. An IFC one (`ifc:` and its GlobalId) is the
element's key (`spaces.keys`), so the IFC export writes the same GlobalId and the floor
plan's `Meta` id follows it through a rename; `ifc.site` sets it on everything it reads.
`spaces.netbox.to_netbox` keeps it in custom field `source_id` and `from_netbox` reads it
back, or keeps an object's NetBox id as `netbox:<id>`. The floor's location now carries its
`elevation_mm` and `level` (#223), which `from_netbox` gives a floor passed in without them.
A key built on a GlobalId (`ifc:…:support:1`) is hashed like any other key.
