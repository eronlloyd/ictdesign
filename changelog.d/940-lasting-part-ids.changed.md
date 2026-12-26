Rack elevations and cross-connect drawings now give each rack, device, port and cable its key from
`spaces.keys` as its id (`device:FP-B1`, `port:FP-B1:front:12`, `cable:PC-01`) instead of its place
in a list (`device-0`). A device keeps its id when others are added or taken out, and it is the same
id as in the IFC model. Code that looks up the old ids needs the new ones (#940, step 2).
