PON reach (#374, step 5): `network.pon.port_reach()` gives each ONT its fiber distance and the
room left under three limits (the class's fiber distance, the system's logical reach and the
power budget, as more fiber at the lossier direction's coefficient), and names the one that
binds first. It also checks the port's differential distance against the system's categories
(GPON 20 km, XGS-PON DD20 or DD40), picking the smallest that fits, and charges the far ONTs
the larger downstream penalty a DD40 port allows. `data/pon.toml` gains GPON's 60 km
`max_logical_reach_km` (ITU-T G.984.2 Table 2a); `System.max_logical_reach_km` reads it.
