PON power budgets in both directions (#374, step 3): `network.pon.ont_budgets()` gives each ONT
on a split plan the most and least loss of its path at the class's downstream and upstream
wavelengths, and from the class's launch powers the lowest and highest mean power the ONU and
the OLT receive, with the margin over sensitivity and path penalty and the headroom under
overload. It flags a path over the class maximum, under the class minimum (an attenuator is
needed) and any receiver that is short or overloaded. The least loss takes each splitter's
ITU-T G.671 clause 6.6 minimum (or its own `min_insertion_loss_db`) and fiber at
`min_fiber_db_per_km`, 0 unless given, so the overload check errs safe.
