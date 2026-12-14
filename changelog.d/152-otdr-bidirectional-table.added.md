`optical.otdr.draw.bidirectional_table()` draws a fiber's events as `bidirectional()` paired
them (#152): where each is from the A end, what each direction reads, their mean, the higher
reflectance and a note for a gainer or an event seen from one end only. With `Limits`, it checks
the mean, never either direction alone, as `check_pairs()` does (`PairCheck`), and draws rows
over the limits in red under a pass or fail line. Each row carries a `Meta` for interactive SVG.
