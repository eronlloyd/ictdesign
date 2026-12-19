One review of a whole ODN (#374, step 10): `network.pon.check()` runs the power budget of every
ONT in both directions, the return loss from the OLT and each ONU, each ONT's reach and the
port's differential distance against a path loss class, and reports what it finds as the
library's `Problem` type, with kinds `loss`, `attenuator`, `sensitivity`, `overload`, `orl`,
`reach`, `differential`, `unused` (a splitter with no ONT below it, a warning) and, given the
services on the feeder fiber, `wavelengths`. Each problem names the ONT, splitter or OLT it
concerns and cites the class row behind the limit.
