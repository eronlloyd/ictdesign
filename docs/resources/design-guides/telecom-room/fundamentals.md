# Telecommunications room fundamentals

Almost every cable on an office floor ends in one small room. This page explains why that room
exists and what it has to do. The next two cover [the key components](components.md) and [the floor as
a building block](building-block.md).

## What a telecommunications room is

A telecommunications room, or TR, is where a floor's cabling meets the building's network. Three
things come together in it:

- **The horizontal cabling**: one cable from the room to every outlet on the floor.
- **The backbone**: a few fibers up the building, from the main equipment room to this one.
- **The access switches**: they join the two, and send power to phones and access points.

![A section through a five-story building: the entrance and equipment room at the bottom, two risers up through a telecommunications room on each floor, and horizontal cables from each room to the desks](images/building-section.svg)

The rooms stand one above the other, so that the backbone runs straight up. The room at the bottom also
takes in the cables of the service providers.

## Every outlet has its own cable

The cabling is a **star**. Each outlet has a cable of its own, which runs to the TR with no splice and
no branch. It uses more cable than a chain from desk to desk, and it is worth it:

- a fault on one cable stops one outlet, not a row of them
- any outlet can become anything, a phone, a camera or an access point, by moving one cord in the TR
- the cable outlives several generations of the equipment on its ends

So the cabling is designed for the floor, not for who sits there on the first day.

## Ninety meters

Twisted-pair Ethernet is specified over a **channel** of up to 100 m. The part fixed in the building,
from the patch panel to the outlet, is the **permanent link**, and it may take 90 m. The other 10 m are
for the cords at both ends.

![The channel from switch to desk: a patch cord, the patch panel, up to 90 m of permanent link, the outlet and a cord to the computer; 100 m in all](images/channel.svg)

```pycon
>>> from ictdesign.cabling.horizontal import link_rules
>>> # The longest permanent link the standard allows
>>> rules = link_rules()
>>> rules.max_permanent_link_m
90
```

That is a length of cable, not a distance on the plan. Cable runs along corridors, up into the ceiling
and down again, so a desk 50 m away in a straight line can be out of reach. **The 90 m is what puts a TR
on every floor**, near the middle of what it serves.

## How much floor one room serves

The common rule, from ANSI/TIA-569, is one room per floor and at least one for each 1,000 m² of space
served. The size of the room follows from the floor area:

```pycon
>>> from ictdesign.spaces.sizing import tr_sizes
>>> # The room each served area asks for
>>> for size in tr_sizes():
...     print(
...         f"up to {size.max_served_m2:5,.0f} m²: {size.width_mm / 1000} m x {size.depth_mm / 1000} m"
...     )
up to   500 m²: 3.0 m x 2.2 m
up to   800 m²: 3.0 m x 2.8 m
up to 1,000 m²: 3.0 m x 3.4 m
```

These are least sizes, as published specifications give them. Check them in the edition your project
names.

## What the room must be

| It must | Because |
| --- | --- |
| Be used for nothing else | Mops, paper and water heaters are what damages the cabling |
| Stand in line with the rooms above and below | The backbone then needs no detour |
| Have a door that locks, and opens outward | It protects every connection, and the door takes no floor space |
| Have cooling day and night | The switches run when the office is empty |
| Have its own circuits and a bonding busbar | A fault elsewhere should not take the floor down |
| Keep water pipes out | One leak over the rack ends the working day for everyone |

## The words you will meet

| Word | Meaning |
| --- | --- |
| TR | Telecommunications room, once called a telecom closet or IDF |
| ER | Equipment room, for the building's core equipment, once called the MDF |
| Horizontal cabling | The cables from the TR to the outlets of its floor |
| Backbone | The cables between the rooms of a building |
| Outlet | The faceplate at the desk, wall or ceiling, with one or more jacks |
| Permanent link | Panel to outlet, at most 90 m, tested once and left alone |
| Channel | The permanent link with its cords, at most 100 m |
| PoE | Power over Ethernet: the switch powers the device over its data cable |
| MDF, IDF | Older names for the ER and the TR, still common on drawings |

---

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide. The building in it is fictional.
