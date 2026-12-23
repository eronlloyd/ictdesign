`ifc.site_layout` and `site_from_ifc` read a hall drawn in another tool well enough to route
cables through it: `racks=True` reads its cabinets with their size and front, tray sections run on
to the middle of the fittings between them and become whole pathways, and a `Mark` property names
a cabinet or a tray. `spaces.keys.find_rack` finds a rack by its name and `rack_name` gives it, so
tray studies and routing drawings name an imported cabinet and not its GlobalId (#969).
