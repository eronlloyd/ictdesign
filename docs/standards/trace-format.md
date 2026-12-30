# TRACE records

A TRACE record is the file every view of a [TRACE](trace.md) set is drawn from. It is the
half of TRACE that programs read: one JSON file, `*.trace.json`, that people review in a diff
and programs exchange, checked by a [JSON Schema](trace-0.1.schema.json). It is the only
canonical form, so there is no second copy to drift, and it loads and saves without loss
(rule R-7). Author records however suits you, in a spreadsheet, a script or NetBox, and
exchange them as JSON.
[`cabling.trace`](../reference/cabling/trace.md) reads, checks and writes it.

## A record

This record describes two racks in a row. A leaf switch in rack AD02 reaches a storage server
in rack AD03 through a patch panel at the top of each rack and a 12-fiber MPO trunk between
them. Download it as [`row-a.trace.json`](../blog/files/row-a.trace.json).

```json
--8<-- "docs/blog/files/row-a.trace.json"
```

The record has five parts:

| Key | Holds | Rules |
| --- | --- | --- |
| `trace` | The TRACE version, `"0.1"`. Required. | R-7 |
| `title`, `admin_class`, `gutters` | The record's title, its TIA-606 administration class (1 to 4) and its gutter rule (`destination`, the default, or `plane`) | ID-2, C-5 |
| `planes` | The planes connections belong to, each with a name and an optional color | R-4, K-1 |
| `device_types` | Device types the record defines itself, by slug, with NetBox's field names and port templates | R-3 |
| `racks` | Each rack by its TIA-606 identifier and rack type, with its devices: name, device type, position and face | R-3, ID-4 |
| `connections` | Every cord, cable and trunk: the ports on each end, and its assembly or cable type, plane, polarity method, status, length and label | R-2, R-5, R-6 |
| `feeds` | Optional: the power feeds on the power plane, each with its panel, voltage, rating, phase, supply, maximum utilization and kind (primary or redundant) | PW-2, PW-4 |

Device and rack types not defined in the record come from the library's
[rack data](../reference/data/racks.md). A connection's `assembly` is a generic assembly's
slug from the library's [assemblies](../reference/data/assemblies.md), a part number such as
`MPO12PF-MPO12PF-OM4-15M-B`, or a line such as
`MPO-12/PC/unpinned → MPO-12/PC/unpinned, OM4, 15 m, type B`
([`cabling.build`](../reference/cabling/build.md)). A line is the same string NetBox keeps in
a cable's `ictdesign_assembly` custom field ([model records](records.md#netbox-payloads)), so a
record and NetBox name an assembly the same way. A port is written as its device, side and port,
such as `PP-A rear MPO 1`.

## Reading and checking

`load` reads a `.trace.json` file, and `problems` lists everything the record breaks,
each problem naming its TRACE rule:

```pycon
>>> from ictdesign.cabling import trace
>>> # A file with nothing wrong gives an empty list
>>> doc = trace.load("row-a.trace.json")
>>> doc.problems()
[]
>>> from dataclasses import replace
>>> # Put one cable on the wrong plane, and check again
>>> doc.connections[2] = replace(doc.connections[2], plane="front-end")
>>> for problem in doc.problems():
...     print(problem)
R-4: Connection 3: plane “front-end” is not declared.

```

The checks cover the record's version and administration class, rack identifiers, device
types and positions, ports, assemblies, cable types, planes, statuses, polarity methods and
lengths. A record that passes those is then checked as cabling: unknown ports, a port cabled
twice, plugs that don't fit their ports (P-4), and duplex channels where transmit doesn't meet
receive (P-2).

## The power plane

A record may hold the racks' power cables too, on a plane named `power`
([Annex C](trace.md#annex-c-normative-optional-the-power-plane)). A power connection joins a
feed (`feed PP-1A-12`) or a PDU's outlet (`PDU-A outlet 3`) to a device's power port
(`SRV-1 power PSU1`), with the ports from the device types' power port and outlet templates.
`problems` checks the ends, each feed's loading against its available power, and that a
server's power supplies reach two feeds, and `power_plan` gives the plane as a
[`power.netbox`](../reference/power/netbox.md) plan, ready for NetBox:

```pycon
>>> # A small file, written by hand: two feeds, two PDUs and a server
>>> doc = trace.loads("""{
...   "trace": "0.1", "planes": [{"name": "power"}],
...   "feeds": [{"name": "A-1", "power_panel": "PP-A", "voltage_v": 208, "amperage_a": 20},
...             {"name": "B-1", "power_panel": "PP-B", "voltage_v": 208, "amperage_a": 20}],
...   "racks": [{"id": "AD02", "rack_type": "generic-cabinet-42u-600x1070", "devices": [
...     {"name": "PDU-A", "device_type": "pdu-1u", "position": 1},
...     {"name": "PDU-B", "device_type": "pdu-1u", "position": 2},
...     {"name": "SRV-1", "device_type": "server-1u", "position": 10}]}],
...   "connections": [
...     {"a": ["feed A-1"], "b": ["PDU-A power Input"], "plane": "power"},
...     {"a": ["feed B-1"], "b": ["PDU-B power Input"], "plane": "power"},
...     {"a": ["PDU-A outlet 1"], "b": ["SRV-1 power PSU1"], "plane": "power"},
...     {"a": ["PDU-A outlet 2"], "b": ["SRV-1 power PSU2"], "plane": "power"}]
... }""")
>>> for problem in doc.problems():
...     print(problem)
PW-5: SRV-1's 2 power supplies all take power from feed A-1: put them on two feeds.
>>> # How much power is set aside on feed A-1
>>> doc.power_plan().utilization()["A-1"].allocated_w
400.0

```

## Identifiers

Labels come from the record (rule ID-1). A port on a racked panel gets its TIA-606 identifier,
built by [`identifiers`](../reference/identifiers.md) from the rack, the panel's top unit and
the port. Equipment keeps its own name and port name (rule ID-5):

```pycon
>>> from ictdesign.cabling import trace
>>> # The identifier of a port, then the label of each cable
>>> doc = trace.load("row-a.trace.json")
>>> doc.identifier("PP-A rear MPO 1")
'1DC.AD02-42:MPO1'
>>> doc.identifier("LEAF-1 front Eth1")
'LEAF-1 Eth1'
>>> print(doc.label(0))
AD02-42:MPO1 / AD03-42:MPO1
>>> print(doc.label(1))
LEAF-1 Eth1 \ AD02-42:01

```

A connection between two panels' rear ports is a cable, labeled near `/` far. Anything else is
a cord, labeled near `\` far.

## The patching schedule

`schedule` gives the patching schedule (rule S-4), one row for each connection, and
`schedule_csv` the same as CSV:

```pycon
>>> from ictdesign.cabling import trace
>>> # The cable schedule, as text for a spreadsheet
>>> doc = trace.load("row-a.trace.json")
>>> print(doc.schedule_csv())
id,kind,a,b,assembly,media,plane,polarity,length_m,status
AD02-42:MPO1 / AD03-42:MPO1,cable,1DC.AD02-42:MPO1,1DC.AD03-42:MPO1,mpo12-trunk-om4-15m,multimode,storage,Method B,15,connected
LEAF-1 Eth1 \ AD02-42:01,cord,LEAF-1 Eth1,"1DC.AD02-42:01, 1DC.AD02-42:02",lc-lc-duplex-om4-2m,multimode,storage,Type-B,2,connected
SRV-1 P1 \ AD03-42:11,cord,SRV-1 P1,"1DC.AD03-42:11, 1DC.AD03-42:12",lc-lc-duplex-om4-2m,multimode,storage,Type-B,2,connected
<BLANKLINE>

```

The polarity column gives the channel's TIA-568.3 method where the record names one, and
otherwise the assembly's polarity type.

## Path traces

`path` follows one lane from a port to the far end (rule V-4), through every cord, panel and
trunk. Each hop gives its identifier, the position it uses on a multi-fiber port, and the
connection count so far (rule P-5), counted where a connection lands on a panel:

```pycon
>>> from ictdesign.cabling import trace
>>> # Follow one port to the far end
>>> doc = trace.load("row-a.trace.json")
>>> for hop in doc.path("LEAF-1 front Eth1"):
...     print(hop)
LEAF-1 Eth1.1
1DC.AD02-42:02 (1C)
1DC.AD02-42:MPO1.2
1DC.AD03-42:MPO1.11 (2C)
1DC.AD03-42:11
SRV-1 P1.2 (2C)

```

The leaf's transmit lane (`Eth1.1`) reaches the server's receive lane (`P1.2`), so the pair
crosses, as a duplex channel must, through two mated pairs.

Each hop also carries the splices and the channel's loss so far, in dB, from the ANSI/TIA-568.3
maxima: the cabled fiber's attenuation at the wavelength (850 nm on multimode and 1310 nm on
single-mode, unless you pass `wavelength_nm`), 0.75 dB a mated pair and 0.3 dB a splice. It is
a design ceiling to hold against the link budget, not a measurement:

```pycon
>>> from ictdesign.cabling import trace
>>> # The loss up to each point on the way
>>> doc = trace.load("row-a.trace.json")
>>> [hop.loss_db for hop in doc.path("LEAF-1 front Eth1")]
[0.0, 0.757, 0.757, 1.56, 1.56, 1.567]
>>> doc.path("LEAF-1 front Eth1", wavelength_nm=1300)[-1].loss_db
1.528

```

`path_drawing` draws the same channel as a path trace sheet, not to scale: each hop in a port
box, grouped by device, and each connection colored by its plane, dashed unless it is
single-mode, with a badge giving its identifier, assembly, media, polarity and length:

```pycon
>>> from ictdesign.cabling import trace
>>> # The same path as a drawing
>>> doc = trace.load("row-a.trace.json")
>>> drawing = doc.path_drawing("LEAF-1 front Eth1")
>>> drawing.title, drawing.desc
('Path trace: LEAF-1 Eth1 to SRV-1 P1 (NTS)', '6 hops, 2 mated pairs, 0 splices, 1.57 dB at most.')

```

## Writing

`dumps` writes the record as JSON, keys in order with a two-space indent, and `save` writes it
to a file. Values left at their defaults are left out, so a record reads the same however it
was made, and saving one that was loaded gives back the same bytes:

```pycon
>>> from ictdesign.cabling import trace
>>> # Saving and loading changes nothing
>>> doc = trace.load("row-a.trace.json")
>>> trace.loads(trace.dumps(doc)) == doc
True
>>> trace.dumps(doc) == open("row-a.trace.json").read()
True
>>> trace.schema()["title"]
'TRACE 0.1 record'

```

`rack_list` and `plant` give the record as the library's own models, a list of
[`spaces.racks`](../reference/spaces/racks.md) racks and a
[`cabling.connections`](../reference/cabling/connections.md) plant, so the elevations,
cross-connect drawings and checks of the rest of the library work on it too.
