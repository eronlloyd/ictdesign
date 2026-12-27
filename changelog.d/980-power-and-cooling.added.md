`planning.power_cooling`: power and cooling on a hall plan. `power_and_cooling` puts coolant
distribution units, power racks and busways on a layout, works out the load of each row and pod and
the heat density of each pod, and checks them against what feeds and cools them; `add_heat` shades a
floor plan with it. Every value you don't give is listed with its source as assumed. New data:
`busway.toml`, and planning defaults for power paths, spares and DC cables. The how-to guide
[Put power and cooling on a hall plan](https://docs.ictdesign.dev/howto/power-and-cooling/) uses it
(#980).
