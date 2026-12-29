---
index: 173
group: "Wireless"
summary: "read survey readings from a CSV, compare them with the predicted coverage, find the wall the plan got wrong, calibrate the prediction and fix the gap it shows."
---

# Calibrate a Wi-Fi prediction with a survey

A coverage prediction is only as good as the walls you told it about. A short survey on site tells
you how far off it is, and often why. This guide reads the readings from a CSV file, compares them
with the plan, corrects a wrong wall, then calibrates the map with
[`network.wireless.coverage`](../reference/network/wireless/coverage.md). It follows
[Count, channel and power a floor's Wi-Fi access points](wifi-floor.md).

!!! warning "Invented readings"

    The floor and its readings are made up for this guide. The access point type is a generic row
    marked needs validation. Use your own survey and your maker's data sheet.

## The prediction

Level 2 is 42 by 18 m with two access points. An old drawing shows a plasterboard wall 28 m along,
and we want −67 dBm at 5 GHz everywhere:

```pycon
>>> from ictdesign.network.wireless.materials import Wall
>>> from ictdesign.network.wireless.wifi import AccessPoint, coverage
>>> from ictdesign.spaces.floor import Floor, Layout, rect
>>> # The floor and its two access points
>>> floor = Layout(Floor("Level 2", rect(0, 0, 42000, 18000)))
>>> floor.devices += [
...     AccessPoint("AP-1", 7000, 9000, type="wifi6e-tri-band"),
...     AccessPoint("AP-2", 21000, 9000, type="wifi6e-tri-band"),
... ]
>>> # The one wall on the drawing
>>> drawn = [Wall((28000, 0), (28000, 18000), "plasterboard", 0.026)]
>>> # What the signal should be
>>> predicted = coverage(floor, "5 GHz", walls=drawn)
>>> # The share of the floor at -67 dBm or better
>>> predicted.share(-67.0)
1.0
```

On paper the floor is covered.

## Read the survey

Your survey tool can usually export each reading with its place on the plan. Ours has meters from
the plan's corner and the level in dBm. Here the file is text in the example. With a file of your
own, use `open("survey.csv", newline="")` in place of `io.StringIO(survey)`:

```pycon
>>> import csv, io
>>> # What was measured: place and signal
>>> survey = """x_m,y_m,dbm
... 3,3,-47
... 10,15,-44
... 14,5,-48
... 17,13,-43
... 20,3,-44
... 25,15,-44
... 27,6,-42
... 29,10,-66
... 30,4,-72
... 31,14,-70
... 34,9,-73
... 37,3,-76
... 38,15,-76
... 41,8,-76
... """
>>> # Read each line, in millimeters
>>> readings = [
...     (float(row["x_m"]) * 1000, float(row["y_m"]) * 1000, float(row["dbm"]))
...     for row in csv.DictReader(io.StringIO(survey))
... ]
>>> # How many, and the first one
>>> len(readings), readings[0]
(14, (3000.0, 3000.0, -47.0))
```

The library works in millimeters on the plan, so the meters are multiplied by 1,000. Survey the
band you predicted, and measure at the height you predicted for, which is 1 m unless you set
`rx_height_m`.

## Compare before you calibrate

[`calibrate`](../reference/network/wireless/coverage.md) compares each reading with the cell it
falls in. It gives the average difference and how much spread is left once that is taken out:

```pycon
>>> from ictdesign.network.wireless.coverage import calibrate
>>> # Compare the prediction with the readings
>>> first = calibrate(predicted, readings)
>>> # Points, average difference, and how much it varies
>>> first.points, round(first.offset_db, 1), round(first.rms_db, 1)
(14, -13.9, 10.0)
```

A spread of 10 dB is a warning. One offset can't describe this floor, so look at where the
differences are:

```pycon
>>> # The difference at one point
>>> def difference_db(cov, reading):
...     x_mm, y_mm, dbm = reading
...     return round(dbm - cov.at(x_mm, y_mm).dbm)
>>> # West of the wall it is close
>>> [difference_db(predicted, r) for r in readings if r[0] < 28000]
[-5, -4, -6, -4, -4, -4, -2]
>>> # East of it, far off: the wall is stronger than drawn
>>> [difference_db(predicted, r) for r in readings if r[0] > 28000]
[-22, -25, -23, -24, -24, -24, -23]
```

On the plan, the pattern is hard to miss:

```pycon
>>> from ictdesign.draw import Circle, Text
>>> from ictdesign.network.wireless.heatmap import heat_map
>>> from ictdesign.network.wireless.placement import PlacedAntenna, Placement
>>> # A map with those differences written on it
>>> def survey_map(cov, walls, title):
...     tags = Placement(tuple(PlacedAntenna(a.tag, a.x_mm, a.y_mm) for a in floor.devices))
...     d = heat_map(
...         cov, floor.floor.outline, threshold_dbm=-67, walls=walls, placement=tags, title=title
...     )
...     for r in readings:
...         d.add(Circle(r[0], r[1], 150, fill="#000000", layer="notes"))
...         words = f"{difference_db(cov, r):+d} dB"
...         d.add(Text(r[0], r[1] - 700, words, 600, halo="#ffffff", layer="notes"))
...     return d
>>> # Draw the prediction as it stands
>>> before = survey_map(predicted, drawn, "Level 2 as drawn, 5 GHz, with measured minus predicted")
```

<!-- output: before as wifi-survey-before.svg -->
![Level 2 predicted from the old drawing: every cell is over −67 dBm, the readings left of the wall are 2 to 6 dB under the prediction and those right of it 22 to 25 dB under](images/wifi-survey-before.svg)

## Correct the wall

Everything past the wall is about 20 dB weaker than the rest. That is far more than plasterboard
takes, so go and look at it. This one turns out to be 150 mm of concrete:

```pycon
>>> # What if the wall is concrete?
>>> built = [Wall((28000, 0), (28000, 18000), "concrete", 0.15)]
>>> # Loss through the drawn wall, and through this one
>>> drawn[0].loss_db_at(5500), built[0].loss_db_at(5500)
(1.97, 20.24)
>>> # Predict again
>>> corrected = coverage(floor, "5 GHz", walls=built)
>>> # and compare again
>>> cal = calibrate(corrected, readings)
>>> # Now it varies very little
>>> round(cal.offset_db, 1), round(cal.rms_db, 1)
(-4.8, 1.3)
```

With the right wall, the spread falls from 10 dB to 1.3 dB. What is left is an even 5 dB, which
could be the survey device's antenna or furniture that no plan shows. An offset is made for that.

!!! tip "Correct first, calibrate second"

    If you apply the first calibration, the map gets 14 dB worse near the access points and stays too
    good behind the wall. A large spread means that something on the plan is wrong. Find it before you
    calibrate.

## Calibrate the map

`calibrated` moves every cell by the offset. With ten readings or more it also takes the fade
margin's spread from the survey, never under 3 dB, in place of the model's own:

```pycon
>>> # Take the last few dB into account
>>> calibrated = corrected.calibrated(cal)
>>> # The prediction is more certain now
>>> calibrated.sigma_from, calibrated.cells[0].sigma_db, corrected.cells[0].sigma_db
('calibration', 3.0, 8.0)
>>> # The coverage people really have
>>> calibrated.share(-67.0), calibrated.share(-67.0, reliability=0.9)
(0.67, 0.67)
>>> # Draw the corrected map
>>> after = survey_map(calibrated, built, "Level 2 as built and calibrated, 5 GHz")
```

<!-- output: after as wifi-survey-after.svg -->
![The calibrated map: all but a sliver right of the concrete wall is under −67 dBm, and every reading is within 3 dB of the map](images/wifi-survey-after.svg)

A third of the floor misses the target, and the first map had shown none of it.

## Fix the gap

Try a third access point behind the wall, and give its prediction the same calibration:

```pycon
>>> # Add an access point behind the wall
>>> floor.devices.append(AccessPoint("AP-3", 35000, 9000, type="wifi6e-tri-band"))
>>> fixed = coverage(floor, "5 GHz", walls=built).calibrated(cal)
>>> # Now it covers the whole floor
>>> fixed.share(-67.0, reliability=0.9)
1.0
```

The offset comes from this floor, this band and this survey device. Don't carry it to another
building. Once the access point is up, take a few readings behind the wall to confirm it.

## Learn more

- [Count, channel and power a floor's Wi-Fi access points](wifi-floor.md): the design that comes
  before the survey
- [Work an indoor RF link budget](rf-link-budget.md): the path and wall losses behind the map
- [Design a public safety DAS on one floor](public-safety-das.md): the same grid for a DAS, which
  calibrates the same way
