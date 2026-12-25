`data/planning.toml` gives rack power for DGX B300 on the NDR fabric (14 kW a node, as the XDR
architecture's DGX B300) and DGX Rubin NVL8 (about 225 kW a rack), so the fiber scaling factor
covers them; `data/superpods.toml` puts DGX Rubin NVL8 eight to a rack, as its reference
architecture does.
