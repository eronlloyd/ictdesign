Routing a hall that can't hold its cables is much faster. `routing.assign` no longer negotiates
once it is proven that no more cables fit, and `routing.demand.plan` splits only the bundles that
can still find room: a hall of 16 Vera Rubin NVL72 SUs takes 37 seconds and leaves out one cord
more than the proven least. `assign` now counts every cable of a bundle when it picks the better
of two passes. Route stamps change (`ALGORITHM_VERSION` 13) (#757).
