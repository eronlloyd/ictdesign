FTTH design for a neighborhood, routed along its streets (#758): `spaces.streets` (street
centerlines, parcels with a use, and a seeded fictional `neighborhood` of curving streets,
residential, commercial and industrial lots and a central office on its own lot),
`routing.streets` (the routing graph of the centerlines, with a tap and lateral for each stop),
`network.pon.ftth.design` (FATs, hubs, splice cases, F1/F2 feeders, distribution cables with
branch closures, splitters, OLT ports with the attenuators they need, every stage keeping a
spare share), its bill of materials (`bom`, `bom_table`), a dual-stack IP plan of every host with
each ONT's assignments (`address_schedule`, `address_table`), and `network.pon.ftth_views`
(route plan with a layer per cabling level, PON tree, loss chart, splitter sheets and a linked
PDF report, `report_pdf`), with the how-to "Design an FTTH network for a neighborhood".
