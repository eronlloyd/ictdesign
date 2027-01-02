`routing.ranked` gives the cheapest few routes between two racks in order, by Yen's algorithm
(#605). `routing.explain` lists them as its alternatives, so the routes that really came next are
named even where they share a component with each other; before, it gave only the best route
that avoids each component in turn.
