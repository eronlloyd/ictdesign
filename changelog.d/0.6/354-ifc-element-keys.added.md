Stable element keys and one plan-to-3D frame (#354, steps 2 and 3; #222, #223).
`spaces.keys`: a key for every rack (facility ID, name or TIA-606 identifier), device,
space, keepout, pathway and each of its straight runs, port and cable, the same on every
run, from which IFC GlobalIds are derived; `Layout.check` reports names that would give two
elements one key (kind `key`). `spaces.frame`: `world` and its inverse `plan` turn plan
points (y south) into the 3D frame (y north, z from the project datum), with the new
`Floor.elevation_mm` and `Floor.level`, and `heading` gives a facing as an angle.
