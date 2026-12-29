"""Doors, security devices and the perimeter as IFC elements, for an ``ifc.model.IfcModel``
that ``ifc.write.model_to_ifc`` writes.

``ifc_class`` gives the IFC class, predefined type and object type each kind becomes. IFC4X3
(ISO 16739-1:2024) has most of them; IFC4 lacks some (turnstiles, fences, recorders), which
become ``USERDEFINED`` with the IFC4X3 name as their object type, as ``ifc.mapping.resolve``
writes the rest of the model:

>>> ifc_class("reader")
('IfcSensor', 'IDENTIFIERSENSOR', 'CARDREADER')
>>> ifc_class("fence"), ifc_class("fence", schema="IFC4")
(('IfcRailing', 'FENCE', ''), ('IfcRailing', 'USERDEFINED', 'FENCE'))
>>> ifc_class("electric-strike")
('IfcActuator', 'ELECTRICACTUATOR', 'ELECTRICSTRIKE')

``door`` makes an ``IfcDoor`` of a schedule's opening, its size in ``OverallWidth`` and
``OverallHeight``, its hand as an ``OperationType`` (by hinge side), its fire rating in
``Pset_DoorCommon`` and its schedule entry in ``ICTD_Door``; each electrified item of its
hardware set (a strike, a lock, a door position switch) becomes an element of the door:

>>> from ictdesign.security.doors import Hardware, HardwareSet, Opening
>>> o = Opening("101A", width_mm=915, height_mm=2134, fire_rating_min=90, handing="RHR",
...             hardware_set="03")
>>> s = HardwareSet("03", (Hardware("hinge", quantity=3), Hardware("electric-strike",
...                 fail="secure"), Hardware("door-position-switch")))
>>> for e in door(o, s, at=(0, 0, 0)):
...     print(e.ifc_class, e.predefined, e.name)
IfcDoor DOOR 101A
IfcActuator ELECTRICACTUATOR 101A electric strike
IfcSensor CONTACTSENSOR 101A door position switch
>>> dict(door(o, s, at=(0, 0, 0))[0].attributes)["OperationType"]
'SINGLE_SWING_RIGHT'

``device`` makes any other kind at a point (a camera, a reader, a panel), and ``fence`` a
perimeter fence as an ``IfcRailing`` of thin panels along its line. Every element's key is
stable, so its ``GlobalId`` stays the same from one export to the next.
"""

import itertools

from ..ifc.mapping import resolve
from ..ifc.model import Element, Geometry
from .doors import DoorError, HardwareSet, Opening
from .perimeter import Barrier, Fence

__all__ = ["KINDS", "ifc_class", "door", "device", "fence", "barrier"]

# kind: (IFC class, IFC4X3 predefined type, object type)
KINDS: dict[str, tuple[str, str, str]] = {
    "door": ("IfcDoor", "DOOR", ""),
    "gate": ("IfcDoor", "GATE", ""),
    "turnstile": ("IfcDoor", "TURNSTILE", ""),
    "boom-barrier": ("IfcDoor", "BOOM_BARRIER", ""),
    "electrified-lock": ("IfcActuator", "ELECTRICACTUATOR", "ELECTRIFIEDLOCK"),
    "electric-strike": ("IfcActuator", "ELECTRICACTUATOR", "ELECTRICSTRIKE"),
    "electromagnetic-lock": ("IfcActuator", "ELECTRICACTUATOR", "ELECTROMAGNETICLOCK"),
    "delayed-egress": ("IfcActuator", "ELECTRICACTUATOR", "DELAYEDEGRESSLOCK"),
    "operator": ("IfcActuator", "ELECTRICACTUATOR", "DOOROPERATOR"),
    "magnetic-holder": ("IfcActuator", "ELECTRICACTUATOR", "MAGNETICHOLDER"),
    "power-transfer": ("IfcDiscreteAccessory", "USERDEFINED", "POWERTRANSFER"),
    "door-position-switch": ("IfcSensor", "CONTACTSENSOR", ""),
    "request-to-exit": ("IfcSensor", "MOVEMENTSENSOR", "REQUESTTOEXIT"),
    "manual-release": ("IfcAlarm", "BREAKGLASSBUTTON", "DOORRELEASE"),
    "exit-alarm": ("IfcAlarm", "SIREN", "EXITALARM"),
    "power-supply": ("IfcTransformer", "RECTIFIER", "LOCKPOWERSUPPLY"),
    "reader": ("IfcSensor", "IDENTIFIERSENSOR", "CARDREADER"),
    "access-controller": ("IfcController", "PROGRAMMABLE", "ACCESSCONTROLLER"),
    "intrusion-panel": ("IfcController", "PROGRAMMABLE", "INTRUSIONPANEL"),
    "door-contact": ("IfcSensor", "CONTACTSENSOR", ""),
    "pir": ("IfcSensor", "MOVEMENTSENSOR", "PASSIVEINFRARED"),
    "dual-tech": ("IfcSensor", "MOVEMENTSENSOR", "DUALTECHNOLOGY"),
    "glass-break": ("IfcSensor", "SOUNDSENSOR", "GLASSBREAK"),
    "shock": ("IfcSensor", "USERDEFINED", "SHOCKSENSOR"),
    "siren": ("IfcAlarm", "SIREN", ""),
    "camera": ("IfcAudioVisualAppliance", "CAMERA", ""),
    "recorder": ("IfcAudioVisualAppliance", "RECORDINGEQUIPMENT", ""),
    "battery": ("IfcElectricFlowStorageDevice", "BATTERY", ""),
    "fence": ("IfcRailing", "FENCE", ""),
    "vehicle-barrier": ("IfcElementAssembly", "USERDEFINED", "VEHICLEBARRIER"),
}
"""What each door, device and perimeter kind becomes in IFC. Kinds named like a hardware
category (``data/security_hardware.toml``) or an intrusion sensor kind
(``data/security_intrusion.toml``) are those."""

# An opening's hand, by hinge side, as IfcDoorTypeOperationEnum names it (a pair: the active
# leaf swings; both leaves are a double door).
_OPERATION = {
    ("left", 1): "SINGLE_SWING_LEFT",
    ("right", 1): "SINGLE_SWING_RIGHT",
    ("left", 2): "DOUBLE_DOOR_SINGLE_SWING",
    ("right", 2): "DOUBLE_DOOR_SINGLE_SWING",
}


def ifc_class(kind: str, *, schema: str = "IFC4X3_ADD2") -> tuple[str, str, str]:
    """The IFC class, predefined type and object type ``kind`` becomes in ``schema``."""
    try:
        cls, predefined, object_type = KINDS[kind]
    except KeyError:
        raise DoorError(f"No IFC mapping for {kind!r}; choose from {', '.join(KINDS)}.") from None
    predefined, object_type = resolve(schema, cls, predefined, object_type=object_type)
    return cls, predefined, object_type


def _words(slug: str) -> str:
    return slug.replace("-", " ")


def door(
    opening: Opening,
    hardware: HardwareSet | None = None,
    *,
    at: tuple[float, float, float],
    x_axis: tuple[float, float] = (1.0, 0.0),
    schema: str = "IFC4X3_ADD2",
    space: str = "",
) -> list[Element]:
    """The ``IfcDoor`` of ``opening`` with its hinge-side jamb ``at`` a point (mm) and its
    width along ``x_axis``, then an element for each item of ``hardware`` that ``KINDS`` names
    (the electrified and monitored ones), each part of the door."""
    cls, predefined, object_type = ifc_class("door", schema=schema)
    key = f"security:door:{opening.tag}"
    w, h, t = opening.width_mm, opening.height_mm, opening.thickness_mm
    psets = [
        ("Pset_DoorCommon", tuple(p for p in (
            ("Reference", ("IfcIdentifier", opening.tag)),
            ("FireRating", ("IfcLabel", f"{opening.fire_rating_min} min"))
            if opening.fire_rated else None,
        ) if p)),
        ("ICTD_Door", tuple(p for p in (
            ("Handing", ("IfcLabel", opening.handing)),
            ("Leaves", ("IfcInteger", opening.leaves)),
            ("Material", ("IfcLabel", opening.material)),
            ("Frame", ("IfcLabel", opening.frame)),
            ("FromSpace", ("IfcLabel", opening.from_space)) if opening.from_space else None,
            ("ToSpace", ("IfcLabel", opening.to_space)) if opening.to_space else None,
            ("HardwareSet", ("IfcLabel", opening.hardware_set))
            if opening.hardware_set else None,
        ) if p)),
    ]  # fmt: skip
    out = [Element(key, cls, predefined, object_type, opening.tag, at, x_axis, tag=opening.tag,
                   geometry=(Geometry("box", (0.0, -t / 2, 0.0, w, t, h)),),
                   psets=tuple(psets), space=space,
                   quantities=(("Qto_DoorBaseQuantities", (
                       ("Width", "IfcQuantityLength", w),
                       ("Height", "IfcQuantityLength", h))),),
                   attributes=(("OverallWidth", float(w)), ("OverallHeight", float(h)),
                               ("OperationType",
                                _OPERATION[(opening.hinge, opening.leaves)])))]  # fmt: skip
    for i, item in enumerate(hardware.ordered if hardware else ()):
        if item.category not in KINDS:
            continue
        hcls, hpre, hobj = ifc_class(item.category, schema=schema)
        props = tuple(p for p in (
            ("Category", ("IfcLabel", item.category)),
            ("Quantity", ("IfcInteger", item.quantity)),
            ("Function", ("IfcLabel", item.function)) if item.function else None,
            ("Fail", ("IfcLabel", item.fail)) if item.fail else None,
            ("Product", ("IfcLabel", item.product)) if item.product else None,
        ) if p)  # fmt: skip
        out.append(Element(f"{key}:hardware:{i}:{item.category}", hcls, hpre, hobj,
                           f"{opening.tag} {_words(item.category)}", at, x_axis,
                           psets=(("ICTD_Hardware", props),), parent=key))  # fmt: skip
    return out


def device(
    kind: str,
    name: str,
    *,
    at: tuple[float, float, float],
    x_axis: tuple[float, float] = (1.0, 0.0),
    schema: str = "IFC4X3_ADD2",
    tag: str = "",
    size_mm: float = 120.0,
    space: str = "",
    psets: tuple = (),
) -> Element:
    """A device of ``kind`` named ``name``, a ``size_mm`` cube at ``at`` (mm) for its shape
    until a product's own is placed."""
    cls, predefined, object_type = ifc_class(kind, schema=schema)
    s = size_mm
    return Element(f"security:{kind}:{name}", cls, predefined, object_type, name, at, x_axis,
                   tag=tag, geometry=(Geometry("box", (-s / 2, -s / 2, 0.0, s, s, s)),),
                   psets=tuple(psets), space=space)  # fmt: skip


def _panels(points, height_mm: float, thick_mm: float) -> tuple[Geometry, ...]:
    out = []
    for (x1, y1), (x2, y2) in itertools.pairwise(points):
        dx, dy = x2 - x1, y2 - y1
        d = (dx * dx + dy * dy) ** 0.5
        if d <= 0:
            continue
        nx, ny = -dy / d * thick_mm / 2, dx / d * thick_mm / 2
        outline = ((x1 + nx, y1 + ny), (x2 + nx, y2 + ny), (x2 - nx, y2 - ny), (x1 - nx, y1 - ny))
        out.append(Geometry("prism", outline=outline, z0=0.0, dz=height_mm))
    return tuple(out)


def fence(f: Fence, *, schema: str = "IFC4X3_ADD2", z_mm: float = 0.0) -> Element:
    """A perimeter fence (site plan in m) as an ``IfcRailing``: a thin panel of its height
    along each side, placed at the site origin."""
    cls, predefined, object_type = ifc_class("fence", schema=schema)
    pts = [(x * 1000, y * 1000) for x, y in f.line]
    return Element(f"security:fence:{f.name}", cls, predefined, object_type, f.name,
                   (0.0, 0.0, z_mm), geometry=_panels(pts, f.height_m * 1000, 50.0),
                   psets=(("ICTD_Fence", (("Height", ("IfcPositiveLengthMeasure",
                                                      f.height_m * 1000)),)),))  # fmt: skip


def barrier(b: Barrier, *, schema: str = "IFC4X3_ADD2", z_mm: float = 0.0,
            height_mm: float = 1000.0) -> Element:  # fmt: skip
    """A line of vehicle barriers (site plan in m) as an ``IfcElementAssembly`` with its crash
    rating in ``ICTD_VehicleBarrier``."""
    from .perimeter import rating

    cls, predefined, object_type = ifc_class("vehicle-barrier", schema=schema)
    pts = [(x * 1000, y * 1000) for x, y in b.points]
    r = rating(b.rating)
    return Element(f"security:barrier:{b.name}", cls, predefined, object_type, b.name,
                   (0.0, 0.0, z_mm), geometry=_panels(pts, height_mm, 300.0),
                   psets=(("ICTD_VehicleBarrier", (
                       ("Rating", ("IfcLabel", str(r))),
                       ("GivenAs", ("IfcLabel", b.rating)))),))  # fmt: skip
