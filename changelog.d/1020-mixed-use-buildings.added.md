`ifc.building_from_ifc`: every floor of an architect's IFC model at once, each a `Layout` with its
level numbered from the ground floor. Rooms now say what they are for (`Space.use`: office, shop,
apartment, corridor and others, from `data/room_uses.toml`) and whose they are (`Space.tenant`, from
the model's zones). `spaces.uses` adds up the areas by use, group or tenant as rows, CSV or a table,
and `floor_plan(spaces_by="use")` or `"tenant"` colors a floor by them. IFC files and NetBox keep
both. A how-to guide,
[Read a mixed-use building floor by floor](https://docs.ictdesign.dev/howto/mixed-use-building/),
goes with it (#1020).
