`cabling.catalog.check`, `cabling.splices.check` and `network.netbox.Build.problems` return
`ictdesign.problems.Problem`s instead of sentences: each has a `kind`, its `refs` (the end,
the cable and fiber, the tray and slot, or the device and interface) and the sentence as its
`message`. `optical.budget.check` is now `require_range`; the old name warns and goes in the
next minor version.
