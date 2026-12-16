`provisions.assess`: a design checked against a document. Results say, by provision, whether
the design meets it; `applies_when` conditions, read with the style engine's expressions over
the design's context, leave out what doesn't apply; parents combine their children (`all`,
`any`, `n_of`); a `Deviation` records a provision set aside on purpose, with its reason and
who accepted it. The `Assessment` gives each outcome, a summary ("recommendations: 34 of 40
met, 6 deviations recorded"), and `problems()`: an error for a missed requirement, a warning
for a missed recommendation, and a `variance` warning for a requirement set aside (#639,
phase 2).
