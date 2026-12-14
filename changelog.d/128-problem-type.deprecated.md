Problems name what they concern in `refs`: the old field names `items` (channels), `cables`
(connections), `parts` (polarity), `devices` (racks), `racks` (floor), `concerns` (topology,
backbone, bonding), `rule` (TRACE, now `kind`), `sheet` (sheet sets and reference sheets),
`format` (reference sheets) and `table`, `row` and `sku` (catalog, now `kind` and `refs`) still
read but warn with `DeprecationWarning`, and go in 0.6. Constructing a sheet, reference sheet,
catalog, topology, backbone or bonding problem takes the new field order (#128).
