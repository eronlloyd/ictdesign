`network.pon` raises its own `PonError` for everything it refuses (an unknown class, a split
plan it cannot build, a value out of range), as other packages do (#504). `PonError` is an
`OpticalError` subclass, so code that caught that still catches it. Its checks against a limit
use `ictdesign.precision` (`within`, `at_least`, `close`) instead of three `TOLERANCE_*`
constants and literal `1e-9`s.
