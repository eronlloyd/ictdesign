`ifc.fire` reads the fire ratings of an architect's walls as rated barriers, and lists the walls
whose rating the model doesn't give or that can't be read. A room plan flags its fire-rated walls
(`spaces.placing.rate`), and `spaces.placing_layout.from_layout` takes them from the building.
