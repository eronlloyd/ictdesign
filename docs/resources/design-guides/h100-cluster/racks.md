# Racks, power and cooling

A DGX H100 is heavy, hot and hungry, so racks fill up on power long before they run out of space.
This page puts four nodes in a cabinet, checks what it weighs and draws, feeds it so that a failed
path doesn't stop a job, and works out the air it needs.

## How many nodes in a rack

The answer depends on the room. A rack can hold four, but only if the room can power and cool it:

```pycon
>>> from ictdesign.spaces.racks import device_type
>>> dgx = device_type("nvidia-dgx-h100")
>>> # How the number of nodes in a rack changes the count and the load
>>> for per_rack in (1, 2, 4):
...     kw = per_rack * dgx.maximum_draw / 1000
...     print(f"{per_rack} per rack: {32 // per_rack:2} racks for an SU, {kw:4.1f} kW each")
1 per rack: 32 racks for an SU, 10.2 kW each
2 per rack: 16 racks for an SU, 20.4 kW each
4 per rack:  8 racks for an SU, 40.8 kW each
```

All three work, and the network is the same. More racks mean longer cords, and the InfiniBand ones
must stay within 50 m. This guide uses four to a rack.

## The compute rack

The cabinet is 800 mm wide, for cords and power at the sides of 19-inch equipment, and 1,200 mm
deep. The lowest node starts at unit 3, where a server lift can reach it, and a gap between the
pairs leaves room to work:

```pycon
>>> from ictdesign.spaces.racks import Device, Rack, RackType, elevation, rack_report
>>> cabinet = RackType(
...     "Cabinet, 48U, 800 × 1200 mm",
...     48,
...     outer_width_mm=800,
...     outer_height_mm=2286,
...     outer_depth_mm=1200,
...     mounting_depth_mm=1000,
...     weight_kg=158,
...     max_weight_kg=1500,
... )
>>> # Four nodes, by their lowest unit
>>> nodes = [Device(dgx, unit, name=f"DGX-{n:02}") for n, unit in enumerate((3, 11, 22, 30), 1)]
>>> rack = Rack(cabinet, nodes, name="CR-01")
>>> report = rack_report(rack)
>>> report.u_used, round(report.weight_kg, 1), report.maximum_w, report.problems
(32.0, 521.8, 40800, ())
>>> d = elevation(rack, faces=("front",))
```

<!-- output: d as compute-rack.svg -->
![Front elevation of a 48U compute rack with four DGX H100 of 8U each: two at units 3 to 18 and two at 22 to 37, with a gap of 3U between the pairs](images/compute-rack.svg){ width=260 }

The nodes weigh 522 kg and the cabinet 158 kg, before cords and PDUs. Have a structural engineer
check the floor, including the path the rack is rolled in on.

## Power that survives a failure

A DGX H100 has six power supplies and runs at full speed on four. It can lose two and carry on. If
it loses a third, it stops.

That detail decides the number of rack PDUs. With the usual A and B feeds, each would carry three of
a node's supplies, and losing a feed would stop the rack. With **three** feeds, each carries two:

| Feeds to the rack | Supplies on each | Left when one feed fails | Result |
| --- | --- | --- | --- |
| 2 | 3 | 3 of 6 | The node stops |
| 3 | 2 | 4 of 6 | Full speed |

So each feed must be able to carry *half* the rack, not a third of it, because that is what it does
when another fails. NVIDIA's data center design guide has 32 A, 415 V three-phase feeds. Under the
North American practice of loading a breaker to 80 % for continuous loads, `rack_feeds` finds that
too small, and the next common size enough:

```pycon
>>> from ictdesign.power.circuits import Feed, rack_feeds
>>> # Can the two feeds that are left carry the whole rack?
>>> for amps in (32, 40):
...     left = [Feed(name, 415, amps, "three-phase") for name in ("A", "B")]  # C has failed
...     a = rack_feeds(rack, left)[0]
...     print(f"{amps} A: {a.load_w / 1000:.1f} kW, {a.utilization_pct:.1f} % of its rating")
...     for problem in a.problems:
...         print(" ", problem)
32 A: 20.4 kW, 88.7 % of its rating
  A would carry 20400 W of CR-01, over its 18401 W available.
40 A: 20.4 kW, 71.0 % of its rating
```

The 32 A figure isn't a mistake: under IEC practice a 32 A circuit may carry 32 A. Which rule
applies depends on where the building is, so settle it with the electrical engineer first.

The three feeds must also be separate all the way back. Three PDUs fed from one switchboard fail
together.

## The other four racks

A single SU also has two network racks, a management rack and a storage rack. NVIDIA's data center
guide gives peak power for each device:

```pycon
>>> # The most each device draws, in watts
>>> peak_w = {"QM9700": 1720, "SN4600C": 820, "SN2201": 135, "UFM": 750, "server": 880}
>>> network = 8 * peak_w["QM9700"]  # half the leaves, spines and storage switches
>>> management = sum(
...     peak_w[device] * count
...     for device, count in (("SN4600C", 2), ("SN2201", 3), ("UFM", 2), ("server", 5))
... )
>>> network, management
(13760, 7945)
>>> # The whole scalable unit, in kilowatts
>>> it_kw = (31 * dgx.maximum_draw + 2 * network + management) / 1000
>>> round(it_kw, 1)
351.7
```

The storage rack comes on top, at your vendor's figure. The room must be built for the total, since
in training all the nodes do peak together.

## Cooling

All of that power becomes heat in the air. NVIDIA asks for at least 157 cubic feet a minute for each
kilowatt, entering the front of the rack at 18 to 27 °C:

```pycon
>>> # Airflow for one rack, then for the whole unit
>>> cfm_per_kw = 157
>>> rack_cfm = report.maximum_w / 1000 * cfm_per_kw
>>> f"{rack_cfm:,.0f} CFM for a rack, {rack_cfm / 2118.88:.1f} m³/s"
'6,406 CFM for a rack, 3.0 m³/s'
>>> f"{it_kw * cfm_per_kw:,.0f} CFM for the SU, {it_kw / 3.517:.0f} tons of cooling"
'55,211 CFM for the SU, 100 tons of cooling'
```

That is a lot of air through the front of one cabinet. It arrives cool only if it can't mix with the
exhaust, so:

- **Contain the hot aisle** (or the cold one), with a roof and doors.
- **Fill every empty unit** with a blanking panel, including the gap between the nodes.
- **Seal the openings** where cords enter the cabinet.

Above roughly this density most later systems turn to liquid cooling. The H100 is close to the end
of what air does comfortably.

## Sources

NVIDIA's [data center design guide for DGX
H100](https://docs.nvidia.com/dgx-superpod/design-guides/dgx-superpod-data-center-design-h100/latest/planning.html)
for rack densities, feeds, peak power and airflow, and the [DGX H100 user
guide](https://docs.nvidia.com/dgx/dgxh100-user-guide/introduction-to-dgxh100.html) for the power
supplies. The 80 % rule is that of the NEC for continuous loads (NFPA 70, 210.20(A) and 215.3). The
cabinet's own weight and rating are an example. Use your cabinet's data sheet.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
