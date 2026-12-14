Support placement rules in the new `data/support_rules.toml`, each with its source (NEC
392.30(A), NEC 358.30(A) and NEMA VE 2, pending validation): `pathways.components` puts a
support near both ends of every straight run (within 2 ft of a fitting or a free end of tray,
3 ft of a conduit's end), the rest at most a span apart, and one within a quarter span of
each splice; `check_supports` also reports `support-span`, `support-end` and
`support-splice`. `components.support_rules()` reads the rules.
