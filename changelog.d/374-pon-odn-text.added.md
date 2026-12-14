PON plans as text and JSON (#374, step 7): `network.pon.parse_odn()` reads an ODN written one
line per splitter or ONT (`fdh-1, 1:32, from olt, 3 km, fdh at "FDH 1"`, `tap-1, 10/90, from
fdh-1, 400 m, excess 0.5 dB`), `diagnose_odn()` lists every problem with the words it is about
and a hint, and `describe_odn()` writes a plan back as text that reads to the same plan, as
splice plans do. `Odn` gains `to_dict()`, `from_dict()` and `to_json()`, as the `odn` model of
`ictdesign.serialize`, with its JSON Schema shipped as `schemas/odn-1.schema.json`; a record
is rebuilt leg by leg, so every check runs again. `Odn` takes a `name`, and keeps its legs in
`steps`. `serialize.to_dict` now asks any model with its own data layout for it, not only
dataclasses.
