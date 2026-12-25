`serialize.canonical` and `serialize.digest` give the one canonical JSON the library hashes:
keys sorted, no whitespace, UTF-8 text rather than `\u` escapes, and no NaN or infinity.
Stored drawings (`draw.store`) and routing stamps (`routing.graph`) both use it. Routing
stamps used `\u` escapes before, so every stamp changes once: `routing.ALGORITHM_VERSION`
is now 9. Routes themselves are unchanged.
