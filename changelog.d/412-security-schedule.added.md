`security.schedule`: a project's door schedule of openings and hardware sets, with `check()`
finding duplicate tags and sets, openings with no set or an unknown one, unused sets, one set on
rated and unrated openings, too few hinges for a leaf's height, electrified hardware with no power
supply or no power transfer across the hinge edge, and items below an owner's minimum BHMA grade.
Hinge quantities come from new `[[hinge_rule]]` rows in `data/security_hardware.toml`, marked
`needs_validation` (#412, step 2).
