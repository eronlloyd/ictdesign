`optical.otdr.bidirectional()` pairs a fiber's traces from its two ends without a design: it
mirrors the B-to-A events about that trace's end of fiber, lines the two directions up by the
events they share, and gives each event (`Pair`) both readings and their mean loss, with gainers
flagged and events seen from one end only kept. `Bidirectional` has `lines()`, `to_dict()` and
the total loss; two traces whose ends disagree on the length are refused.
