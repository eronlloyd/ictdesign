"""One TOML file for a hall to plan: its room, its rules and what goes in it (#980, #994).

The file (``format = "ictdesign.hall-layout"``) says all that ``planning.floor.search`` and
``planning.floor.advice`` ask for:

* ``rules``: the rule file beside it (``planning.floor.rules``);
* ``[room]``: a building model to read (``ifc``, and the ``space`` of a building with several
  rooms), one room of it read before and written down (``saved``), so that the model needn't be
  there, or a made-up room with its doors while there is no model: its size, or its corners
  (``outline``) when it isn't a rectangle, and its columns, or the longest span to estimate them
  from (``column_grid``, ``planning.floor.columns``);
* ``[pods]``: what an SU, a pod and an MDA are made of;
* ``[[block]]``: each kind of pod, when the hall mixes several, with its own cabinet and how many of
  it to place (``planning.floor.mixed``), and ``[[block_rule]]``: which of them stand together or
  apart, or only in some rows. ``[pods]`` then has only the MDAs;
* ``[[assembly]]``: each cable assembly, as the line that describes it (``cabling.build``), and the
  stock lengths it comes in, for the bill of materials (``planning.floor.cable_bom``);
* ``[[cable]]``: which cabinets send how many of them to which, and in which ``fabric`` when the
  hall has several (``planning.floor.fabrics``);
* ``fabric_maps``: files beside it, each with the assemblies and cables of one fabric
  (``format = "ictdesign.fabric-map"``), so that several halls can share them;
* ``[[scenario]]``: a name for some fabrics turned on together. The search plans for all of them,
  or for the one ``scenario`` of ``[search]``;
* ``[[joint]]``: an expansion joint of the building that goes across the hall, or what a joint found
  in the building model leaves out (``planning.floor.hall_joints``);
* ``[containment]``: whether the hot or the cold aisles are closed, and how
  (``spaces.containment``); leave it out and none are;
* ``[doors]``: what each door is for, who may use it, and which walls should have none
  (``planning.floor.doors``); the room has their places;
* ``[doors.check_in]``: the doors the check-in door may be, or a new one, for the search to choose
  (``planning.floor.check_in``);
* ``[security]``: the hardware, locks and readers of the doors, and the controller they are wired to
  (``planning.floor.door_security``); leave it out and nothing says how they are secured;
* ``[equipment]``: what has to get from which doors to every cabinet
  (``planning.floor.equipment``);
* ``[way_in]``: the dock's doors, to find the way from there to the hall through the rest of its
  building (``planning.floor.way_in``); leave it out and equipment starts at the hall's own doors;
* ``[grid]``: the floor's tiles, and ``[[area]]``: each area of the floor kept free of cabinets, by
  its tiles, by a corner and a size, or by a size and the door it is near
  (``planning.floor.areas``);
* ``[distribution]``: which distribution area (MDA, IDA, HDA, ZDA or EDA) each kind of rack is in,
  which rows each area may stand in, and where an MDA is fixed
  (``planning.floor.distribution``);
* ``[racking]``: racking that stands on the floor to carry the trays and frame the closed aisles
  (``planning.floor.racking``); leave it out and they hang from the building;
* ``[ceiling]``: makers' structural ceilings to try the hung trays' load on
  (``supports.makers_grids``);
* ``[raised_floor]``: the raised floor the cabinets stand on, its panel and what each kind of
  cabinet weighs when full (``planning.floor.raised``); its tiles are those of ``[grid]``. Leave it
  out and they stand on the slab. Every height in the file is over the raised floor;
* ``[underfloor]``: which cables run under that floor and which stay overhead, the airflow panels
  for the cabinets' heat, and the bonding grid (``planning.floor.underfloor``); leave it out and
  there is nothing under the floor;
* ``[structure]``: the kind of slab, the structural engineer's ratings, what the cabinets weigh when
  full and the other loads on the building (``planning.floor.structure``); leave it out and the
  structural loads aren't checked;
* ``[cameras]``: security cameras at the doors and over the floor, and what they must do
  (``planning.floor.cameras``); leave it out and there are none;
* ``[wireless]``: Wi-Fi access points, and how strong the signal must be over the floor
  (``planning.floor.hall_wifi``); leave it out and there are none;
* ``[lights]``: lights, and how bright each aisle and corridor must be (``planning.floor.lights``);
  leave it out and there are none;
* ``[buildout]``: the phases the hall opens in, each with its pods (``planning.floor.phases``);
  leave it out and it opens all at once;
* ``[power]``: what the cabinets draw and how the hall is fed and cooled, with places kept in every
  pod for its cooling units, and ``[[service]]``: each busway, DC busbar, power tray or coolant pipe
  over the rows (``planning.floor.hall_services``); leave both out and there are none;
* ``[sheets]``: the paper and what the title blocks say of the drawing set, with each
  ``[[sheets.revision]]`` it was issued at (``planning.floor.hall_set``); leave it out and the set
  is on A1 in the hall's name;
* ``[[confirmed]]``: a value the plan uses that somebody has agreed to: what it is, the value, by
  whom and on which day (``planning.floor.assumptions``);
* ``[template]``: a layout that was saved before, to keep in place of a search: its rows, pods and
  MDAs, or its rows alone (``planning.floor.layout_template``);
* ``cabinet``: the cabinet in every place, by its slug in ``data/racks.toml``, or by its size
  (``{ width_mm = 800, depth_mm = 1200, height_mm = 2200 }``);
* ``[trays]`` and ``[search]``: what differs from the usual.

A file may hold only what differs from another, which it ``extends``
(``planning.floor.hall_source``).

``load`` reads it, and ``HallFile.request`` gives the arguments of a search:
``search(**load("hall.toml").request())``. ``ictutils hall-plan`` does the same from a command
line. The how-to guide
[Plan a hall from one command](https://www.ictdesign.dev/howto/plan-a-hall/) uses it.

>>> hall = example()
>>> hall.pods.sus, [a.name for a in hall.assembly], hall.room.assumed
(8, ['MPO cord', 'MPO trunk'], True)
>>> request = hall.request()
>>> len(request["room"].floor.keepouts), request["cables"][0].quantity
(5, 72)
"""

from __future__ import annotations

import tomllib
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from fnmatch import fnmatchcase
from functools import lru_cache, partial
from glob import escape
from importlib import resources
from pathlib import Path
from string import ascii_uppercase
from typing import TYPE_CHECKING, Any, Literal

from ..._reading import toml
from ...cabling.build import parse
from ...draw.store import Revision
from ...errors import ICTDesignError
from ...geometry.plan import bounding_box
from ...pathways.grids import hung_from
from ...precision import round_down, within
from ...problems import Problem
from ...routing.tray_records import StudyAssembly
from ...routing.tray_study import TrayAssembly
from ...serialize import SerializationError, decode
from ...serialize import load as read_record
from ...spaces.building_joints import sure_joints
from ...spaces.containment import check_containment, close_aisles, closures, uneven_rows
from ...spaces.floor import Floor, Keepout, Layout, Structure, rect
from ...spaces.hall import check_heights
from ...spaces.rack_views import frame
from ...spaces.racks import (
    FRAME_ALLOWANCE_MM,
    RACK_UNIT_MM,
    Rack,
    RackType,
    rack_height,
    rack_type,
    roof_openings,
)
from ...supports.makers_grids import GridCheck, Hung, choose
from ...supports.strut import SupportError
from .areas import FloorGrid, Length, ReservedArea, _mm, check_areas, place_near, reserve
from .assumptions import CONFIRMED, Confirmed, confirm_power, given_fields, marked
from .cameras import CameraNeeds, CameraPlan, place_cameras
from .check_in import CheckInChoice, HallCheckIn
from .columns import HallColumnGrid, column_grid, columns_in, settle
from .distribution import AreaRule, AreaRules, MdaPlace
from .door_security import DoorSecurity, SecuredHall, secure
from .doors import DoorLimits, DoorUse, Wall, check_doors, with_uses
from .equipment import EquipmentRoutes, Load, equipment_routes
from .fabrics import ALL, Scenario
from .hall_joints import HallJoint, _over, with_joints
from .hall_services import (
    KEPT,
    SPARE_POSITIONS,
    HallPower,
    HallService,
    OverRows,
    Served,
    pod_cabinets,
    serve,
)
from .hall_source import Source, lines_of, read_source, where
from .hall_wifi import WirelessNeeds, WirelessPlan, place_access_points
from .layout_template import Keep, LayoutTemplate
from .lights import LightNeeds, LightPlan, place_lights
from .mixed import BlockRule, PodBlock, mixed
from .outline import check_walls
from .phases import HallBuildout
from .pod_cables import PodCable, _known
from .pod_fit import fit_pods
from .pods import PodPlan, PodRacks, PodTrays
from .racking import HallRacking, RackingFit, best_racking
from .raised import HallRaisedFloor, RaisedHall, _floor, check_raised
from .rows import Room, Spacing
from .rules import RuleError, RuleSet, _take
from .rules import load as load_rules
from .search import OF_LAYOUT, sizes, starts
from .structure import HallStructure, check_structure
from .underfloor import HallUnderfloor, UnderfloorHall, _tiers, check_under
from .way_in import ASSUMED, HallWayIn, HallWays, hall_ways

if TYPE_CHECKING:
    from ..power_cooling import Gear
    from ..structural_loads import FloorRatings, HallLoads
    from .building_ways import BuildingFloor
    from .pod_cables import PodCabling

__all__ = ["FORMAT", "MAP_FORMAT", "SCHEMA", "FabricMap", "HallAssembly", "HallBlock",
           "HallCabinet", "HallCable", "HallCeiling", "HallContainment", "HallDistribution",
           "HallDoors", "HallEquipment", "HallFile", "HallGrid", "HallMda", "HallPods", "HallRoom",
           "HallSearch", "HallTemplateFile", "HallThing", "example",
           "example_texts", "load", "load_map", "loads", "write_example"]  # fmt: skip

FORMAT = "ictdesign.hall-layout"
MAP_FORMAT = "ictdesign.fabric-map"
SCHEMA = 1
EXAMPLES = ("hall.toml", "rules.toml")
NAMES_FILES = (
    "rules",
    "fabric_maps",
    "room.ifc",
    "room.saved",
    "template.layout",
)  # the fields that name other files
_NOT_SAID = {"folder": "where it stands", "given": "what it has", "files": "where it is from",
             "places": "where each value is"}  # fmt: skip


@dataclass(frozen=True, slots=True)
class HallThing:
    """A column or a door of a made-up room: its ``name`` and its box, from the room's north-west
    corner. A door's box is the opening in its wall, and ``height_mm`` how high it is, if known."""

    name: str
    x_mm: float
    y_mm: float
    width_mm: float
    depth_mm: float
    height_mm: float | None = None


@dataclass(frozen=True, slots=True)
class HallCabinet:
    """A cabinet by its size, when ``data/racks.toml`` has none like it: every place in the hall's
    rows is ``width_mm`` wide and ``depth_mm`` deep, and the cabinets are ``height_mm`` high."""

    width_mm: float
    depth_mm: float
    height_mm: float

    def __post_init__(self) -> None:
        for name in ("width_mm", "depth_mm"):
            v = getattr(self, name)
            if not 300 <= v <= 3000 or v != int(v):
                raise RuleError(f"a cabinet's {name} is a whole number from 300 to 3000, "
                                f"not {v:g}")  # fmt: skip
        if not 500 <= self.height_mm <= 4000:
            raise RuleError(f"a cabinet's height_mm is from 500 to 4000, not {self.height_mm:g}")

    def rack_type(self) -> RackType:
        """The generic cabinet, at this size, with as many units as its height leaves room for."""
        units = int((self.height_mm - FRAME_ALLOWANCE_MM) // RACK_UNIT_MM)
        w, d, h = (f"{x:g}" for x in (self.width_mm, self.depth_mm, self.height_mm))
        return RackType(f"Cabinet, {units}U, {w} × {d} mm", units, outer_width_mm=self.width_mm,
                        outer_height_mm=self.height_mm, outer_depth_mm=self.depth_mm,
                        openings=roof_openings(["corners"], self.width_mm, self.depth_mm),
                        slug=f"cabinet-{w}x{d}x{h}".replace(".", "-"),
                        source="The hall's file")  # fmt: skip


@dataclass(frozen=True, slots=True)
class HallRoom:
    """The room: an ``ifc`` file beside this one, and the ``space`` or ``story`` of it to plan; or
    the empty room that was read from one, ``saved`` as JSON (``serialize.dumps``) beside this
    file; or, without a model, its ``length_mm`` and ``width_mm``, its ``column``s and its
    ``door``s. A room that isn't a rectangle has an ``outline`` in place of the two sizes: its
    corners in order. Its walls may slant; cabinets, rows and trays stay square to the building.
    When the columns aren't known, ``column_grid`` assumes some from the longest span
    (``columns.HallColumnGrid``). The floor's rolling load for one wheel, ``rolling_kn``, and
    the load it carries spread evenly, ``distributed_kn_m2``, are the structural
    engineer's to give: a model doesn't have them."""

    ifc: str = ""
    space: str = ""
    story: str = ""
    length_mm: float | None = None
    width_mm: float | None = None
    ceiling_mm: float = 4000
    column: tuple[HallThing, ...] = ()
    door: tuple[HallThing, ...] = ()
    rolling_kn: float | None = None
    distributed_kn_m2: float | None = None
    outline: tuple[tuple[float, float], ...] = ()
    column_grid: HallColumnGrid | None = None
    saved: str = ""

    def __post_init__(self):
        if self.saved and (self.ifc or self.space or self.story):
            raise RuleError("saved: this room was read from its model already: leave out ifc, "
                            "space and story")  # fmt: skip
        model = self.ifc or self.saved
        sized = self.length_mm is not None and self.width_mm is not None
        if self.column_grid and (model or self.column):
            known = "the model has the columns" if model else "the columns are listed"
            raise RuleError(f"column_grid: {known}: leave one of the two out")
        if self.outline:
            if model or self.length_mm is not None or self.width_mm is not None:
                raise RuleError("outline: give it in place of ifc, saved, length_mm and width_mm")
            try:
                check_walls(self.outline)
            except RuleError as e:
                raise RuleError(f"outline: {e}") from None
            sized = True
        if model and (self.length_mm, self.width_mm, self.column, self.door) != (
            None, None, (), ()):  # fmt: skip
            raise RuleError("the model gives the room's size, columns and doors: leave them out, "
                            f"or leave out {'ifc' if self.ifc else 'saved'}")  # fmt: skip
        if not model and not sized:
            raise RuleError("give the building model (ifc), or length_mm and width_mm, or an "
                            "outline")  # fmt: skip
        if not self.ifc and (self.space or self.story):
            raise RuleError("space and story choose a part of a building model: give its ifc")

    @property
    def assumed(self) -> bool:
        """Whether the room is made up, with no model behind it."""
        return not (self.ifc or self.saved)

    @property
    def corners(self) -> tuple[tuple[float, float], ...]:
        """The corners of a room with no model behind it."""
        return self.outline or rect(0, 0, self.length_mm or 0, self.width_mm or 0)


@dataclass(frozen=True, slots=True)
class HallPods:
    """What a pod and an MDA are made of, as ``planning.floor.pods.PodRacks`` has it: ``network``
    is each kind of shared rack with how many. A hall with ``[[block]]``s has only the MDAs
    here."""

    su: tuple[str, ...] = ()
    sus: int = 0
    network: dict[str, int] = field(default_factory=dict)
    mda: int = 16
    mdas: int = 2


@dataclass(frozen=True, slots=True)
class HallBlock:
    """One kind of pod in a hall that mixes several, as ``planning.floor.mixed.PodBlock`` has it:
    its ``name``, its cabinets as ``[pods]`` would have them, and the ``cabinet`` they are, the
    hall's own when left out. The hall gets ``count`` of it, or ``at_least`` so many and more where
    they fit; with neither, as many as fit. ``aisle_mm`` is the narrowest aisle beside its rows,
    where that is wider than the rules'. ``su_gpus`` and ``su_kw`` are the GPUs in one SU, 0 for
    storage, and what its cabinets draw: the scorecard counts the hall's yield from them, and
    takes the load from ``[power]`` when ``su_kw`` is left out."""

    name: str
    su: tuple[str, ...]
    sus: int
    network: dict[str, int] = field(default_factory=dict)
    cabinet: str | HallCabinet = ""
    count: int | None = None
    at_least: int = 0
    aisle_mm: int = 0
    su_gpus: int | None = None
    su_kw: float | None = None

    def __post_init__(self) -> None:
        if min(self.su_gpus or 0, self.su_kw or 0) < 0:
            raise RuleError(f"block {self.name}: su_gpus and su_kw are 0 or more.")


@dataclass(frozen=True, slots=True)
class HallAssembly(StudyAssembly):
    """A cable assembly, as ``routing.tray_records.StudyAssembly`` has it, and the stock lengths it
    comes in (``lengths_m``). With none, the bill of materials lists its routed lengths."""

    lengths_m: tuple[float, ...] = ()


@dataclass(frozen=True, slots=True)
class HallCable:
    """What cabinets ``a`` send to cabinets ``b``, as ``planning.floor.pod_cables.PodCable`` has
    it, with the name of its ``assembly``. In a fabric map, ``fabric`` is the map's."""

    assembly: str
    a: str
    b: str
    quantity: int
    within: Literal["su", "pod", "hall"] = "pod"
    in_turn: bool = False
    tray_tier: int = 1
    fabric: str = ""
    beside: Literal["", "A", "B"] = ""


@dataclass(frozen=True, slots=True)
class FabricMap:
    """One fabric's cables, for any hall that has the kinds of rack they join: the fabric's
    ``name``, each ``assembly`` and each ``cable``, as a hall's file has them."""

    name: str
    assembly: tuple[HallAssembly, ...]
    cable: tuple[HallCable, ...]


@dataclass(frozen=True, slots=True)
class HallContainment:
    """Which aisles to close, as ``spaces.containment.close_aisles`` has it: ``aisle`` is the
    ``cold`` or the ``hot`` one, ``height_mm`` the roof's height, each aisle's tallest cabinet when
    left out, and ``door_mm`` how wide its doors are, the whole aisle when left out."""

    aisle: Literal["cold", "hot"]
    height_mm: float | None = None
    roof: bool = True
    doors: bool = True
    swing: bool = False
    door_mm: float | None = None


@dataclass(frozen=True, slots=True)
class HallEquipment:
    """What has to get to every cabinet, each a ``planning.floor.equipment.Load``, and the
    ``doors`` it may use, by name; ``*`` stands for any letters. When they are left out, it uses
    those that ``[doors]`` gives to equipment."""

    doors: tuple[str, ...] = ()
    load: tuple[Load, ...] = ()

    def __post_init__(self) -> None:
        if not self.load:
            raise RuleError("equipment: give each load that has to move.")


@dataclass(frozen=True, slots=True)
class HallDoors:
    """What each ``door`` is for and who may use it, as ``planning.floor.doors.DoorUse`` has it,
    and the sides of the hall that should have no door (``no_doors_on``). ``check_in`` leaves it to
    the search which door people check in at."""

    door: tuple[DoorUse, ...] = ()
    no_doors_on: tuple[Wall, ...] = ()
    check_in: HallCheckIn | None = None

    def __post_init__(self) -> None:
        if self.check_in and any("check-in" in u.use for u in self.door):
            raise RuleError("doors: a door is for check-in already: leave that out, or leave out "
                            "[doors.check_in].")  # fmt: skip


@dataclass(frozen=True, slots=True)
class HallGrid:
    """The floor's tiles, as ``planning.floor.areas.FloorGrid`` has them: the side of a ``tile``, a
    corner of any real one from the room's top left corner (``start``), and into how many units each
    side is ``split``. A length is a number of millimeters, or text such as ``"2 ft"``."""

    tile: float | str = 600
    start: tuple[float | str, float | str] = (0, 0)
    split: int = 1


@dataclass(frozen=True, slots=True)
class HallMda:
    """Where one MDA stands, by its letter (``name``): beside the main ``corridor`` of that number,
    in the hall's ``rows`` of those numbers, or with every cabinet inside the part of the room from
    ``corner`` on, both it and ``size`` across and down the plan from the room's top left corner."""

    name: str
    corridor: int | None = None
    rows: str = ""
    corner: tuple[Length, Length] | None = None
    size: tuple[Length, Length] | None = None

    def place(self) -> MdaPlace:
        """It as the search takes it."""
        if (self.corner is None) != (self.size is None):
            raise RuleError("give corner and size together.")
        if self.corner is None or self.size is None:
            return MdaPlace(self.name, self.corridor, self.rows)
        x, y, wide, deep = (_mm(v, f"MDA {self.name}") for v in (*self.corner, *self.size))
        return MdaPlace(self.name, self.corridor, self.rows, (x, y, x + wide, y + deep))


@dataclass(frozen=True, slots=True)
class HallDistribution:
    """The distribution area each kind of rack is in (``racks``), each ``rule`` for the rows an
    area may stand in, as ``planning.floor.distribution`` has them, and the place of each ``mda``
    that has one."""

    racks: dict[str, str] = field(default_factory=dict)
    rule: tuple[AreaRule, ...] = ()
    mda: tuple[HallMda, ...] = ()

    def areas(self) -> AreaRules:
        """The rules as ``planning.floor.pods.PodRacks`` takes them.

        Raises
        ------
        RuleError
            They can't all be. The message says which.
        """
        places: list[MdaPlace] = []
        racks = tuple(self.racks.items())
        made = AreaRules(self.rule, racks)
        for i, m in enumerate(self.mda):  # one at a time, to say which is wrong
            try:
                places.append(m.place())
                made = AreaRules(self.rule, racks, tuple(places))
            except RuleError as e:
                raise RuleError(f"distribution.mda[{i}]: {e}") from None
        return made


@dataclass(frozen=True, slots=True)
class HallCeiling:
    """The makers' ceiling grids to try under the hall's hung trays: ``systems`` by their slugs in
    ``data/ceiling_grids.toml``, or every one when it is left out, with their ratings brought to
    ``safety_factor``."""

    systems: tuple[str, ...] = ()
    safety_factor: float = 2.0


@dataclass(frozen=True, slots=True)
class HallSheets:
    """What the title blocks of the hall's drawing set say (``planning.floor.hall_set``): the
    ``paper``, the ``project`` (the hall's name when it is left out), its ``number``, ``client`` and
    ``address``, the ``firm`` that draws it, what the set is issued for (``issue``), the ``date``,
    who has ``drawn``, ``checked`` and ``approved`` it, a ``notice`` of your own in place of
    ictdesign.dev's, and each ``revision`` with its ``name``, the day it was ``issued``, ``by`` whom
    and a ``note``, oldest first."""

    paper: str = "A1"
    project: str = ""
    number: str = ""
    client: str = ""
    address: str = ""
    firm: str = ""
    firm_address: str = ""
    issue: str = "Issued for review"
    date: str = ""
    drawn: str = ""
    checked: str = ""
    approved: str = ""
    notice: str = ""
    revision: tuple[Revision, ...] = ()


@dataclass(frozen=True, slots=True)
class HallSearch:
    """How to search, as ``planning.floor.search.search`` takes it. ``scenario`` names the one to
    plan for; every fabric is on when it is left out."""

    rows_along: Literal["x", "y", "xy"] = "xy"
    mda_lines: tuple[int, ...] = (1, 2)
    slack_mm: int = 0
    standard: str = "tia"
    keep: int = 5
    scenario: str = ""


@dataclass(frozen=True, slots=True)
class HallTemplateFile:
    """A saved layout to start from, in place of a search: ``layout`` is its file, such as the
    ``layout-1.json`` of ``ictutils hall-plan``. ``keep`` is ``"pods"`` for its rows, pods and MDAs
    as they stand, or ``"rows"`` to deal the hall's own pods and MDAs onto its rows."""

    layout: str
    keep: Keep = "pods"

    def read(self, folder: str | Path) -> LayoutTemplate:
        """The template in the file.

        Parameters
        ----------
        folder
            Where the hall's own file is.

        Returns
        -------
        LayoutTemplate
            Its rows, pods and MDAs.

        Raises
        ------
        RuleError
            There is no such file, or no layout in it that can be a template.
        """
        path = Path(folder) / self.layout
        try:
            made = read_record(path)
        except (OSError, ValueError) as e:
            raise RuleError(f"template.layout: {path} can't be read: {e}") from None
        if not isinstance(made, Layout):
            raise RuleError(f"template.layout: {path} isn't a layout, such as the layout-1.json "
                            "that hall-plan writes.")  # fmt: skip
        return LayoutTemplate.of(made, path.name)


@dataclass(frozen=True, slots=True)
class HallFile:
    """A hall to plan, as its file has it. ``rules`` is the rule file's name, from ``folder``, where
    the hall's own file is. ``confirmed`` are the values somebody has agreed to
    (``planning.floor.assumptions``), and ``given`` the names of all the values the file has.
    ``files`` are the file and those it extends, and ``places`` the file and line of each value
    (``planning.floor.hall_source``)."""

    name: str
    rules: str
    room: HallRoom
    pods: HallPods = field(default_factory=HallPods)
    assembly: tuple[HallAssembly, ...] = ()
    cable: tuple[HallCable, ...] = ()
    fabric_maps: tuple[str, ...] = ()
    scenario: tuple[Scenario, ...] = ()
    cabinet: str | HallCabinet = "generic-cabinet-42u-600x1070"
    trays: PodTrays = field(default_factory=PodTrays)
    containment: HallContainment | None = None
    doors: HallDoors | None = None
    security: DoorSecurity | None = None
    equipment: HallEquipment | None = None
    grid: HallGrid | None = None
    area: tuple[ReservedArea, ...] = ()
    distribution: HallDistribution | None = None
    racking: HallRacking | None = None
    ceiling: HallCeiling | None = None
    raised_floor: HallRaisedFloor | None = None
    underfloor: HallUnderfloor | None = None
    structure: HallStructure | None = None
    cameras: CameraNeeds | None = None
    wireless: WirelessNeeds | None = None
    lights: LightNeeds | None = None
    buildout: HallBuildout | None = None
    power: HallPower | None = None
    service: tuple[HallService, ...] = ()
    way_in: HallWayIn | None = None
    joint: tuple[HallJoint, ...] = ()
    sheets: HallSheets = field(default_factory=HallSheets)
    search: HallSearch = field(default_factory=HallSearch)
    template: HallTemplateFile | None = None
    confirmed: tuple[Confirmed, ...] = ()
    block: tuple[HallBlock, ...] = ()
    block_rule: tuple[BlockRule, ...] = ()
    folder: str = "."
    given: tuple[str, ...] = field(default=(), compare=False, repr=False)
    files: tuple[str, ...] = field(default=(), compare=False, repr=False)
    places: dict[str, tuple[str, int]] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self) -> None:
        if self.underfloor and not self.raised_floor:
            raise RuleError("underfloor: there is no raised floor to run anything under: give "
                            "[raised_floor] too.")  # fmt: skip
        if any(s.under for s in self.service) and not self.underfloor:
            raise RuleError("service: one has an elevation_mm below 0: give [raised_floor] and "
                            "[underfloor] too, with cables = [] when every cable is "
                            "overhead.")  # fmt: skip
        new = self.doors.check_in if self.doors else None
        if new and not new.among and not self.room.assumed:
            raise RuleError("doors.check_in: the building has its doors: say which of them to "
                            "choose among.")  # fmt: skip
        if self.security and not self.doors:
            raise RuleError("security: give [doors] too, to say what each door is for.")
        if self.template and self.room.column_grid and self.room.column_grid.move:
            raise RuleError("room.column_grid: the rows of a [template] stand where they are, so "
                            "the columns can't move to suit them: leave move out.")  # fmt: skip
        if self.way_in:
            self._check_way_in(self.way_in)
        p = self.pods
        if self.block and (p.su or p.sus or p.network):
            raise RuleError("pods: each [[block]] says what its pods are made of: leave su, sus "
                            "and network out of [pods].")  # fmt: skip
        if not self.block and not (p.su and p.sus):
            raise RuleError("pods: give su and sus, or a [[block]] for each kind of pod.")
        if self.block_rule and not self.block:
            raise RuleError("block_rule: there is no [[block]] for it.")
        for x, says in self._made_of():
            kept = x.network.get(KEPT)
            if self.power and kept is not None and self.power.positions is not None:
                raise RuleError(f"power.positions: {says} keeps {kept} {KEPT} positions already: "
                                "leave one of the two out.")  # fmt: skip

    def _made_of(self) -> list[tuple[HallPods | HallBlock, str]]:
        """What each kind of pod is made of, and where the file says so."""
        return [(b, f"block {b.name}") for b in self.block] or [(self.pods, "[pods]")]

    def _check_way_in(self, want: HallWayIn) -> None:
        """What ``[way_in]`` needs of the rest of the file."""
        if not self.room.ifc or not self.room.space:
            raise RuleError("way_in: the way to the hall is found in a building model: give "
                            "room.ifc, and room.space for the hall in it.")  # fmt: skip
        if not self.equipment:
            raise RuleError("way_in: give [equipment] too, to say what has to move.")
        n = len(self.buildout.phase) if self.buildout else 0
        for what, when in (("opens", want.opens), ("shuts", want.shuts)):
            for name, phase in when.items():
                if not 1 <= phase <= n:
                    has = f"has phases 1 to {n}" if n else "has no [buildout]"
                    raise RuleError(f"way_in.{what}: {name} has phase {phase}; the hall {has}.")

    def rack(self) -> Rack:
        """The empty cabinet that stands in every place.

        Returns
        -------
        Rack
            It, by its slug or its size.

        Raises
        ------
        RuleError
            There is no such cabinet.
        """
        return _cabinet(self.cabinet, "cabinet")

    def kept_positions(self) -> int:
        """The cabinet positions each pod keeps for its cooling units and power racks: those its
        ``[pods]`` or its ``[power]`` asks for, or as many as they need, side by side. With area
        rules it is a few more, as other cabinets then break up the open runs. In a hall that mixes
        kinds of pod, it is the most that any of them keeps.

        Returns
        -------
        int
            The positions; 0 with no ``[power]``.
        """
        return max(self._kept(x) for x, _ in self._made_of())

    def _kept(self, pod: HallPods | HallBlock) -> int:
        """The positions one kind of pod keeps."""
        if self.power is None:
            return 0
        if KEPT in pod.network:
            return pod.network[KEPT]
        if self.power.positions is not None:
            return self.power.positions
        kinds = pod_cabinets(pod)
        n = self.power.needed(list(kinds), kinds, place_mm=self._place_mm(pod))
        d = self.distribution
        ruled = d and (d.rule or not (self.block or d.mda))
        return n + SPARE_POSITIONS if n and ruled else n

    def _place_mm(self, pod: HallPods | HallBlock) -> float:
        """How wide a place in the rows of one kind of pod is."""
        own = self._own(pod) if isinstance(pod, HallBlock) else None
        return frame((own or self.rack()).rack_type).width_mm

    def _own(self, block: HallBlock) -> Rack | None:
        """The cabinet of a block's own, when it isn't the hall's."""
        if not block.cabinet or block.cabinet == self.cabinet:
            return None
        return _cabinet(block.cabinet, f"block {block.name}: cabinet")

    def _racks(self, *, kept: bool = True) -> PodRacks:
        """What each pod and MDA has, with the places kept or without."""
        p, d = self.pods, self.distribution
        areas = d.areas() if d else None
        if not self.block:
            return self._pod(p, kept, p.mda, p.mdas, areas)
        blocks = []
        for b in self.block:
            try:
                made = self._pod(b, kept, p.mda, 0, None)
            except RuleError as e:
                raise RuleError(f"block {b.name}: {e}") from None
            blocks.append(PodBlock(b.name, made, self._own(b), b.count, b.at_least, b.aisle_mm))
        return mixed(blocks, mda=p.mda, mdas=p.mdas, areas=areas, rules=self.block_rule)

    def _pod(self, pod: HallPods | HallBlock, kept: bool, mda: int, mdas: int,
             areas: AreaRules | None) -> PodRacks:  # fmt: skip
        """What one kind of pod has, with the places kept or without."""
        network = {k: n for k, n in pod.network.items() if kept or k != KEPT}
        if kept and self.power and (n := self._kept(pod)):
            network[KEPT] = n
        run = self.power.unit_positions(self._place_mm(pod)) if self.power else 0
        together = ((KEPT, run),) if run > 1 and network.get(KEPT) else ()
        return PodRacks(pod.su, pod.sus, tuple(network.items()), mda, mdas, areas, together)

    def pods_on_floor(self, rules: RuleSet | None = None) -> tuple[int, int]:
        """The most pods the rows found under the rules' own sizes hold, whatever their trays take:
        with the places kept for cooling units and power racks, and without.

        Parameters
        ----------
        rules
            The rules, when they were read already.

        Returns
        -------
        tuple[int, int]
            The two; the same with no place kept.
        """
        if not self.kept_positions():
            return 0, 0
        ask = self.request(rules)
        s = sizes(ask["rules"], ask.get("post_gap_mm", 0), ask.get("bay_cabinets", (4,)),
                  rack=ask["rack"], behind_mm=ask.get("behind_mm", 0))[0]  # fmt: skip
        most = []
        for racks in (ask["racks"], self._racks(kept=False)):
            found = 0
            for axis in dict.fromkeys(ask["rows_along"]):
                try:
                    fit = fit_pods(Room.of(ask["room"], axis), s, racks, ask["trays"],
                                   mda_lines=ask["mda_lines"])  # fmt: skip
                except RuleError:
                    continue
                found = max(found, len(fit.plans[0].pods))
            most.append(found)
        return most[0], most[1]

    def serve(self, plan: PodPlan, layout: Layout, cabling: PodCabling | None = None, *,
              rules: RuleSet | None = None, rows_only: bool = False
              ) -> Served | None:  # fmt: skip
        """A layout with its cooling units, power racks and services in place
        (``hall_services.serve``).

        Parameters
        ----------
        plan
            A plan found for this hall.
        layout
            It in the room.
        cabling
            Its cables, to keep what runs under a raised floor off every tray tier there.
        rules
            The rules to use in place of those in its rule file, which then isn't read.
        rows_only
            Leave out the tap boxes, the coolant mains and the air handlers.

        Returns
        -------
        Served | None
            The layout with them, or None when the file has neither ``[power]`` nor
            ``[[service]]``.

        Raises
        ------
        RuleError
            Something in them can't be used.
        """
        if not self.power and not self.service:
            return None
        floor, trays = None, []
        if self.raised_floor and any(s.under for s in self.service):
            floor = _floor(layout, self.floor_grid(layout), self.raised_floor, ())
            trays = _tiers(layout, cabling)
        way = 0.0
        if self.power and self.power.air_handler_kw and not rows_only:
            way = Spacing.of(rules or self.ruleset()).wall_mm
        served = serve(plan, layout, self.power, self.service, floor=floor, trays=trays,
                       rows_only=rows_only, way_mm=way)  # fmt: skip
        return confirm_power(served, self.confirmed)

    def over_rows(self) -> OverRows:
        """What runs over the hall's rows, for the search to keep clear of the columns.

        Returns
        -------
        OverRows
            It, from ``[power]`` and ``[[service]]``.
        """
        return OverRows(partial(self.serve, rows_only=True),
                        (self.power, self.service, self.raised_floor))  # fmt: skip

    def ruleset(self) -> RuleSet:
        """The rules in its rule file. Those that follow a cabinet's size go by the largest of
        this hall's.

        Raises
        ------
        RuleError
            They can't be read.
        """
        return self._sized(load_rules(Path(self.folder) / self.rules))

    def _sized(self, rules: RuleSet) -> RuleSet:
        if not rules.follows:
            return rules
        every = [self.cabinet, *(b.cabinet for b in self.block if b.cabinet)]
        types = [_cabinet(c, "cabinet").rack_type for c in every]
        wide, deep, high = (max(v or 0.0 for v in of) for of in zip(
            *((t.outer_width_mm, t.outer_depth_mm, rack_height(t).mm) for t in types),
            strict=True))  # fmt: skip
        return rules.for_cabinet(wide, deep, high)

    def ceilings(self, layout: Layout, hung: Sequence[Hung] = ()) -> list[GridCheck]:
        """The structural ceilings of ``[ceiling]`` that would hold what hangs in a layout, each
        tray at its full rated load, the fewest hangers first.

        Parameters
        ----------
        layout
            A finished layout for this hall.
        hung
            What its devices hang from the ceiling (``hall_results.device_loads``).

        Returns
        -------
        list[GridCheck]
            As ``supports.makers_grids.choose``; empty when the file has no ``[ceiling]``.

        Raises
        ------
        RuleError
            It names a system or a safety factor that can't be used.
        """
        if self.ceiling is None:
            return []
        want = self.ceiling
        try:
            return choose([*hung_from(layout, share=True), *hung],
                          bounding_box(layout.floor.outline),
                          only=want.systems, safety_factor=want.safety_factor)  # fmt: skip
        except SupportError as e:
            raise RuleError(f"ceiling: {e}") from None

    def layout(self) -> Layout:
        """The empty room, with its columns, its doors and their uses, the building's expansion
        joints and the areas reserved at a place.

        Raises
        ------
        RuleError
            The building model can't be read, or has no such space; an area can't be read or is not
            in the room; or a door's use can't be right.
        """
        room = with_joints(self._room(), self.joint) if self.joint else self._room()
        if self.doors:
            try:
                choice = self.check_in_choice()
                room = choice.base(room) if choice else with_uses(room, self.doors.door)
            except RuleError as e:
                raise RuleError(f"doors: {e}") from None
        return reserve(room, self.floor_grid(room), self.area) if self.area else room

    def check_in_choice(self) -> CheckInChoice | None:
        """How the search chooses the check-in door, or None when the file doesn't leave it open."""
        d, e = self.doors, self.equipment
        if d is None or d.check_in is None:
            return None
        loads = e.load if e and not e.doors else ()
        return CheckInChoice(d.check_in, d.door, d.no_doors_on, loads)

    def secure(self, layout: Layout, cameras: CameraPlan | None = None) -> SecuredHall | None:
        """How the doors of a layout are secured (``door_security.secure``).

        Parameters
        ----------
        layout
            A layout found for this hall.
        cameras
            Its cameras.

        Returns
        -------
        SecuredHall | None
            The doors and what is wrong with them, or None when the file has no ``[security]``.

        Raises
        ------
        RuleError
            It names something there is none of.
        """
        if not self.security or not self.doors:
            return None
        return secure(layout, self.security, uses=self.doors.door, cameras=cameras)

    def _room(self) -> Layout:
        r = self.room
        if r.ifc:
            from ...ifc.site import site_from_ifc

            path = Path(self.folder) / r.ifc
            if not path.is_file():
                raise RuleError(f"room.ifc: there is no file {path}.")
            try:
                read = site_from_ifc(path, story=r.story or None, space=r.space or None)
            except (ICTDesignError, ValueError, RuntimeError, OSError) as e:
                raise RuleError(f"room.ifc: {path} can't be used: {e}") from None
            read.floor.structure = self._carries(read.floor.structure)
            return read
        if r.saved:
            read = self._saved_room()
            read.floor.structure = self._carries(read.floor.structure)
            return read
        things = [
            Keepout(
                t.name, rect(t.x_mm, t.y_mm, t.width_mm, t.depth_mm), kind, z_max_mm=t.height_mm
            )  # fmt: skip
            for kind, every in (("column", r.column), ("door", r.door))
            for t in every
        ]
        if r.column_grid:
            things = [*columns_in(column_grid(r.column_grid, r.corners), r.corners), *things]
        return Layout(Floor(self.name, r.corners, things, self._carries(Structure()),
                            ceiling_mm=r.ceiling_mm))  # fmt: skip

    def _saved_room(self) -> Layout:
        """The empty room of ``room.saved``."""
        path = Path(self.folder) / self.room.saved
        try:
            read = read_record(path, Layout)
        except (OSError, UnicodeDecodeError, ICTDesignError, ValueError) as e:
            raise RuleError(f"room.saved: {path} can't be used: {e}") from None
        if read.racks:
            raise RuleError(f"room.saved: {path} is a layout with cabinets in it, {len(read.racks)}"
                            " of them. Give the empty room, as ifc.site.site_from_ifc reads "
                            "it.")  # fmt: skip
        return read

    def _carries(self, floor: Structure) -> Structure:
        """What the floor carries, with the ratings the file gives."""
        r = self.room
        if r.distributed_kn_m2 is not None:
            floor = replace(floor, distributed_kn_m2=r.distributed_kn_m2)
        if up := self.raised_floor:
            tile = _mm((self.grid or HallGrid()).tile, "grid: tile")
            floor = replace(floor, raised_floor_mm=up.height_mm, tile_mm=tile)
        if self.structure and self.structure.above:
            floor = replace(floor, above=self.structure.above)
        return replace(floor, rolling_kn=r.rolling_kn)

    def floor_grid(self, layout: Layout) -> FloorGrid:
        """The grid of ``[grid]`` on this hall's floor, or 600 mm tiles from its corner.

        Parameters
        ----------
        layout
            The hall, empty or laid out.

        Returns
        -------
        FloorGrid
            The grid.

        Raises
        ------
        RuleError
            A length can't be read, or a tile has no size.
        """
        g = self.grid or HallGrid()
        try:
            return FloorGrid.of(layout, g.tile, g.start, g.split)
        except RuleError as e:
            raise RuleError(f"grid: {e}") from None

    def place_areas(self, layout: Layout, rules: RuleSet | None = None
                    ) -> tuple[Layout, list[Problem]]:  # fmt: skip
        """A layout with a place for each area that is only near a door.

        Such an area takes the nearest place that keeps the rules' limits on where things stand
        and lets the ``[equipment]`` get to every cabinet it got to before.

        Parameters
        ----------
        layout
            A layout found for this hall, with its aisles closed and its racking up.
        rules
            The rules, when they were read already.

        Returns
        -------
        tuple[Layout, list[Problem]]
            The layout, and what is wrong with its areas (``areas.check_areas``), those with no
            place among them.

        Raises
        ------
        RuleError
            The rules can't be read.
        """
        if not self.area:
            return layout, []
        rules = rules or self.ruleset()
        spacing = Spacing.of(rules)
        sizes: dict[str, Any] = {"work_mm": spacing.beside_area_mm,
                                 "corridor_mm": spacing.corridor_mm,
                                 "distributed_kn_m2": self.room.distributed_kn_m2}  # fmt: skip
        limits = [x for x in rules.limits if x.measure in OF_LAYOUT]
        stopped = [len(r.cut_off) for r in self.equipment_routes(layout)] if any(
            a.near for a in self.area) else []  # fmt: skip

        def keeps(made: Layout) -> bool:
            try:
                if not all(x.met(_take(x, made)) for x in limits):
                    return False
            except RuleError:  # a cabinet no walk reaches
                return False
            now = [len(r.cut_off) for r in self.equipment_routes(made)]
            return all(a <= b for a, b in zip(now, stopped, strict=True))

        placed, none = place_near(layout, self.area, keeps=keeps, **sizes)
        return placed, [*check_areas(placed, self.area, **sizes), *none]

    def close(self, layout: Layout) -> Layout:
        """A layout with the aisles closed that ``[containment]`` asks for.

        Parameters
        ----------
        layout
            A layout found for this hall.

        Returns
        -------
        Layout
            It with its containments, or as it is when the file asks for none. An aisle whose roof
            would go over an expansion joint of the building stays open (``open_at_joints``), and
            so does one between blocks whose cabinets differ in height (``open_between_blocks``).
        """
        c = self.containment
        if c is None:
            return layout
        closed = close_aisles(layout, c.aisle, height_mm=c.height_mm, roof=c.roof, doors=c.doors,
                              swing=c.swing, door_mm=c.door_mm)  # fmt: skip
        left = {*self._over_joints(closed), *self._uneven(closed)}
        if not left:
            return closed
        return replace(closed, containment=[x for x in closed.containment if x.label not in left])

    def _uneven(self, layout: Layout) -> dict[str, tuple[str, str, float]]:
        """The containments between rows of different heights, by name: the shorter row, the taller
        one and how much shorter it is."""
        if not self.block:
            return {}
        return {c.label: found for c in layout.containment
                if (found := uneven_rows(layout, c.a, c.b))}  # fmt: skip

    def open_between_blocks(self, layout: Layout) -> list[tuple[str, str, float]]:
        """The aisles that ``close`` leaves open in a hall that mixes blocks, as the cabinets on
        their two sides differ in height and one roof can't rest on both.

        Parameters
        ----------
        layout
            A layout found for this hall, closed or not.

        Returns
        -------
        list[tuple[str, str, float]]
            The shorter row of each aisle, the taller one and how much shorter it is in millimeters.
        """
        c = self.containment
        if c is None:
            return []
        every = close_aisles(replace(layout, containment=[]), c.aisle, roof=c.roof)
        return list(self._uneven(every).values())

    @staticmethod
    def _over_joints(layout: Layout) -> dict[str, tuple[str, str, str]]:
        """The containments whose roof goes over a joint, by name: their two rows and the joint."""
        return {x.label: (*x.rows, j.name) for j in sure_joints(layout) for x in closures(layout)
                if x.containment.roof and _over(j, x.box_mm)}  # fmt: skip

    def open_at_joints(self, layout: Layout) -> list[tuple[str, str, str]]:
        """The aisles that ``close`` leaves open, as their roof would go over an expansion joint.

        Parameters
        ----------
        layout
            A layout found for this hall, closed or not.

        Returns
        -------
        list[tuple[str, str, str]]
            The two rows of each aisle and the joint.
        """
        c = self.containment
        if c is None or not sure_joints(layout):
            return []
        every = close_aisles(replace(layout, containment=[]), c.aisle, roof=c.roof)
        return list(self._over_joints(every).values())

    def check_closed(self, layout: Layout, rules: RuleSet | None = None) -> list[Problem]:
        """What a closed layout's containments get in the way of, against the rules' narrowest
        corridor and way beside a column, the trays, the ceiling, sprinklers and lights.

        Parameters
        ----------
        layout
            A layout from ``close``.
        rules
            The rules, when they were read already.

        Returns
        -------
        list[Problem]
            The problems.
        """
        if not layout.containment:
            return []
        spacing = Spacing.of(rules or self.ruleset())
        found = check_containment(layout, corridor_mm=spacing.corridor_mm[0],
                                  beside_column_mm=spacing.beside_column_mm)  # fmt: skip
        open_ = check_heights(replace(layout, containment=[]))
        return found + [p for p in check_heights(layout) if p not in open_]

    def watch(self, layout: Layout, lit: LightPlan | None = None) -> CameraPlan | None:
        """The cameras ``[cameras]`` asks for over a layout.

        Parameters
        ----------
        layout
            A layout found for this hall, with its aisles closed and its racking up.
        lit
            Its lights, for the light each camera has.

        Returns
        -------
        CameraPlan | None
            The cameras, or None when the file asks for none.
        """
        return place_cameras(layout, self.cameras, lit) if self.cameras else None

    def cover(self, layout: Layout) -> WirelessPlan | None:
        """The access points ``[wireless]`` asks for over a layout.

        Parameters
        ----------
        layout
            A layout found for this hall, with its aisles closed, its racking up and what hangs
            already among its devices.

        Returns
        -------
        WirelessPlan | None
            The access points, or None when the file asks for none.
        """
        return place_access_points(layout, self.wireless) if self.wireless else None

    def light(self, layout: Layout) -> LightPlan | None:
        """The lights ``[lights]`` asks for over a layout.

        Parameters
        ----------
        layout
            A layout found for this hall, with its aisles closed and its racking up.

        Returns
        -------
        LightPlan | None
            The lights, or None when the file asks for none.
        """
        return place_lights(layout, self.lights) if self.lights else None

    def equipment_routes(self, layout: Layout) -> list[EquipmentRoutes]:
        """The routes of each load ``[equipment]`` names through a layout.

        Parameters
        ----------
        layout
            A layout found for this hall, closed or not.

        Returns
        -------
        list[EquipmentRoutes]
            One for each load, or none when the file names no equipment.

        Raises
        ------
        RuleError
            The room has no such door, or none is for equipment.
        """
        e = self.equipment
        if not e:
            return []
        doors = self._equipment_doors(layout)
        return [equipment_routes(layout, load, doors) for load in e.load]

    def ways_in(self, layout: Layout, later: Mapping[str, int] | None = None) -> HallWays | None:
        """The ways of each load from the dock to this hall, through the rest of its building.

        Parameters
        ----------
        layout
            A layout found for this hall.
        later
            The phase each door of the hall opens in, by name, for those not open from the start.

        Returns
        -------
        HallWays | None
            The ways, or None when the file has no ``[way_in]``.

        Raises
        ------
        RuleError
            The model can't be read, or ``[way_in]`` names a place it doesn't have.
        """
        if not self.way_in or not self.equipment:
            return None
        asked = self._equipment_doors(layout)
        doors = [k for k in layout.floor.keepouts if k.kind == "door"
                 and any(fnmatchcase(k.name, d) for d in asked)]  # fmt: skip
        known = later or {}
        phases = len(self.buildout.phase) if self.buildout else 1
        ends = [[k.source_id or k.name for k in doors if known.get(k.name, 1) <= n]
                for n in range(1, phases + 1)]  # fmt: skip
        path = Path(self.folder) / self.room.ifc
        at = layout.building
        hall = f"ifc:{at.room_id}" if at and at.room_id else self.room.space
        try:
            floors = _floors_of(str(path), path.stat().st_mtime_ns)
        except (ICTDesignError, ValueError, RuntimeError, OSError) as e:
            raise RuleError(f"way_in: {path} can't be used: {e}") from None
        agreed = [
            c.what.removeprefix("way_in.")
            for c in self.confirmed
            if c.what.startswith("way_in.")
            and (p := ASSUMED.get(c.what.removeprefix("way_in.")))
            and p.value == c.value
        ]
        return hall_ways(floors, hall, self.equipment.load, self.way_in, ends, confirmed=agreed)

    def _equipment_doors(self, layout: Layout) -> tuple[str, ...]:
        """The doors equipment may use, by name."""
        assert self.equipment
        doors = [k for k in layout.floor.keepouts if k.kind == "door"]
        asked = self.equipment.doors
        if not asked:
            asked = tuple(escape(k.name) for k in doors if "equipment" in k.uses)
        for k in doors:
            if "emergency" in k.uses and any(fnmatchcase(k.name, d) for d in asked):
                raise RuleError(f"equipment.doors: {k.name} is an emergency exit, a way out only.")
        if not asked:
            raise RuleError("equipment: say which doors it may use, or give a door the use "
                            "equipment.")  # fmt: skip
        return asked

    def check_doors(self, layout: Layout, rules: RuleSet | None = None) -> list[Problem]:
        """What is wrong with the hall's doors, against the corridors of a layout and the rules.

        Parameters
        ----------
        layout
            A layout found for this hall.
        rules
            The rules, when they were read already.

        Returns
        -------
        list[Problem]
            The problems; none when the file doesn't say what the doors are for.

        Raises
        ------
        RuleError
            The rules can't be read.
        """
        if not self.doors:
            return []
        rules = rules or self.ruleset()
        return check_doors(layout, DoorLimits.of(rules), no_doors_on=self.doors.no_doors_on,
                           widest_mm=Spacing.of(rules).corridor_mm[1])  # fmt: skip

    def rack_up(self, plan: PodPlan, layout: Layout) -> RackingFit | None:
        """The best racking that ``[racking]`` allows for a plan (``best_racking``).

        Parameters
        ----------
        plan
            A plan found for this hall.
        layout
            It in the room, closed or not.

        Returns
        -------
        RackingFit | None
            The racking and the layout with it up, or None when the file asks for none.

        Raises
        ------
        RuleError
            No racking works.
        """
        want = self.racking
        return best_racking([plan], lambda _: layout, want)[0] if want else None

    def check_floor(self, plan: PodPlan, layout: Layout,
                    routes: Sequence[EquipmentRoutes] | None = None, *,
                    cabling: PodCabling | None = None) -> RaisedHall | None:  # fmt: skip
        """The raised floor of ``[raised_floor]`` under a layout (``raised.check_raised``).

        Parameters
        ----------
        plan
            A plan found for this hall.
        layout
            It in the room, with its racking up and its areas in place.
        routes
            Its ``equipment_routes``, when they were found already.
        cabling
            Its cables: those under the floor need openings in the panels.

        Returns
        -------
        RaisedHall | None
            The floor to lay and what is wrong with it, or None when the file has none. With an
            ``[underfloor]`` it has the openings and airflow panels of ``check_under``.

        Raises
        ------
        RuleError
            The floor can't be laid.
        """
        if self.raised_floor is None:
            return None
        if under := self.check_under(plan, layout, routes, cabling=cabling):
            return under.raised
        return check_raised(layout, self.floor_grid(layout), self.raised_floor,
                            kinds={c.name: c.kind for c in plan.cabinets()}, areas=self.area,
                            routes=self.equipment_routes(layout) if routes is None else routes
                            )  # fmt: skip

    def check_under(self, plan: PodPlan, layout: Layout,
                    routes: Sequence[EquipmentRoutes] | None = None, *,
                    cabling: PodCabling | None = None) -> UnderfloorHall | None:  # fmt: skip
        """What ``[underfloor]`` puts under a layout's raised floor (``underfloor.check_under``).

        Parameters
        ----------
        plan, layout, routes, cabling
            As for ``check_floor``.

        Returns
        -------
        UnderfloorHall | None
            The floor with what is under it, and what is wrong with it, or None when the file asks
            for nothing there.

        Raises
        ------
        RuleError
            The floor can't be laid, or the bonding grid can't be tied to the busbar.
        """
        if self.raised_floor is None or self.underfloor is None:
            return None
        return check_under(layout, self.floor_grid(layout), self.raised_floor, self.underfloor,
                           cabling=cabling, kinds={c.name: c.kind for c in plan.cabinets()},
                           areas=self.area, routes=self.equipment_routes(layout)
                           if routes is None else routes)  # fmt: skip

    def _trays(self, room: Layout, cables: Sequence[PodCable]) -> PodTrays:
        """The trays to lay in a room: those of ``[trays]``, or some or all of them under its
        floor."""
        if self.raised_floor is None or self.underfloor is None:
            return self.trays
        g = self.floor_grid(room)
        trays = self.underfloor.trays(self.trays, cables, height_mm=self.raised_floor.height_mm,
                                      tile_mm=g.tile_mm, start_mm=g.origin_mm)  # fmt: skip
        if self.racking and trays.overhead is None:
            raise RuleError("racking: it carries trays overhead, and every cable is under "
                            "the floor. Leave [racking] out, or keep some overhead.")  # fmt: skip
        return trays

    def check_loads(self, plan: PodPlan, layout: Layout, *, cabling: PodCabling | None = None,
                    routes: Sequence[EquipmentRoutes] | None = None,
                    raised: RaisedHall | None = None, racking: RackingFit | None = None,
                    gear: Sequence[Gear] = (), hung: Sequence[Hung] = ()
                    ) -> HallLoads | None:  # fmt: skip
        """What a layout puts on the structure of ``[structure]`` (``structure.check_structure``).

        Parameters
        ----------
        plan
            A plan found for this hall.
        layout
            It in the room, with its racking up and its areas in place.
        cabling
            The cables in its trays; each tray counts with its full rated load when left out.
        routes
            Its ``equipment_routes``, when they were found already.
        raised
            What ``check_floor`` found, when it was asked already.
        racking
            What ``rack_up`` found, for the load under each post.
        gear
            The cooling units and power racks on the floor.
        hung
            What its devices hang from the structure (``hall_results.device_loads``).

        Returns
        -------
        HallLoads | None
            The loads and their checks, or None when the file has no ``[structure]``.

        Raises
        ------
        RuleError
            Something in ``[structure]`` can't be used.
        """
        want = self.structure
        if want is None:
            return None
        routes = self.equipment_routes(layout) if routes is None else routes
        raised = raised or self.check_floor(plan, layout, routes)
        ratings = want.ratings(distributed_kn_m2=self.room.distributed_kn_m2,
                               rolling_kn=self.room.rolling_kn,
                               raised=raised is not None)  # fmt: skip

        def check(ratings: FloorRatings) -> HallLoads:
            weighs = self.raised_floor.weight_kg if self.raised_floor else None
            return check_structure(want, layout, ratings, cabling=cabling, routes=routes,
                                   raised=raised, posts=racking.posts if racking else (),
                                   kinds={c.name: c.kind for c in plan.cabinets()},
                                   weight_kg=weighs, gear=gear, hung=hung)  # fmt: skip

        found = check(ratings)
        if not self.confirmed:
            return found
        assumed = marked(found.assumptions, self.confirmed)
        # a rating its engineer agreed to counts as given: going over it is then an error
        agreed: dict[str, Any] = {k: p.value for k, p in assumed.items()
                                  if p.status == CONFIRMED and hasattr(ratings, k)}  # fmt: skip
        if agreed:
            found = check(replace(ratings, **agreed))
        return replace(found, assumptions=assumed)

    def cables(self) -> list[PodCable]:
        """The cables, its own and its fabric maps', each with its assembly, its fabric and whether
        ``[underfloor]`` has it run under the floor.

        Raises
        ------
        RuleError
            A fabric map can't be read, an assembly's line can't be, a name is used twice, or a
            cable names an assembly the file doesn't have, a kind of rack the hall doesn't have or,
            in a hall with fabrics, no fabric. The message lists every one. ``[underfloor]`` may
            also name cables there are none of.
        """
        out, wrong = self._cables(self.assembly, self.cable, "")
        fabrics = [c.fabric for c in self.cable]
        several = any(fabrics) or self.fabric_maps or self.scenario or self.search.scenario
        if several:
            wrong += [f"cable[{i}]: say which fabric it belongs to, as the hall has several."
                      for i, f in enumerate(fabrics) if not f]  # fmt: skip
        seen = set(fabrics)
        for file in self.fabric_maps:
            m = load_map(Path(self.folder) / file)
            if m.name in seen:
                wrong.append(f"{file}: there is already a fabric called {m.name}; there are: "
                             f"{', '.join(sorted(seen - {''}))}.")  # fmt: skip
            seen.add(m.name)
            more, bad = self._cables(m.assembly, m.cable, m.name)
            out += more
            wrong += [f"{file}: {w}" for w in bad]
        if wrong:
            raise RuleError("\n".join(wrong))
        return self.underfloor.split(out) if self.underfloor else out

    def _check_mdas(self, room: Layout, racks: PodRacks, rack: Rack) -> None:
        """Refuse a place for an MDA that no layout of the room can give it, before the search."""
        x0, y0, x1, y1 = room.floor.bounds
        size = frame(rack.rack_type)
        for i, p in enumerate(racks.areas.place if racks.areas else ()):
            if p.box_mm is None:
                continue
            a, b, c, d = p.box_mm
            if a < 0 or b < 0 or not (within(c, x1 - x0) and within(d, y1 - y0)):
                raise RuleError(f"distribution.mda[{i}]: {p.says}: its part of the room goes "
                                "outside it.")  # fmt: skip
            most = max(
                round_down((c - a) / w) * round_down((d - b) / h)
                for w, h in ((size.width_mm, size.depth_mm), (size.depth_mm, size.width_mm))
            )
            if most < racks.mda:
                raise RuleError(f"distribution.mda[{i}]: {p.says}: its part of the room holds "
                                f"{most} cabinets at most, and it needs {racks.mda}.")  # fmt: skip

    def _cables(self, assemblies: Sequence[HallAssembly], cables: Sequence[HallCable],
                fabric: str) -> tuple[list[PodCable], list[str]]:  # fmt: skip
        """The cables of this file, or of one fabric's map, and what is wrong with them."""
        wrong: list[str] = []
        made: dict[str, TrayAssembly | None] = {}
        for i, a in enumerate(assemblies):
            if a.name in made:
                wrong.append(f"assembly[{i}]: there is already one called {a.name}.")
            try:
                made[a.name] = TrayAssembly.of(parse(a.build), a.od_mm, name=a.name,
                                               grip_od_mm=a.grip_od_mm,
                                               min_bend_radius_mm=a.min_bend_radius_mm)  # fmt: skip
            except ICTDesignError as e:
                made[a.name] = None
                wrong.append(f"assembly[{i}]: {e.args[0] if e.args else e}")
        out = []
        for i, c in enumerate(cables):
            name = c.fabric or fabric
            if fabric and name != fabric:
                wrong.append(f"cable[{i}]: this is the map of {fabric}, not {name}.")
            if name:
                wrong += [f"cable[{i}]: {name} runs from {c.a} to {c.b}, and the hall has no "
                          f"{end} rack; it has: {', '.join(self._kinds())}."
                          for end in dict.fromkeys((c.a, c.b)) if not self._has(end)]  # fmt: skip
            if c.assembly not in made:
                there = ", ".join(made) or "none"
                wrong.append(f"cable[{i}]: no assembly is called {c.assembly}; there are: {there}.")
            elif (assembly := made[c.assembly]) is not None:
                try:
                    out.append(PodCable(assembly, c.a, c.b, c.quantity, c.within, c.in_turn,
                                        c.tray_tier, name, beside=c.beside))  # fmt: skip
                except RuleError as e:
                    wrong.append(f"cable[{i}]: {e}")
        return out, wrong

    def assemblies(self) -> dict[str, HallAssembly]:
        """Every assembly by its name, its own and its fabric maps'.

        Raises
        ------
        RuleError
            A fabric map can't be read, or two assemblies share a name and differ.
        """
        out: dict[str, HallAssembly] = {}
        maps = [load_map(Path(self.folder) / file) for file in self.fabric_maps]
        for a in (*self.assembly, *(a for m in maps for a in m.assembly)):
            if out.setdefault(a.name, a) != a:
                raise RuleError(f"Two assemblies are named {a.name}, and they differ.")
        return out

    def stock_lengths(self) -> dict[str, tuple[float, ...]]:
        """The stock lengths of each assembly that has some, for ``cable_bom.cable_bill``.

        Raises
        ------
        RuleError
            As ``assemblies``, or a length isn't over 0.
        """
        out = {name: a.lengths_m for name, a in self.assemblies().items() if a.lengths_m}
        for name, lengths in out.items():
            if not min(lengths) > 0:
                raise RuleError(f"assembly {name}: a stock length is over 0 m, "
                                f"not {min(lengths):g} m.")  # fmt: skip
        return out

    def _kinds(self) -> list[str]:
        """Every kind of rack the hall has."""
        p = self.pods
        of_pods = (k for x, _ in self._made_of() for k in (*x.su, *x.network))
        return list(dict.fromkeys((*of_pods, *(["MDA"] if p.mdas and p.mda else []))))

    def _has(self, end: str) -> bool:
        """Whether a cable's end can be some rack: a kind, or a cabinet's own name."""
        p = self.pods
        if any(fnmatchcase(k, end) for k in self._kinds()):
            return True
        mdas = (f"MDA-{a}-{i:02d}" for a in ascii_uppercase[: p.mdas] for i in range(1, p.mda + 1))
        made = [x for x, _ in self._made_of()]
        shared = [f"{k}{i}" for x in made for k, n in x.network.items() for i in range(1, n + 1)]
        own = [f"SU{i:02d}-{k}" for x in made for i in range(1, x.sus + 1) for k in x.su]
        pods = (f"P{n:02d}-{x}" for n in range(1, 100) for x in (*shared, *own))
        return any(fnmatchcase(name, end) for name in (*mdas, *pods))

    def fabrics(self) -> tuple[str, ...]:
        """The names of its fabrics, its own first and then its maps'; none when its cables name
        none.

        Raises
        ------
        RuleError
            A cable or a fabric map can't be used.
        """
        return tuple(dict.fromkeys(c.fabric for c in self.cables() if c.fabric))

    def scenarios(self) -> tuple[Scenario, ...]:
        """The scenarios to compare: the file's, or each fabric alone when it gives none; then all
        fabrics together, if no scenario has them all. None when the hall has no fabrics.

        Raises
        ------
        RuleError
            Two scenarios share a name, or one names a fabric the hall doesn't have.
        """
        there = self.fabrics()
        seen: set[str] = set()
        for s in self.scenario:
            _known(s.fabrics, there, f"scenario {s.name}")
            if s.name in seen:
                raise RuleError(f"scenario {s.name}: there is already one with that name.")
            seen.add(s.name)
        given = self.scenario
        if not given and len(there) > 1:
            given = tuple(Scenario(f"{f} alone", (f,)) for f in there)
        whole = any(set(s.fabrics) == set(there) for s in given)
        return given if whole or not there else (*given, Scenario(ALL, there))

    def planned(self) -> Scenario | None:
        """The scenario the search plans for: the one ``[search]`` names, or all fabrics together.
        None when the hall has no fabrics.

        Raises
        ------
        RuleError
            There is no such scenario.
        """
        every = self.scenarios()
        want = self.search.scenario
        if not want:
            there = set(self.fabrics())
            return next((s for s in every if set(s.fabrics) == there), None)
        for s in every:
            if s.name == want:
                return s
        raise RuleError(f"search.scenario: no scenario is called {want}; there are: "
                        f"{', '.join(s.name for s in every) or 'none'}.")  # fmt: skip

    def request(self, rules: RuleSet | None = None) -> dict[str, Any]:
        """The arguments of ``search`` and ``advise``, by name.

        Parameters
        ----------
        rules
            The rules to use in place of those in its rule file, which then isn't read.

        Returns
        -------
        dict
            ``room``, ``rules``, ``racks``, ``cables``, ``rack``, ``trays``, the ``[search]``, and
            the gaps that ``[racking]`` needs in the rows and the ``fabrics`` that are on, when
            some are not. With a ``[template]``, it and what to keep of it.

        Raises
        ------
        RuleError
            Something in the file can't be used. The message gives the file and the line, when it
            names a field and the hall was read from a file.
        """
        try:
            return self._request(rules)
        except RuleError as e:
            if at := where(str(e), self.places):
                raise RuleError(f"{at}: {e}") from None
            raise

    def located(self, message: str) -> str:
        """What a search says of an MDA's place, with the file and the line that fix it.

        Parameters
        ----------
        message
            The message, such as one that starts with ``MDA A:``.

        Returns
        -------
        str
            It with the file and the line before it, or as it was when it says nothing of an MDA
            that the file places.
        """
        for i, m in enumerate(self.distribution.mda if self.distribution else ()):
            if message.startswith(f"MDA {m.name}: ") and (
                    at := where(f"distribution.mda[{i}]: ", self.places)):  # fmt: skip
                return f"{at}: {message}"
        return message

    def _request(self, rules: RuleSet | None) -> dict[str, Any]:
        s, rack = self.search, self.rack()
        r = self.racking
        cables, planned = self.cables(), self.planned()
        self.stock_lengths()  # say what is wrong with them before the search
        some = planned and set(planned.fabrics) != {c.fabric for c in cables}
        on = {"fabrics": planned.fabrics} if planned and some else {}
        rules, room = self._sized(rules or self.ruleset()), self.layout()
        racks = self._racks()
        self._check_mdas(room, racks, rack)
        choice = self.check_in_choice()
        if self.equipment and (self.equipment.doors or not (choice and
                               "equipment" in choice.want.use)):  # fmt: skip
            self._equipment_doors(room)
        if self.doors:
            DoorLimits.of(rules)
        trays = self._trays(room, cables)
        gaps: dict[str, Any] = (
            {"post_gap_mm": r.gap_mm, "bay_cabinets": r.bay_cabinets} if r else {}
        )
        if self.power and (behind := self.power.behind_mm):
            gaps["behind_mm"] = behind
        if self.room.column_grid and self.room.column_grid.move:
            every = [x for size in sizes(rules, **gaps, rack=rack) for _, x in starts(size)]
            room = settle(room, self.room.column_grid, every, racks, trays,
                          rows_along=s.rows_along, mda_lines=s.mda_lines)  # fmt: skip
        kept: dict[str, Any] = {}
        if self.template:
            kept = {"template": self.template.read(self.folder),
                    "template_keep": self.template.keep}  # fmt: skip
        return {"room": room, "rules": rules, "racks": racks, **kept,
                "cables": cables, "rack": rack, "trays": trays,
                "rows_along": s.rows_along, "mda_lines": s.mda_lines, "slack_mm": s.slack_mm,
                "standard": s.standard, "keep": s.keep, **gaps, **on,
                **({"over_rows": self.over_rows()} if self.power or self.service else {}),
                **({"check_in": choice} if choice else {})}  # fmt: skip


def _cabinet(c: str | HallCabinet, where: str) -> Rack:
    """An empty cabinet, by its slug in the library or its size."""
    try:
        return Rack(c.rack_type() if isinstance(c, HallCabinet) else rack_type(c))
    except (KeyError, ValueError) as e:
        raise RuleError(f"{where}: {e.args[0] if e.args else e}") from None


@lru_cache(maxsize=4)
def _floors_of(path: str, _changed: int) -> list[BuildingFloor]:
    """The floors of a building, read once for each version of its file."""
    from ...ifc.ways import way_floors

    return way_floors(path)


def load(path: str | Path) -> HallFile:
    """Read a hall's file.

    Parameters
    ----------
    path
        The TOML file, which may extend another (``planning.floor.hall_source``). The files it
        names are found from its folder.

    Returns
    -------
    HallFile
        What it says. Its rules and its room are read when they are asked for.

    Raises
    ------
    RuleError
        It can't be read, or something in it is missing, unknown or of the wrong kind. The
        message gives the file, the line and the field.
    """
    path = Path(path)
    source = read_source(path, lambda text, what: _table(text, what, "a hall's file", FORMAT),
                         NAMES_FILES)  # fmt: skip
    return _made(source.said, source.where, str(path.parent), source)


def loads(text: str) -> HallFile:
    """Read a hall from the text of its file.

    Parameters
    ----------
    text
        The TOML. A building model or a rule file it names is looked for in the current folder.
        It can't extend another file: use ``load`` for that.

    Returns
    -------
    HallFile
        What it says.

    Raises
    ------
    RuleError
        As ``load``.
    """
    return _read(text, "The hall", ".")


def load_map(path: str | Path) -> FabricMap:
    """Read a fabric map.

    Parameters
    ----------
    path
        The TOML file.

    Returns
    -------
    FabricMap
        The fabric's name, assemblies and cables.

    Raises
    ------
    RuleError
        It can't be read, or something in it is missing, unknown or of the wrong kind.
    """
    try:
        text = Path(path).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise RuleError(f"The fabric map {path} can't be read: {e}") from None
    d = _table(text, str(path), "a fabric map", MAP_FORMAT)
    try:
        made = decode(d, FabricMap)
    except SerializationError as e:
        raise RuleError(f"{path}: {e}") from None
    if not made.name or not made.cable:
        raise RuleError(f"{path}: a fabric map gives the fabric's name and its cables.")
    return made


def _table(text: str, what: str, kind: str, form: str) -> dict[str, Any]:
    """The table in a TOML file of one ``format``, without the two lines that say so."""
    try:
        d = toml(text)
    except tomllib.TOMLDecodeError as e:
        raise RuleError(f"{what} can't be read as TOML: {e}") from None
    if (d.pop("format", None), d.pop("schema", None)) != (form, SCHEMA):
        raise RuleError(f'{what}: {kind} starts with format = "{form}" and schema = {SCHEMA}.')
    return d


def _read(text: str, what: str, folder: str) -> HallFile:
    d = _table(text, what, "a hall's file", FORMAT)
    if "extends" in d:
        raise RuleError(f"{what} extends a file: read it with load, from its own file.")
    places = {name: (what, line) for name, line in lines_of(text).items()}
    return _made(d, lambda message: where(message, places) or what, folder)


def _made(d: dict[str, Any], at: Callable[[str], str], folder: str,
          source: Source | None = None) -> HallFile:  # fmt: skip
    """The hall in a file's table. ``at`` says where in the file a message is about."""
    for name, why in _NOT_SAID.items():
        if name in d:
            said = f"{name} is not something the file says; it is {why}."
            raise RuleError(f"{at(name)}: {said}")
    try:
        hall = decode(d, HallFile)
    except SerializationError as e:
        raise RuleError(f"{at(str(e))}: {e}") from None
    if source:
        hall = replace(hall, files=source.files, places=source.places)
    return replace(hall, folder=folder, given=tuple(given_fields(d)))


def _example_folder():
    return resources.files("ictdesign.data").joinpath("hall-example")


def example() -> HallFile:
    """A small made-up hall to try and to copy: 50 by 26 m, with three columns and two doors."""
    folder = _example_folder()
    return _read(folder.joinpath(EXAMPLES[0]).read_text(encoding="utf-8"), "The example",
                 str(folder))  # fmt: skip


def example_texts() -> tuple[str, str]:
    """The text of the example's two files, the hall and its rules."""
    hall, rules = (_example_folder().joinpath(name).read_text(encoding="utf-8")
                   for name in EXAMPLES)  # fmt: skip
    return hall, rules


def write_example(folder: str | Path) -> list[Path]:
    """Write the example's two files, the hall and its rules, to start from.

    Parameters
    ----------
    folder
        Where to; it is made if need be.

    Returns
    -------
    list[Path]
        The files.

    Raises
    ------
    RuleError
        One of them is there already: nothing is written over.
    """
    out = [Path(folder) / name for name in EXAMPLES]
    for path in out:
        if path.exists():
            raise RuleError(f"{path} is there already: nothing was written.")
    Path(folder).mkdir(parents=True, exist_ok=True)
    for path, text in zip(out, example_texts(), strict=True):
        path.write_text(text, encoding="utf-8")
    return out
