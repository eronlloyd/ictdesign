# The loss budget

Every part of the path takes some of the light. The budget adds up what is lost between the OLT and
each home, and checks it against what the equipment can work with. In XGS-PON class N1, the loss must
lie **between 14 and 29 dB**. Both ends of that range matter.

## The farthest home

```pycon
>>> from ictdesign.network.pon.ftth import design
>>> from ictdesign.spaces.towns import town
>>> net = design(town(500, seed=0), pon_class="xgs-pon-n1")
>>> # The loss to every home, then the worst of them
>>> budgets = net.budgets()
>>> worst = max(budgets.values(), key=lambda b: b.downstream.max_loss_db)
>>> worst.ont, round(worst.length_m), round(worst.downstream.max_loss_db, 1)
('ONT-P-0418', 1838, 22.7)
```

It is on the fifth splitter of the fourth hub, 1.8 km from the OLT. A **loss ladder** shows where the
light goes on that path:

```pycon
>>> from ictdesign.network.pon.ftth_osp import to_site_pon
>>> from ictdesign.network.pon.osp_views import loss_ladder
>>> # Draw the loss to that home, step by step
>>> site, pon = to_site_pon(net)
>>> d = loss_ladder(site, pon, worst.ont)
```

<!-- output: d as loss-ladder.svg -->
![The loss along the path to the farthest home: small steps for connectors, splices and fiber, and one step of 17.5 dB at the splitter, 22.65 dB in all inside the band from 14 to 29 dB](images/loss-ladder.svg)

One step is much larger than all the others. The splitter takes 17.5 dB, and nearly 2 km of fiber
takes half a decibel. The dashed line 3 dB inside the limit is a **margin** to keep for the repairs
and the aging of the next decades. The path works anywhere in the band, and keeps its margin above
that line.

## Every home

```pycon
>>> from ictdesign.network.pon.ftth_views import loss_chart
>>> d = loss_chart(net, budgets)
```

<!-- output: d as loss-chart.svg -->
![How many homes lose how much, downstream and upstream: all 500 lie between 22 and 23 dB](images/loss-chart.svg)

All 500 homes are within one decibel of each other, near or far, because they all pass the same kind
of splitter. The two directions differ a little, since fiber loses more at 1270 nm than at 1577 nm:

```pycon
>>> # The smallest margins, down to the homes and up from them
>>> down = min(b.downstream.sensitivity_margin_db for b in budgets.values())
>>> up = min(b.upstream.sensitivity_margin_db for b in budgets.values())
>>> round(down, 1), round(up, 1)
(6.3, 6.0)
```

About 6 dB is left in the weaker direction: the 3 dB to keep, and 3 dB more.

## Too much light

Those figures take every part at its worst. Suppose instead that every part is as good as it can be.
The splitter may lose as little as 13.3 dB, and for the nearest homes the rest is almost nothing.
That is below 14 dB, and the receiver may be overloaded:

```pycon
>>> # Without attenuators, the nearest homes get too much light
>>> bare = design(town(500, seed=0), pon_class="xgs-pon-n1", attenuators=())
>>> problems = bare.check()
>>> len(problems)
500
>>> print(problems[0].message)
ONT-P-0242: The path can lose as little as 13.3 dB, under the class minimum of 14 dB: add an attenuator. Downstream at 1577 nm: the ONU may see -8.3 dBm, 0.7 dB over its overload. Upstream at 1270 nm: the OLT may see -4.3 dBm, 0.7 dB over its overload.
```

The answer is a piece of dark glass. A fixed **attenuator** of 1 dB at each OLT port puts the least
loss above the limit and takes only 1 dB of the margin at the other end:

```pycon
>>> # The attenuators the design chose
>>> {s.attenuator_db for s in net.splitters}
{1.0}
>>> # The least loss is now enough, and the check finds nothing
>>> round(min(b.min_loss_db for b in budgets.values()), 1), net.check()
(14.3, [])
```

The empty list means that all 500 homes pass, in both directions, with the best parts and the worst.

This is the strict way to count, and it is this guide's choice. Many operators install no attenuators
and measure the light at each home instead. Then the figure to watch is the ONT's reading on the day
it is connected.

## Reflections

Light that reflects from connectors travels back to the OLT and disturbs it. The class asks that the
returned light be at least 32 dB weaker than what was sent. For the longest splitter:

```pycon
>>> from ictdesign.network.pon import odn_return_loss
>>> # Light reflected back to the central office
>>> longest = net.splitters[-1]
>>> back = odn_return_loss(net.odns[longest.name].graph, longest.olt_port, pon_class="xgs-pon-n1")
>>> round(back.from_olt_db, 1), back.min_orl_db
(41.7, 32.0)
```

It passes easily, and angled connectors are why.

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The town in it is fictional.
