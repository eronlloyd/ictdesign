`routing.core`: the one search core every route search runs on (#605, R7): label-setting
search (Dijkstra's, or A* with a consistent bound) that keeps each state's best label and the
step that reached it. `routing.search`, `spaces.routes` and both searches in
`routing.horizontal` now run on it, each with its own costs and tie order, so every route,
length and stamp is unchanged. The routing engine's search adds a straight-line A* bound and
follows chains of tray (nodes with two edges) without stopping: 30 random routes in a
2,000-cabinet hall take 0.71 s (was 1.96 s), and assigning 100 cables 4.7 s (was 7.0 s).
