`pathways.tray.basket_rating()` gives a maker's working load for a wire basket tray by its
width, from the new `data/basket_loads.toml`, and `planning.trays.tray_capacity()` uses it for
basket. `data/fabric_cords.toml` adds a 2.0 mm 8-fiber single-mode cord and a 144-fiber indoor
trunk; `data/fiber_constructions.toml` adds `listing` and `min_bend_radius_mm` (#705).
