`draw.graph.topology()` no longer fails on a graph whose nodes or edges carry an attribute
named `kind`, `id` or `node` (or `source`, `target` or `count` on an edge), such as an
`network.pon.Odn`'s sites: the attribute is kept in the drawing's metadata as `node_kind`
(or `edge_kind`).
