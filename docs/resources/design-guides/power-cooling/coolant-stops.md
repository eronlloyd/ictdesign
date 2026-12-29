# When the coolant stops

This page settles what has to happen in the first minute after the flow fails, and what has to be ready before the first rack
arrives. The mechanical engineer designs for it. A good part of what makes it work runs over your network.

## How long is there?

An air-cooled room warms up over minutes. A liquid-cooled rack doesn't have them. Take one rack and ask how fast the coolant
inside it warms if the heat stays and the cooling doesn't:

```pycon
>>> from ictdesign.spaces.cooling import fluid
>>> pg25 = fluid("pg25")
>>> # How long the coolant in the pipes can soak up the heat
>>> def seconds(liters, rise_c, heat_kw):
...     stores_kj_per_l_c = pg25.density_kg_per_m3 / 1000 * pg25.cp_kj_per_kg_c
...     return liters * stores_kj_per_l_c * rise_c / heat_kw
>>> # 30 L in one rack, a rise of 15 °C, 102 kW
>>> f"{seconds(30, 15, 102):.0f} s"
'18 s'
```

With 30 liters in the rack, an example figure, its coolant gains 15 °C in under twenty seconds. That is if it still moves. If
the pumps stop, what sits in a cold plate has far less than that.

Now the whole row, with its pipes. While the pumps run and only the building's water has failed, the coolant in the headers
helps:

```pycon
>>> liters = 20 * 30 + 2 * 15 * 20.5  # racks, and 15 m of supply and return at 20.5 L/m
>>> f"{liters:,.0f} L, {seconds(liters, 15, 20 * 102):.0f} s"
'1,215 L, 36 s'
```

So the order of protection is clear. **Keep the pumps running first**, on UPS power with their own feeds. Then keep the
building's water moving. And let the servers slow themselves down or stop when neither works.

!!! mep "MEP for ICT: which cooling is on the UPS"

    When the utility fails, the UPS carries the servers at once. The cooling usually waits for the generators, except for the
    parts that can't wait. In a liquid-cooled hall those are the **pumps in the cooling units** and their controls. Fans that
    move air are often on the UPS too. Chillers seldom are: they take minutes to start again, and a tank of cold water bridges
    the gap where one is needed.

    Your question: when the network is up and the pumps are up, does the message "slow down" reach the servers?

## Leaks

Every coupling is a place that may drip. What matters is that somebody finds out:

| Where | What finds it | What you provide |
| --- | --- | --- |
| Inside a rack | A sensor in the tray or in a drip pan, read by the rack's management | A port on the management network |
| Under the pipes over a row | A pan with a sensing cable | A route for that cable, apart from yours |
| Under a raised floor | A sensing cable on the slab along the pipes | Trays that don't lie on it |
| In the cooling unit | Its own level and pressure sensors | A port, and a path to the operations room |

Then someone has to decide what a leak does. Closing one rack's valves is a small event. Stopping a cooling unit isn't. That
logic belongs to the mechanical engineer. The time it takes for the alarm to get there belongs to you.

## Before the first rack

A new loop is dirty: metal chips, tape, sealant. The channels in a cold plate are small enough for any of it to block. So the
loop is **flushed**, which means that clean liquid is pumped round it through filters, with hoses in place of the racks, until
the filters stay clean. Then the loop is filled with the right coolant and tested.

That takes days, and it needs the pipes complete. It lands in the same weeks as your trunks:

- Flushing hoses lie across the aisles where your lifts want to stand.
- Couplings are opened and closed over racks and trays. Cover open trays, or pull after it.
- Nobody wants 800G connectors open in a room where people cut and grind pipe.

Ask for the flushing dates before you promise yours. Pull the trunks before or after, and do the final cleaning and testing of
your fibers after the last pipe is closed.

!!! mep "MEP for ICT: commissioning in levels"

    **Commissioning** proves that the building does what was designed. It is often counted in five levels: the equipment is
    tested at its factory, arrives and is checked, is installed and started, works as a system, and finally **works with
    everything else while things are made to fail**. That last step is the integrated systems test.

    Load banks stand in for the servers during it, both electrical ones and ones that heat the coolant. The network has to be
    ready by then, because the building's controls run on it. That is often months before the servers need it.

## What goes wrong

**The building management system's switch has no UPS.** The utility fails. The servers hold on, the pumps hold on, and the system
that watches them is dark for the ten seconds that matter. It starts again after five minutes and reports that all is well.

## Still to confirm

| Value | Used here | Who confirms it |
| --- | --- | --- |
| Coolant in a rack | 30 L, an example | The rack's maker |
| How warm the coolant may get, and for how long | A gain of 15 °C, an example | The rack's maker |
| What runs on the UPS | Pumps and controls, as advice | Mechanical and electrical engineers |
| What a leak alarm does | Not settled here | Owner and mechanical engineer |

The library has no model of a leak or of the time a hall rides through. The seconds here are plain arithmetic, to show how few
there are.

## Sources

The coolant's properties are from the Open Compute Project's [Thermal Boundaries in AI
Infrastructure](https://www.opencompute.org/wp-content/uploads/2026/10/Thermal-Boundaries-in-AI-Infrastructure.pdf), in
[`cooling.toml`](../../../reference/data/cooling.md). The volume of the headers is that of the 6 in pipe on [the page before
this one](pipes.md).

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. It is not written, reviewed or endorsed by NVIDIA.
