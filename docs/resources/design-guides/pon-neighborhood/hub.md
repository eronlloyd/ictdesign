# The hub and the splices

A feeder fiber comes into the cabinet, meets a splitter, and leaves as 32. This page
looks inside a hub, then at the splice case before it.

## Inside the cabinet

```pycon
>>> from ictdesign.network.pon.cabinets import check, elevation, fdh
>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.spaces.towns import town
>>> # Design the network, and take the splitters of one hub
>>> net = design(town(500, seed=0), pon_class="xgs-pon-n1")
>>> ports = [net.odns[s.name] for s in net.splitters if s.fdh == "FDH-1"]
>>> hub = fdh(ports, "FDH-1", fdh_type="fdh-288")
>>> # Ports used, ports parked, and any problems
>>> hub.feeder_used, hub.distribution_used, hub.parked, check(hub)
(5, 132, 28, [])
>>> d = elevation(hub)
```

<!-- output: d as hub.svg -->
![The front of hub FDH-1: 5 of 24 feeder ports, 5 of 9 splitter slots, 132 of 288 distribution ports and 28 of 64 parking ports in use](images/hub.svg)

Read it from the top. Five feeder fibers go to five splitters. Their 160 outputs go to the 132 homes
of this area, and the other 28 are parked.

The hub is less than half full in one sense and three quarters full in another. Its 27 terminals have eight
ports each, so 216 fibers arrive on the distribution side, although only 132 lead to a home today.
The picture shows those in use. **Count the fibers that arrive, not the homes that are lit**, when
you choose a cabinet:

```pycon
>>> # Each terminal takes eight fibers, used or not
>>> fibers = 8 * sum(1 for fat in net.fats if fat.fdh == "FDH-1")
>>> fibers, round(100 * fibers / hub.type.distribution_ports)
(216, 75)
```

## Which fiber goes where

A fiber is known by two colors: its tube's and its own. The same twelve colors serve both, in the
same order, so fiber 1 is the blue one in the blue tube. The design numbers every fiber in every
cable, and a splice plan follows:

```pycon
>>> from ictdesign.cabling.splices import splice_diagram
>>> from ictdesign.network.pon.ftth_osp import to_site_pon
>>> from ictdesign.network.pon.osp import splice_plans
>>> # Turn the design into a site, to plan its splices
>>> site, pon = to_site_pon(net)
>>> plans = splice_plans(site, pon)
>>> d = splice_diagram(plans["SC-1"])
```

<!-- output: d as splice-case.svg -->
![The splices in case SC-1: fibers 1 to 5 of the first feeder go on to one hub and fibers 6 to 10 to another](images/splice-case.svg)

Five fibers go on to one hub and five to the other. The cables here have 72 fibers, where [the
schedule](network.md) asked for 12. In a duct the library uses nothing smaller: the digging costs far more than the
glass, and 60 dark fibers are ready for what comes later.

## How many splices

```pycon
>>> from ictdesign.network.pon.ftth import bom
>>> # Splices in the whole network
>>> next(row for row in bom(net) if row[0] == "Fusion splice")
('Fusion splice', 'Fusion splice with protection sleeve', 2828, 'each')
```

That is more than five for every home, and most of them are in the hubs and at the terminals. Each is a few
minutes of careful work, so splices are a large share of the labor. Hubs and terminals that arrive
with tails already fitted save many of them.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
