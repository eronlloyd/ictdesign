Provisions name the checks that test them, and checks find their provisions: `resolves` says
whether a provision's `check` exists in the library (`provisions.check` reports one that
doesn't), `provision(id)` finds any library provision, `covering(check)` lists what a check
tests (a routing rule's are `covering("routing.rules:<slug>")`), and the NEC 110.26 working
space rows in `data/clearances.toml` list their `provisions`. `results_from_findings` turns a
routed design's rule findings into results for `assess` (#639, phase 3).
