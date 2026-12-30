The old names that 0.6 kept working with a warning are gone: 40 or so renamed fields, attributes
and arguments (`PlacedRack.x` is `x_mm`, a line's `color` is `stroke`), options passed by position
where they are now keyword-only, the modules `cabling.hybrids` (a hybrid cable is an assembly with
`power`) and `network.wireless.errcs` (now `erces`), and `unit fiber,` before a hybrid cable in a
channel's text. Run your tests on 0.6 with `-W error::DeprecationWarning` to find each one, with
its new name (#1255).
