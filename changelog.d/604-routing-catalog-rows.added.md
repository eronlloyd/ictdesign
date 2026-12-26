Routing test catalog: a hall mirrored and rotated by 90 degrees (`M1`) and one with an unreachable
tray (`M2`), and `routing.catalog.turned`, which turns any rack-to-rack fixture. The routing
benchmarks also count the edges a search relaxes: `core.counting` yields two totals, states
settled and edges relaxed, and `bench.Measure` has `route_relaxed` and `assign_relaxed` (#604).
