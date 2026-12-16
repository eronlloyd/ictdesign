Module bays and module types, as NetBox has them: `spaces.racks.ModuleBayTemplate`,
`ModuleType` and `InstalledModule`, `DeviceType.module_bays`, `Device.modules` and
`Device.ports_type` (the device's ports with its modules' ports, named for the bay's position
through `{module}`). `data/racks.toml` gains `[[module_type]]` rows, starting with an MPO-12 to
12 LC cassette, and a 1U fiber enclosure with 4 cassette slots; `module_type()` and
`module_types()` read them. Cassette ports are cabled, traced and drawn like fixed ports, and
`spaces.netbox` sends installed modules to NetBox as `modules` and reads them back.
The MCP server lists the new `module-type` model among the models it can save and load.
