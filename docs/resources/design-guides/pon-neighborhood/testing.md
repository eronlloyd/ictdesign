# Testing

Glass doesn't report its own faults. Before the first customer is connected, two instruments confirm
that the network is what the design says: a power meter for how much light arrives, and an OTDR for
where it is lost.

## The power meter

A light source at the OLT end and a meter at the home end give one number for the whole path. The
design says how high that number may be. For the farthest home:

```pycon
>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.network.pon.testing import acceptance, otdr_events, power_meter_limits
>>> from ictdesign.spaces.towns import town
>>> # What a power meter should read at one home
>>> net = design(town(500, seed=0), pon_class="xgs-pon-n1")
>>> port = net.odns["FDH-4/S5"]
>>> limits = power_meter_limits(port)
>>> limits["ONT-P-0418"]
{1270: 22.96, 1310: 22.84, 1490: 22.65, 1550: 22.61, 1577: 22.65}
```

The limits are the losses of [the budget](loss-budget.md), without the margin, which is for the
years to come. A new path that already uses the margin has a fault. Test at 1310 and 1550 nm, which most
instruments have, and at 1270 and 1577 nm if yours can.

`acceptance` compares the readings with their limits. Here are four homes, one with a dirty
connector:

```pycon
>>> # Made-up readings for four homes, then 3.2 dB too much loss on one
>>> readings = {name: {1310: limits[name][1310] - 1.5} for name in list(limits)[:4]}
>>> bad = list(readings)[2]
>>> readings[bad][1310] += 3.2
>>> for problem in acceptance(port, readings):
...     if problem.kind == "loss":
...         print(problem.message)
ONT-P-0411 at 1310 nm reads 24.49 dB, over its limit of 22.79 dB.
```

For the homes it has no reading for, it reports that too, so nothing is forgotten.

## The OTDR

An optical time-domain reflectometer sends a pulse into the fiber and listens to what comes back. It
draws loss against distance, so it can say *where* the fault is. In a PON, the direction matters.

**From the home**, there is one path back to the OLT, and it reads like any other fiber:

```pycon
>>> # What an OTDR sees from the home, then from the central office
>>> for event in otdr_events(port, "ONT-P-0418", side="ont", wavelength_nm=1625).events:
...     print(f"{event.position_m:7.1f} m  {event.kind:9} {event.loss_db:5.1f} dB")
    0.0 m  launch      0.0 dB
 1123.3 m  splitter   18.5 dB
 1837.6 m  end         0.0 dB
```

**From the central office**, the pulse divides at the splitter, and the light comes back from all 23
homes at once:

```pycon
>>> for event in otdr_events(port, "ONT-P-0418", side="olt", wavelength_nm=1625).events:
...     print(
...         f"{event.position_m:7.1f} m  {event.kind:9} {event.loss_db:5.1f} dB, "
...         f"{event.branches} branch(es)"
...     )
    0.0 m  launch      0.0 dB, 1 branch(es)
  714.3 m  splitter   11.7 dB, 1 branch(es)
 1837.6 m  end         0.0 dB, 23 branch(es)
```

The splitter seems to lose much less, and everything past it is 23 fibers on top of each other. So
test each finished path **from the home toward the central office**. From the office, the OTDR is good
for the feeder only.

The 1625 nm in this example isn't used by XGS-PON or G-PON. With a filter, an OTDR can test at that
wavelength while the other homes on the splitter stay in service.

## In what order

1. **Each reel** when it arrives, before it is pulled or lashed. A fault found now is the supplier's.
2. **Each splice** as it is made, from the splicing machine's own estimate.
3. **The feeder**, from the central office to the hub, with the OTDR.
4. **Each terminal port**, from the terminal through the splitter to the central office. All the
   ports, and not only those with a customer.
5. **Each home** on the day it is connected, with a PON power meter, and then the ONT's own reading.

Clean and inspect every connector before each of these. A dirty one is the most common fault, and it
spreads its dirt to the next.

Keep the results with the map. When a home fails in five years, the first question is what it was on
the day it was built.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
