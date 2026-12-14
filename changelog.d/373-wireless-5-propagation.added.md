Wireless and DAS, step 5 (#373): `network.wireless.propagation` and `network.wireless.materials`.
Free-space loss (ITU-R P.525), the ITU-R P.1238-13 site-general indoor model with its table 2
coefficients in `data/rf_propagation.toml` (results outside the fitted frequency and distance ranges
are flagged, not dropped), its table 5 floor losses, the 3GPP TR 38.901 indoor office model,
log-distance and multi-wall, each with its log-normal spread (`sigma_db`). A `PathModel` is one of
them, and only multi-wall takes walls, so P.1238 and explicit walls never stack. `default_model()`
starts a floor on multi-wall where walls are drawn, otherwise log-distance (n = 3) below 1 GHz and
TR 38.901 above, never P.1238. Building materials from ITU-R P.2040-4 table 3 in
`data/rf_materials.toml`, with the complex permittivity and the single-slab loss of a wall at any
angle; below a material's range (concrete, brick and plasterboard start at 1 GHz) the library
refuses and a wall takes a measured `loss_db`. `Wall` segments on a plan and `crossed()`, the walls
a path crosses and at what angle.
