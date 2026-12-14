Wireless and DAS, step 6 (#373): `network.wireless.placement` and `network.wireless.coverage`. A
`Placement` puts a DAS tree's antennas on the floor plan (plan millimeters, as `spaces.floor` has
them) with height, facing, tilt and tag, and checks them against the tree and the floor.
`coverage()` lays a grid over the floor's outline and gives each cell the best server's downlink
(the tree's level at the antenna, its pattern toward the cell and the path model through the walls
crossed), the uplink a portable there puts into the BDA, the model's spread and whether the path is
in the model's fitted range. `Coverage.share()` gives the share of the floor's area, or of its
critical areas', at or above a threshold (each clipped cell by its area; a critical area under four
cells is refused), with a fade margin for a location reliability; `margin_db()` gives each cell's
margin, and `uplink_cn_db()` the uplink C/N at the BDA with the noise the tree funnels into it.
`calibrate()` fits the prediction to measured points, and `Coverage.calibrated()` uses their
residual as the fade margin's σ (from ten points, never under 3 dB).
