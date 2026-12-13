Pathway components (#354, step 4). `Pathway` takes a `carrier` (ladder, ventilated,
solid, basket, channel, runway, wireway, conduit or J-hooks) or a catalog `product`
(`generic:ladder-12x4`, or `conduit:emt-27` from `pathways.conduit`).
`pathways.components.components(layout)` works out what is installed, in a fixed order
with stable keys: straight segments cut at fittings; bends, tees, crosses, connectors and
reducers where runs meet at one level; trapeze supports from the ceiling (stands under a
raised floor) at most one support span apart; J-hooks at their spacing and turns; and
waterfalls over each rack that drops out of an open tray. `fill` sizes a segment's cables
through `pathways.tray` or `pathways.conduit`. Products in the new
`data/pathway_components.toml`, one table per catalog, starting with generic standard
sizes, each row with a source.
