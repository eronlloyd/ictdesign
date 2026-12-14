Keynotes (`draw.keynotes`): one `KeynoteRegister` per drawing set, kept as TOML with the design,
that refuses repeated keys and repeated notes and can edit, rename, remove and merge; keynote
tags on views, placed by hand or taken from parts whose `Meta` names a keynote; a keynote list
on each sheet of only the keynotes it tags; and `SheetSet.keynote_usage()`,
`unused_keynotes()`, `rename_keynote()` and checks for unknown and unused keynotes (#490).
