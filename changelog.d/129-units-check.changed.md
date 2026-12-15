`optical.budget.DEFAULT_MARGIN` is now `DEFAULT_MARGIN_DB`, and the old name, with
`CONNECTOR_LOSS` and `SPLICE_LOSS`, warns and goes in the next minor version. A new test checks
that every public float quantity names its unit, with the older names listed in a baseline
that may only shrink (see the units topic).
