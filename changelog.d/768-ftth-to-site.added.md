`network.pon.ftth_osp.to_site_pon(design)` carries a generated FTTH design routed on streets
over to the outside plant site model. It builds the plant on a copy of the design's site:
the central office building, hub cabinets, FAT pedestals, hand holes where the cables meet,
duct routes along the streets, and each F1, F2 and distribution cable placed with its slack
and closures. It also gives the PON as a `SitePon`, so the PON tree, loss ladders, fiber
assignments, splice diagrams and sheet set draw the design. `network.pon.osp.Splitter` gains
`attenuator_db`, which the budgets and the loss ladder count (#768).
