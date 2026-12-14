Wireless and DAS, step 6 (#373): `network.wireless.placement` and `network.wireless.coverage`. A
`Placement` puts a DAS tree's antennas on the floor plan (plan millimeters, as `spaces.floor` has
them) with height, facing, tilt and tag, and checks them against the tree and the floor.
`coverage()` lays a grid over the floor's outline and gives each cell the best server's downlink
(the tree's level at the antenna, its pattern toward the cell and the path model through the walls
crossed), the uplink a portable there puts into the BDA, the model's spread and whether the path is
in the model's fitted range. `Coverage.share()` gives the share of the floor or of its critical
areas at or above a threshold, with a fade margin for a location reliability; `calibrate()` fits
the prediction to measured points.
