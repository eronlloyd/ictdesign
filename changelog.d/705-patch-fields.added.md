`planning.trays.tray_capacity` sizes the **patch fields** at both ends of a trunked MDA route:
`TrayPlan.patch_fields` gives each end's fields, the links, trunks and MPO ports of the fullest and
its rack units in a `patch_panel` housing (new `[[panel]]` rows in `data/fabric_cords.toml`), with
a note where a field and its switches don't fit in one rack (#705).
