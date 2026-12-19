The limit checks in `pathways`, `optical`, `power`, `spaces` and `av` use `precision.within` and
`at_least` instead of their own literal slack, so each forgives float noise the same way: relative
to the limit, 1e-9 of it (1e-6 for the A/V and UPS checks in mm, degrees and watts). A value right at
a limit passes as before (#497, step 2).
