`spaces.routes` (`route`, `legs`, `lengths`, `network`) now asks the routing engine for every
route, so tray fill (`pathways.routing`), NetBox cable lengths, IFC cable paths and floor
drawings all get the engine's lengths: each corner swept, each drop over its waterfall. Lengths
change (a route along one tray between two cabinets 4.8 m apart is now 5.088 m in plan). New
`spaces.routes.traced` gives the engine route with the legs. The engine (`ALGORITHM_VERSION` 4)
now lets a rack under a fitting leave by every arm, rolls a cable over a change of level too
short for two vertical bends in one offset, keeps pathways that share a name apart
(`routing.graph.display_names`) and keeps a rack's node apart from a tray resting on it.
