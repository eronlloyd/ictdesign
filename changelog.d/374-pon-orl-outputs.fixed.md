`network.pon.odn_return_loss()` counts the connector on every output of a splitter that is in
use, each behind its own loss, where it counted one per splitter, so its return loss from the
OLT is now slightly lower on a larger split (#374).
