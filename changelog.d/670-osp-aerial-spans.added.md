Outside plant aerial spans (#670, phase 2): `pathways.aerial.Span`, a span of messenger strand
between two poles of a `spaces.site.Site` with the cables lashed to it, grouped by tension
section; `ruling_span_m`; `bundle` (the strand and its cables, bare and under ice and wind);
`sag_tension`, the strand strung bare to a stringing sag, then lashed, then loaded, by the
parabolic change of state, with `SagTension.at` for a sag chart; `check` for span ends that
are not poles, sections that mix strands or loads, and loaded tension past 60 % of the
strand's rated breaking strength; and a span schedule. New data: `data/strand.toml` (6M to 25M,
ASTM A475 as makers list it) and `data/aerial_loading.toml` (NESC heavy, medium and light
loading districts as USDA RUS bulletins restate them, the messenger limit and a 1 % stringing
sag), all pending validation and the NESC licensing check. Spans are site pathways, so
`pathways.systems` groups them into pole lines. New `units` conversions: `psf_to_pa`,
`psi_to_mpa`, `f_to_c` and `c_to_f`.
