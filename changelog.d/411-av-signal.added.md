`av.signal` models an A/V system's signal flow: `Device`s with `Port`s by signal type and
direction, `Link`s between ports with a transport and length, and a `SignalGraph`. `check`
finds links between ports of different signals, links that run the wrong way, transports for
another signal, runs past their transport's planning length (with a longer-reach transport to
use), inputs fed twice and unconnected devices. `reaches` follows a source through the system,
and `labels` writes each cable's number and both ends after the practice ANSI/AVIXA F501.01
describes. Transports and their lengths are in `data/av_transport.toml` (#411, step 11). All
values are pending validation.
