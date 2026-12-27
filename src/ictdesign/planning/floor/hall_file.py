"""One TOML file for a hall to plan: its room, its rules and what goes in it (#980, #994).

The file (``format = "ictdesign.hall-layout"``) says all that ``planning.floor.search`` and
``planning.floor.advice`` ask for:

* ``rules``: the rule file beside it (``planning.floor.rules``);
* ``[room]``: a building model to read (``ifc``, and the ``space`` of a building with several
  rooms), or a made-up rectangle with its columns and doors while there is no model;
* ``[pods]``: what an SU, a pod and an MDA are made of;
* ``[[assembly]]``: each cable assembly, as the line that describes it (``cabling.build``);
* ``[[cable]]``: which cabinets send how many of them to which;
* ``[containment]``: whether the hot or the cold aisles are closed, and how
  (``spaces.containment``); leave it out and none are;
* ``[equipment]``: what has to get from which doors to every cabinet
  (``planning.floor.equipment``);
* ``[grid]``: the floor's tiles, and ``[[area]]``: each area of the floor kept free of cabinets, by
  its tiles, by a corner and a size, or by a size and the door it is near
  (``planning.floor.areas``);
* ``[distribution]``: which distribution area (MDA, IDA, HDA, ZDA or EDA) each kind of rack is in,
  and which rows each area may stand in (``planning.floor.distribution``);
* ``[racking]``: racking that stands on the floor to carry the trays and frame the closed aisles
  (``planning.floor.racking``); leave it out and they hang from the building;
* ``[cameras]``: security cameras at the doors and over the floor, and what they must do
  (``planning.floor.cameras``); leave it out and there are none;
* ``[wireless]``: Wi-Fi access points, and how strong the signal must be over the floor
  (``planning.floor.hall_wifi``); leave it out and there are none;
* ``[lights]``: lights, and how bright each aisle and corridor must be (``planning.floor.lights``);
  leave it out and there are none;
* ``cabinet``, ``[trays]`` and ``[search]``: what differs from the usual.

``load`` reads it, and ``HallFile.request`` gives the arguments of a search:
``search(**load("hall.toml").request())``. ``ictutils hall-plan`` does the same from a command
line. The how-to guide
[Plan a hall from one command](https://docs.ictdesign.dev/howto/plan-a-hall/) uses it.

>>> hall = example()
>>> hall.pods.sus, [a.name for a in hall.assembly], hall.room.assumed
(8, ['MPO cord', 'MPO trunk'], True)
>>> request = hall.request()
>>> len(request["room"].floor.keepouts), request["cables"][0].quantity
(5, 72)
"""

from __future__ import annotations

import tomllib
from dataclasses import dataclass, field, replace
from importlib import resources
from pathlib import Path
from typing import Any, Literal

from ...cabling.build import parse
from ...errors import ICTDesignError
from ...problems import Problem
from ...routing.tray_records import StudyAssembly
from ...routing.tray_study import TrayAssembly
from ...serialize import SerializationError, decode
from ...spaces.containment import check_containment, close_aisles
from ...spaces.floor import Floor, Keepout, Layout, Structure, rect
from ...spaces.hall import check_heights
from ...spaces.racks import Rack, rack_type
from .areas import FloorGrid, ReservedArea, check_areas, place_near, reserve
from .cameras import CameraNeeds, CameraPlan, place_cameras
from .distribution import AreaRule, AreaRules
from .equipment import EquipmentRoutes, Load, equipment_routes
from .hall_wifi import WirelessNeeds, WirelessPlan, place_access_points
from .lights import LightNeeds, LightPlan, place_lights
from .pod_cables import PodCable
from .pods import PodPlan, PodRacks, PodTrays
from .racking import HallRacking, RackingFit, best_racking
from .rows import Spacing
from .rules import RuleError, RuleSet, _take
from .rules import load as load_rules
from .search import OF_LAYOUT

__all__ = ["FORMAT", "SCHEMA", "HallCable", "HallContainment", "HallDistribution",
           "HallEquipment", "HallFile", "HallGrid", "HallPods", "HallRoom",
           "HallSearch", "HallThing", "example", "example_texts", "load", "loads",
           "write_example"]  # fmt: skip

FORMAT = "ictdesign.hall-layout"
SCHEMA = 1
EXAMPLES = ("hall.toml", "rules.toml")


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
class HallRoom:
    """The room: an ``ifc`` file beside this one, and the ``space`` or ``story`` of it to plan; or,
    without a model, its ``length_mm`` and ``width_mm``, its ``column``s and its ``door``s. The
    floor's rolling load for one wheel, ``rolling_kn``, and the load it carries spread evenly,
    ``distributed_kn_m2``, are the structural engineer's to give: a model doesn't have them."""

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

    def __post_init__(self):
        sized = self.length_mm is not None and self.width_mm is not None
        if self.ifc and (self.length_mm, self.width_mm, self.column, self.door) != (
            None, None, (), ()):  # fmt: skip
            raise RuleError("the model gives the room's size, columns and doors: leave them out, "
                            "or leave out ifc")  # fmt: skip
        if not self.ifc and not sized:
            raise RuleError("give the building model (ifc), or length_mm and width_mm")
        if not self.ifc and (self.space or self.story):
            raise RuleError("space and story choose a part of a building model: give its ifc")

    @property
    def assumed(self) -> bool:
        """Whether the room is made up, with no model behind it."""
        return not self.ifc


@dataclass(frozen=True, slots=True)
class HallPods:
    """What a pod and an MDA are made of, as ``planning.floor.pods.PodRacks`` has it: ``network``
    is each kind of shared rack with how many."""

    su: tuple[str, ...]
    sus: int
    network: dict[str, int] = field(default_factory=dict)
    mda: int = 16
    mdas: int = 2


@dataclass(frozen=True, slots=True)
class HallCable:
    """What cabinets ``a`` send to cabinets ``b``, as ``planning.floor.pod_cables.PodCable`` has
    it, with the name of its ``assembly``."""

    assembly: str
    a: str
    b: str
    quantity: int
    within: Literal["su", "pod", "hall"] = "pod"
    in_turn: bool = False
    tray_tier: int = 1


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
    ``doors`` it may use, by name; ``*`` stands for any letters."""

    doors: tuple[str, ...]
    load: tuple[Load, ...]


@dataclass(frozen=True, slots=True)
class HallGrid:
    """The floor's tiles, as ``planning.floor.areas.FloorGrid`` has them: the side of a ``tile``, a
    corner of any real one from the room's top left corner (``start``), and into how many units each
    side is ``split``. A length is a number of millimeters, or text such as ``"2 ft"``."""

    tile: float | str = 600
    start: tuple[float | str, float | str] = (0, 0)
    split: int = 1


@dataclass(frozen=True, slots=True)
class HallDistribution:
    """The distribution area each kind of rack is in (``racks``), and each ``rule`` for the rows an
    area may stand in, as ``planning.floor.distribution`` has them."""

    racks: dict[str, str] = field(default_factory=dict)
    rule: tuple[AreaRule, ...] = ()


@dataclass(frozen=True, slots=True)
class HallSearch:
    """How to search, as ``planning.floor.search.search`` takes it."""

    rows_along: Literal["x", "y", "xy"] = "xy"
    mda_lines: tuple[int, ...] = (1, 2)
    slack_mm: int = 0
    standard: str = "tia"
    keep: int = 5


@dataclass(frozen=True, slots=True)
class HallFile:
    """A hall to plan, as its file has it. ``rules`` is the rule file's name, from ``folder``, where
    the hall's own file is."""

    name: str
    rules: str
    room: HallRoom
    pods: HallPods
    assembly: tuple[StudyAssembly, ...] = ()
    cable: tuple[HallCable, ...] = ()
    cabinet: str = "generic-cabinet-42u-600x1070"
    trays: PodTrays = field(default_factory=PodTrays)
    containment: HallContainment | None = None
    equipment: HallEquipment | None = None
    grid: HallGrid | None = None
    area: tuple[ReservedArea, ...] = ()
    distribution: HallDistribution | None = None
    racking: HallRacking | None = None
    cameras: CameraNeeds | None = None
    wireless: WirelessNeeds | None = None
    lights: LightNeeds | None = None
    search: HallSearch = field(default_factory=HallSearch)
    folder: str = "."

    def ruleset(self) -> RuleSet:
        """The rules in its rule file.

        Raises
        ------
        RuleError
            They can't be read.
        """
        return load_rules(Path(self.folder) / self.rules)

    def layout(self) -> Layout:
        """The empty room, with its columns, its doors and the areas reserved at a place.

        Raises
        ------
        RuleError
            The building model can't be read, or has no such space; or an area can't be read or
            is not in the room.
        """
        room = self._room()
        return reserve(room, self.floor_grid(room), self.area) if self.area else room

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
        assert r.length_mm is not None
        assert r.width_mm is not None
        things = [
            Keepout(
                t.name, rect(t.x_mm, t.y_mm, t.width_mm, t.depth_mm), kind, z_max_mm=t.height_mm
            )  # fmt: skip
            for kind, every in (("column", r.column), ("door", r.door))
            for t in every
        ]
        floor = rect(0, 0, r.length_mm, r.width_mm)
        return Layout(Floor(self.name, floor, things, self._carries(Structure()),
                            ceiling_mm=r.ceiling_mm))  # fmt: skip

    def _carries(self, floor: Structure) -> Structure:
        """What the floor carries, with the ratings the file gives."""
        r = self.room
        if r.distributed_kn_m2 is not None:
            floor = replace(floor, distributed_kn_m2=r.distributed_kn_m2)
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
            It with its containments, or as it is when the file asks for none.
        """
        c = self.containment
        if c is None:
            return layout
        return close_aisles(layout, c.aisle, height_mm=c.height_mm, roof=c.roof, doors=c.doors,
                            swing=c.swing, door_mm=c.door_mm)  # fmt: skip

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

    def watch(self, layout: Layout) -> CameraPlan | None:
        """The cameras ``[cameras]`` asks for over a layout.

        Parameters
        ----------
        layout
            A layout found for this hall, with its aisles closed and its racking up.

        Returns
        -------
        CameraPlan | None
            The cameras, or None when the file asks for none.
        """
        return place_cameras(layout, self.cameras) if self.cameras else None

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
            The room has no such door.
        """
        e = self.equipment
        return [equipment_routes(layout, load, e.doors) for load in e.load] if e else []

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

    def cables(self) -> list[PodCable]:
        """The cables, each with its assembly.

        Raises
        ------
        RuleError
            An assembly's line can't be read, a name is used twice, or a cable names an assembly
            the file doesn't have. The message lists every one.
        """
        wrong: list[str] = []
        made: dict[str, TrayAssembly | None] = {}
        for i, a in enumerate(self.assembly):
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
        for i, c in enumerate(self.cable):
            if c.assembly not in made:
                there = ", ".join(made) or "none"
                wrong.append(f"cable[{i}]: no assembly is called {c.assembly}; there are: {there}.")
            elif (assembly := made[c.assembly]) is not None:
                try:
                    out.append(PodCable(assembly, c.a, c.b, c.quantity, c.within, c.in_turn,
                                        c.tray_tier))  # fmt: skip
                except RuleError as e:
                    wrong.append(f"cable[{i}]: {e}")
        if wrong:
            raise RuleError("\n".join(wrong))
        return out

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
            the gaps that ``[racking]`` needs in the rows.

        Raises
        ------
        RuleError
            Something in the file can't be used.
        """
        p, s = self.pods, self.search
        try:
            rack = Rack(rack_type(self.cabinet))
        except (KeyError, ValueError) as e:
            raise RuleError(f"cabinet: {e.args[0] if e.args else e}") from None
        r = self.racking
        d = self.distribution
        areas = AreaRules(d.rule, tuple(d.racks.items())) if d else None
        gaps = {"post_gap_mm": r.gap_mm, "bay_cabinets": r.bay_cabinets} if r else {}
        return {"room": self.layout(), "rules": rules or self.ruleset(),
                "racks": PodRacks(p.su, p.sus, tuple(p.network.items()), p.mda, p.mdas, areas),
                "cables": self.cables(), "rack": rack, "trays": self.trays,
                "rows_along": s.rows_along, "mda_lines": s.mda_lines, "slack_mm": s.slack_mm,
                "standard": s.standard, "keep": s.keep, **gaps}  # fmt: skip


def load(path: str | Path) -> HallFile:
    """Read a hall's file.

    Parameters
    ----------
    path
        The TOML file. The files it names are found from its folder.

    Returns
    -------
    HallFile
        What it says. Its rules and its room are read when they are asked for.

    Raises
    ------
    RuleError
        It can't be read, or something in it is missing, unknown or of the wrong kind. The
        message names the field.
    """
    path = Path(path)
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as e:
        raise RuleError(f"{path} can't be read: {e}") from None
    return _read(text, str(path), str(path.parent))


def loads(text: str) -> HallFile:
    """Read a hall from the text of its file.

    Parameters
    ----------
    text
        The TOML. A building model or a rule file it names is looked for in the current folder.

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


def _read(text: str, what: str, folder: str) -> HallFile:
    try:
        d = tomllib.loads(text)
    except tomllib.TOMLDecodeError as e:
        raise RuleError(f"{what} can't be read as TOML: {e}") from None
    if (d.pop("format", None), d.pop("schema", None)) != (FORMAT, SCHEMA):
        raise RuleError(f'{what}: a hall\'s file starts with format = "{FORMAT}" and '
                        f"schema = {SCHEMA}.")  # fmt: skip
    if "folder" in d:
        raise RuleError(f"{what}: folder is not something the file says; it is where it stands.")
    try:
        return replace(decode(d, HallFile), folder=folder)
    except SerializationError as e:
        raise RuleError(f"{what}: {e}") from None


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
