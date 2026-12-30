# The key components

What each part of the network does, in the order that light meets them. The numbers are the ones
this guide uses.

## In the central office

### OLT

The optical line terminal is a switch whose ports are PONs. One port feeds one splitter, and so up to
32 homes. This guide's has 16 ports. Its other side is ordinary Ethernet, toward the operator's
network. The transceivers in its ports have a **class**, which says how much loss they can work with:

```pycon
>>> from ictdesign.network.pon.classes import path_class
>>> # The least and the most loss the class allows
>>> n1 = path_class("xgs-pon-n1")
>>> n1.min_loss_db, n1.max_loss_db
(14.0, 29.0)
>>> # The transmitter's lowest power, and the receiver's two limits
>>> n1.downstream.launch_min_dbm, n1.downstream.sensitivity_dbm, n1.downstream.overload_dbm
(2.0, -28.0, -9.0)
```

The OLT sends at least 2 dBm. The ONT can read a signal as weak as -28 dBm, and one stronger than
-9 dBm overloads it. The class range follows from numbers like these.

### ODF

The optical distribution frame is the panel where the outside cable ends in connectors. A cord joins
each OLT port to a feeder fiber. If the OLT is replaced, only the cords move.

## Along the way

### Splice case

A sealed box in a hand hole or on a pole, where fibers are welded end to end. Here one feeder, F1,
leaves the central office and is divided between two hubs' feeders, F2.

### Hub, or FDH

A street cabinet with the splitters and a field of connectors. It is the only place in the street
where anything is patched by hand: a splitter output goes to the fiber of the home that has ordered
service.

```pycon
>>> from ictdesign.network.pon.cabinets import fdh_type
>>> # A hub cabinet: its slots, ports and size
>>> hub = fdh_type("fdh-288")
>>> hub.splitter_slots, hub.distribution_ports, hub.parking_ports
(9, 288, 64)
>>> hub.width_mm, hub.height_mm
(760, 1220)
```

Outputs that nobody uses yet wait in the **parking** field, with their connectors clean and covered.

### Splitter

A module of glass with one fiber in and 32 out. It has no moving parts and no power. This guide puts
all the splitting in one place, the hub, which is called **centralized** splitting. The other way is
**cascaded**: a 1:4 in the cabinet and a 1:8 in each terminal, for instance. It needs less fiber in
the street, but a splitter for each terminal, even one where only one home has ordered.

### Terminal, or FAT

A sealed box on a pole or in a pedestal with a row of outdoor sockets. Ours has eight. An installer
connects a home without opening anything or splicing.

### Drop

One fiber in a tough cable, with a connector fitted at the factory. It plugs into the terminal at one
end and leads to the home at the other.

## At the home

### ONT

The optical network terminal turns light into Ethernet. It may be a small box on the wall or a part
of the router. It belongs to the network, not the home: the OLT manages it, and the design gives it
an address of its own.

## Two kinds of connector polish

Ends of fiber are polished flat (**UPC**, blue) or at an angle (**APC**, green). At an angle, the
light that reflects leaves the fiber instead of going back toward the laser. A PON uses **APC** all
the way, because the reflections from 32 homes would add up at one receiver. Never plug a green
connector into a blue one.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
