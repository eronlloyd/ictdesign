`security.schedule`, `security.egress` and `security.fit` name their problem type `Problem`, as every
other module does, in place of `ScheduleProblem`, `EgressProblem` and `FitProblem`. Those names were
never released, so no aliases are kept (#504).
`security.schedule.hinges_for` compares heights with `precision.within` and `EPS` instead of
literal tolerances.
