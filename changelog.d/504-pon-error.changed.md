`network.pon` raises its own `PonError` for everything it refuses (an unknown class, a split
plan it cannot build, a value out of range), as other packages do (#504). `PonError` is an
`OpticalError` subclass, so code that caught that still catches it. The three tolerance
constants of `network.pon.budget`, `orl` and `reach` are one, `network.pon.classes.EPS`.
