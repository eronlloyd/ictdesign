# Basket

Welded steel wire, bent into a trough. A basket weighs little and is shaped on site: an installer cuts wires
with a bolt cutter and bends the tray into a turn, a tee or a step. That makes it the quickest tray for data
cables, and the one whose quality depends most on who installs it.

```python
from ictdesign.ifc.model import ifc_model
from ictdesign.ifc.view import model_view
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

# One short length of 12 in basket, 2.6 m up
room = Layout(Floor("Basket", rect(0, 0, 2800, 1200), ceiling_mm=3200))
room.pathways.append(
    Pathway("T-2", ((200, 600), (2600, 600)), product="generic:basket-12x4", elevation_mm=2600)
)
# A 3D view, without the room itself or labels
model = ifc_model(room, detail="fine")
model.spaces = []
d = model_view(model, azimuth_deg=30, elevation_deg=35, labels=False)
```

<!-- output: d as basket.svg -->
![A length of basket tray, 12 in wide, every wire of its 2 by 4 in mesh drawn, on hung struts](images/basket.svg)

## Use it for

- **Horizontal cabling** in corridors, on the way from the telecommunications room.
- **Over and under racks** in smaller rooms, and under raised floors.
- **Crowded ceilings**, where the route will change to miss a duct nobody drew.
- **Small additions**, where a few lengths and a bag of splices do the whole job.

## Its strength falls fast with the span

A basket has no rails, so the mesh is the beam. Makers' ratings differ widely, too. For a 12 in basket 4 in deep,
Eaton gives 108 lb/ft (161 kg/m) on supports 5 ft apart and 42 lb/ft (63 kg/m) at 8 ft. Legrand gives about
61 daN/m (62 kg/m) at 1.5 m, near 5 ft, for one of its own of nearly that size. They test by different
standards, so the two can't be compared directly. The library starts from the lower and reduces it for a
longer span:

```pycon
>>> from ictdesign.pathways.tray import basket_rating, rating_at_span
>>> from ictdesign.units import ft_to_m, in_to_mm
>>> # The rating at the maker's span, worked out for other spans
>>> rated = basket_rating(in_to_mm(12))
>>> for span_ft in (5, 6, 8):
...     kg = rating_at_span(rated.rating_kg_per_m, rated.rating_span_m, ft_to_m(span_ft))
...     print(f"{span_ft} ft: {kg:.0f} kg/m")
5 ft: 60 kg/m
6 ft: 42 kg/m
8 ft: 24 kg/m
```

Hang it every 5 ft (1.5 m) unless the maker's table for that exact tray allows more.

## Watch for

- **Site-made turns.** A tight one cuts into cables, and a cut wire left sharp does too. Ask for a **sweep**
  with a radius for the largest cable, and for supports close on both sides of it.
- **Pressure.** Deep bundles press on the wires below. A liner or a flat insert spreads it, and fiber needs a
  smooth one.
- **Edges.** Take cables out over a clip-on waterfall and never over bare wire.
- **Grounding.** A basket is an equipment grounding conductor only if it is listed as one and joined with the
  splices it was listed with.

---

Sources: Eaton, *B-Line series Cable Tray Systems* (CA302006EN), section D and p. D-4; Legrand, *Cablofil*
catalog and installation guide; [`data/basket_loads.toml`](../../../../reference/data/basket_loads.md).

The figures cited here come from makers' published documents and are still to be validated: check them against
the product you buy and the code your project follows.

© 2026 ictdesign.dev · CC BY 4.0. This is an independent guide.
