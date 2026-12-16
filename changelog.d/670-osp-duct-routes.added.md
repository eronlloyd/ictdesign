Outside plant duct routes (#670, phase 1): `pathways.underground.DuctRoute`, a run of ducts
from one structure, building or site space to another on a `spaces.site.Site`, laid direct
buried, in a duct bank, by bore or in a microtrench (`data/underground.toml`), with its size
worked out from its ducts; a profile from the grades at its ends and surveyed grades, with
dips, giving the depth of cover at every station (`profile_points`); its bends in plan and
profile (`bends`); `check` for ends that name or reach nothing, cover against
`data/depth.toml`, bending past 180 degrees between structures and sweeps under ten inside
diameters (ANSI/TIA-758 as specifications reproduce it, pending validation); and a duct route
schedule. Sites keep `pathways` and `systems`, so `pathways.systems` groups duct routes into
named duct systems, joined where they meet at a structure (`Site.links`).
