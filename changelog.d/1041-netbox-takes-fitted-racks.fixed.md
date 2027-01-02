[`fitted_to_netbox`](https://www.ictdesign.dev/reference/spaces/fitted_racks/) now returns
`custom_fields`, the definitions of the custom fields its records use. Without them, NetBox refused
the rack type and the cables. Whole racks, with their modules, power feeds, cables and mounting
kits, are now loaded into a live NetBox and compared field by field in the library's own tests
(#1041).
