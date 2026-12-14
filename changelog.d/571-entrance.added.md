New `spaces.entrance` models a building's entrance facilities on the floor plan, in the new
`Layout.entrance`: `EntranceConduit` (from the point of entrance to the entrance room),
`EntranceCable` (copper, coax or fiber, in a conduit, ending at a protector or demarc),
`Protector` (primary protector blocks) and `Demarc` (each provider's demarcation point). `check`
holds them to the new `data/entrance.toml` (needs validation): enough entrance conduits of the
least size with one spare, conduit fill, a metallic cable ending at a protector within its pair
count, an unlisted outside plant cable ending within 15 m of the point of entrance, a demarc for
every provider in an entrance, equipment or telecom room, and each protector bonded to a busbar
of `spaces.bonding` by a short bond. The entrance schedule comes as a table and CSV, and
`floor_plan` draws conduits, protectors and demarcs (`entrance=True`) (#571, step 9).
