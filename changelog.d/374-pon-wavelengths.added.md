Wavelength plans for shared PON fibers (#374, step 9): `network.pon.wavelength_plan()` takes
the services on a fiber (G-PON, XGS-PON, NG-PON2, RF video, OTDR monitoring), collects their
bands from `data/pon.toml` (ITU-T G.984.5 Table 1, G.9807.1 and G.9805 Appendix I), flags any
that overlap or sit inside a guard band (G-PON's regular upstream clashes with XGS-PON's, so
it must take the reduced or narrow option), and finds the coexistence elements (the WDM1r and
CEx examples of G.9805 Appendix I) with a port for every service, with the loss each adds to
its budget. It notes that G-PON ONUs then need a wavelength blocking filter (G.984.5 clause
8). The coexistence element losses are G.9805's informative examples and need validation
against the part's data sheet.
