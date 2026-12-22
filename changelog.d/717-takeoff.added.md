`ictdesign.takeoff`: recreate a room from a bare vector PDF as native objects, a prototype (#717).
`recreate` finds racks from one example of their symbol by its lines (`detect`, with a `Detector`
protocol for others), settles the view's scale from its text, dimensions, graphic scale and known
footprints (`scale`), and gives a `Layout` with its door, objects to keep clear of and notes of
what was assumed. `clearance.clear` measures the clear distance in front of and behind every rack
of any layout as met, missed or unknown, `markup` writes the findings on the sheet, `strip` takes
layers, names and the part map out of a PDF, and `revit_sheet` draws a synthetic sheet in the style
of a Revit export with a known answer for `score`. Tested on synthetic sheets only. How-to:
*Recreate a drawing from a PDF*.
