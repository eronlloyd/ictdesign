"""Taking a drawing back to a model: read another firm's vector PDF, find the objects on it,
measure them and recreate them as native ones to check (#717, first prototype).

* ``page``: a page as bare linework and words, and ``strip``, which makes one of our own PDFs
  that bare;
* ``detect``: objects found by vector signature from one example of each symbol, and the
  ``Detector`` protocol a trained model would meet;
* ``scale``: the view's scale, settled from its scale text, dimensions, graphic scale and
  objects of known size;
* ``trays``: straight ladder trays overhead, from their dashed rails and rungs;
* ``elevations``: how high the racks are, from their elevation on the same sheet;
* ``recreate``: the room, racks, objects, trays and doors as a ``spaces.floor.Layout``, and its
  findings as markups;
* ``clearance``: the clear distance in front of and behind each rack, on any layout;
* ``revit``: synthetic sheets in the style of a Revit export, with their answer;
* ``autocad``: the same for a sheet drafted in AutoCAD, with solid walls and symmetric racks;
* ``score``: a takeoff held against that answer.

Everything found on a drawing carries a confidence, and what is found wrong with it is a warning
until a person confirms the objects. Needs ``ictdesign[pdf,markups]``.
"""

from . import clearance, detect, elevations, page, scale, trays
from .autocad import autocad_sheet
from .detect import Detection, Detector, Example, SignatureDetector, TakeoffError
from .page import read_sheet, strip
from .recreate import Quantity, Takeoff, markup, recreate
from .revit import revit_sheet
from .score import score

__all__ = ["Detection", "Detector", "Example", "Quantity", "SignatureDetector", "Takeoff",
           "TakeoffError", "autocad_sheet", "clearance", "detect", "elevations", "markup", "page",
           "read_sheet", "recreate", "revit_sheet", "scale", "score", "strip", "trays"]  # fmt: skip
