**Waterfalls drop into vertical cable managers** (#761): a tray over a rack whose type has vertical
managers now gets a waterfall over each one it reaches, where it had a single one over the middle of
the rack. Routes end at the nearer manager, and `routing.fitting_fill` shares a rack's cables evenly
between them. Racks without managers are as they were.
