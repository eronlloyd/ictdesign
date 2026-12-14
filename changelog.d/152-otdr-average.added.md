`optical.otdr.average()` makes one trace of a fiber's two directions (#152). At each point it
takes half the difference between the A-to-B level and the mirrored B-to-A level, which cancels
the backscatter, so the curve falls by exactly the loss up to there: a splice between fibers
that backscatter differently steps down by its mean loss with no gain, and each section's slope
is its true attenuation. Its events are `bidirectional()`'s pairs, then A's end of fiber; where
either trace is blind from its launch, A's samples stand alone, so `analyze()` finds the start
and the end as on A.
