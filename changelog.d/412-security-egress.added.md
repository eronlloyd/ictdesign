`security.egress`: egress and fire door rules for locked openings, checked for an opening, its
hardware set and how it is used (occupancy, occupant load, stair door, sprinklers): free egress,
panic hardware, sensor-released and door-released magnetic locks, delayed egress, stair re-entry,
and fire door closing and latching (fail-secure strikes). Each rule cites IBC 2021 or NFPA 80 2022
by clause from new `[[egress_rule]]` rows, marked `needs_validation`. Hardware items take a `fail`
mode and sets a `fire_alarm_release` (#412, step 3).
