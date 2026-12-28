`pathways.trapezes.fit_trapezes` puts each trapeze of a layout on the lightest rods, clamps and struts that
hold its load, and `PowerCooling.supports` does it for a planned hall's trays and busways. `check` says when
nothing holds them. `busway:track-1000a` and the other rows of `data/busway.toml` are pathway products, and
`planning.structural_loads` weighs a busway that names one. See
[Put power and cooling on a hall plan](https://docs.ictdesign.dev/howto/power-and-cooling/) (#1200).
