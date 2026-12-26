A cross-connect drawing no longer gives devices, ports and cables in different racks the same id, so
pointing at a device in the second rack finds that device and not the one in the first. New:
`spaces.keys.device_keys` and `unique_key`, and `ids` on `spaces.racks.elevation` (#940, step 2).
