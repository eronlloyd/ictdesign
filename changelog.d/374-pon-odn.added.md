An ODN model for PON plans (#374, step 6): `network.pon.Odn` builds a split plan leg by leg,
with the kind of site each part stands in (CO, FDH, cabinet, closure, terminal, telecom room,
premises), balanced 1:n and 2:n splitters at their ITU-T G.671 clause 6.6 limits, and
unbalanced splitters and taps by their power ratios. G.671 leaves the losses of those for
further study, so each output loses its ideal share plus the excess loss from the part's data
sheet, or the per-output `port_loss_db` given. `spare_legs()` lists the unused outputs.
`centralized()`, `cascaded()` and `tapped()` build the three usual shapes. `ont_losses()`,
`ont_budgets()`, `odn_return_loss()` and `port_reach()` read the plans, taking the loss of the
output each path leaves a splitter by.
