# Power in ICT designs

An ICT design ends where the electrical engineer's begins, but the line runs further into
power than most people think. The designer doesn't size the utility service, the switchgear
or the room UPS. They do decide what every rack, switch and remote room needs, and how it gets
it: the branch circuits and PDUs in a rack, the PoE budget of an access switch, a −48 V plant
in a telecom room, the power over a pair to a camera on a pole. The
[`power`](../reference/power/index.md) package works out those circuits the way the rest of
the library works out a fiber link. Does the far end get what it needs? What is lost on the
way? What protects it? What does it cost upstream in supply, battery and heat?

## Where the line falls

The electrical engineer owns everything up to the branch circuit: the service, generators,
switchgear, the room UPS and the panels. The ICT designer owns what the circuits feed, and
hands the engineer the loads:

| The ICT designer works out | The library | The engineer takes from it |
| --- | --- | --- |
| A rack's draw on its A and B circuits, and the PDUs | [`power.circuits`](../reference/power/circuits.md), shaped as NetBox power feeds | Circuit counts, ratings and loads per panel |
| Conductors, voltage drop and protection for a feed | [`power.conductors`](../reference/power/conductors.md), [`power.ampacity`](../reference/power/ampacity.md) | A voltage drop schedule |
| A rack-scale UPS: mode, redundancy, efficiency, runtime | [`power.ups`](../reference/power/ups.md), [`power.batteries`](../reference/power/batteries.md) | The UPS's input load and heat |
| A −48 V or 380 V DC plant and its feeds | [`power.dc`](../reference/power/dc.md) | The rectifiers' AC load |
| PoE budgets and cable bundle heating | [`power.poe`](../reference/power/poe.md) | The switches' supply and heat |
| A small building's standby generator: running load, starting steps, fuel | [`power.generator`](../reference/power/generator.md) | A first size to check, with its load list |
| Single-pair power to SPE devices | [`power.podl`](../reference/power/podl.md) | Nothing: it stays on the data cable |
| Fault managed power (NEC Class 4) to remote rooms and devices | [`power.fmp`](../reference/power/fmp.md) | The transmitter's AC load |
| OCP Open Rack V3 48 V racks | [`power.ocp`](../reference/power/ocp.md) | The power shelves' AC circuits |
| How many medium-voltage sources an 800 V DC hall needs, with their loads | [`power.ocp`](../reference/power/ocp.md) | The load and current on each source, as a single line |
| Power panels, feeds and power cables in NetBox | [`power.netbox`](../reference/power/netbox.md), and TRACE's [power plane](../standards/trace.md#annex-c-normative-optional-the-power-plane) | One record of what feeds what |

Each module returns problems, not prose: a feed that leaves its equipment below the voltage
window, a fuse under 125 % of a continuous load, a Class 4 cable in a plenum that isn't CL4P,
a server whose two power supplies both reach one feed. A design is redrawn and rechecked
whenever it changes, as the rest of the library's models are.

## One chain, from load to supply

The modules hand results to each other, so a load can be followed upstream. A switch's PoE
budget is a load on its rack's circuits. The circuits are a load on a UPS, whose battery has
a runtime. A DC plant's feeds add up against its rectifiers. A Class 4 receiver's output is
a load on a transmitter. [`planning.graphs`](../reference/planning/graphs.md) turns a UPS, a
DC plant or a Class 4 system into a graph of its power paths, and fails each part in turn to
find the single points of failure. [`schematic.models`](../reference/schematic/models.md)
draws the result as a DC single line, a UPS one-line, a Class 4 one-line or a voltage drop
schedule.

## What the library leaves out

- The electrical engineer's side of the line: the service, switchgear, room and row UPS, a
  large building's generators, short-circuit and coordination studies, and arc flash.
- AC voltage drop with reactance. Circuits are checked on resistance, which is right for the
  short runs inside a room.
- Battery chemistry beyond the factors IEEE 485 gives for lead-acid. VRLA and lithium-ion cells
  need their maker's own tables.
- Fault detection timing for Class 4 systems, and OCP battery backup units.

## Where the numbers come from

Most power standards are paid: NFPA 70 (free to read online once registered), UL 1400,
IEC 62040-3, IEEE 485 and IEEE 802.3. Where a value came from a published summary instead,
its row says so and is marked *needs validation*, with an issue to check it against the
standard:

- NEC protection ratings, ampacity and terminations: [#434](https://github.com/eronlloyd/ictdesign/issues/434)
- Class 4 fault managed power (NEC Articles 722 and 726, UL 1400): [#435](https://github.com/eronlloyd/ictdesign/issues/435)
- UPS classes and battery sizing (IEC 62040-3, IEEE 485): [#436](https://github.com/eronlloyd/ictdesign/issues/436)
- Conductor resistance (ASTM, IEC 60228): [#437](https://github.com/eronlloyd/ictdesign/issues/437)
- PoE and PoDL classes (IEEE 802.3): [#82](https://github.com/eronlloyd/ictdesign/issues/82)

The equipment data (VoltServer's transmitters and receivers, OCP's power shelf and busbar)
cites the makers' and OCP's own documents. ETSI's DC windows cite the free standards
directly. The [data topic guide](data.md) explains how sources are recorded.

## Learn more

- [Size an IDF UPS from the closet's PoE budget](../howto/idf-ups.md): switches' PoE
  budgets into a rack UPS, its runtime and the heat it leaves in the closet.
- [Size a −48 V feed and its battery](../howto/dc-power.md): a worked DC plant, from feed to
  battery to failure analysis.
- [Power a rack the way NetBox records it](../howto/rack-power-netbox.md): panels, feeds,
  PDUs and power cables, checked and written for NetBox.
- [Draw a single line diagram](../howto/schematics.md): DC, UPS and Class 4 one-lines, and
  the voltage drop schedule.
- [One UPS, one DC plant or one Class 4 system](../howto/planning.md#one-ups-one-dc-plant-or-one-class-4-system):
  the failure analysis.
