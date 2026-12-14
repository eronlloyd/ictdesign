"""Which IFC class and predefined type each part of a layout becomes, in each schema.

IFC4X3_ADD2 (ISO 16739-1:2024) has the predefined types the library needs for cabinets,
cable brackets, optical cables and supporting assemblies; IFC4 (ADD2 TC1, ISO 16739-1:2018)
lacks some of them. ``resolve`` keeps the IFC4X3 value where the schema has it, and otherwise
writes ``USERDEFINED`` with the IFC4X3 name in ``ObjectType``, so a model reads the same from
either schema. The enumerations below are the schemas' own, for the classes the library
writes (checked against IfcOpenShell's copies of the schemas in the tests).

>>> resolve("IFC4X3_ADD2", "IfcFurniture", "TECHNICALCABINET")
('TECHNICALCABINET', '')
>>> resolve("IFC4", "IfcFurniture", "TECHNICALCABINET")
('USERDEFINED', 'TECHNICALCABINET')
>>> resolve("IFC4", "IfcCableCarrierFitting", "TRANSITION", object_type="WATERFALL")
('USERDEFINED', 'WATERFALL')
"""

from .._compat import keywords
from ..errors import ICTDesignError

__all__ = ["SCHEMAS", "ENUMERATIONS", "resolve", "MappingError"]

SCHEMAS = ("IFC4X3_ADD2", "IFC4")

ENUMERATIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "IFC4X3_ADD2": {
        "IfcFurniture": ("BED", "CHAIR", "DESK", "FILECABINET", "SHELF", "SOFA", "TABLE",
                         "TECHNICALCABINET"),
        "IfcCableCarrierSegment": ("CABLEBRACKET", "CABLELADDERSEGMENT", "CABLETRAYSEGMENT",
                                   "CABLETRUNKINGSEGMENT", "CATENARYWIRE", "CONDUITSEGMENT",
                                   "DROPPER"),
        "IfcCableCarrierFitting": ("BEND", "CONNECTOR", "CROSS", "JUNCTION", "REDUCER", "TEE",
                                   "TRANSITION"),
        "IfcCableSegment": ("BUSBARSEGMENT", "CABLESEGMENT", "CONDUCTORSEGMENT",
                            "CONTACTWIRESEGMENT", "CORESEGMENT", "FIBERSEGMENT", "FIBERTUBE",
                            "OPTICALCABLESEGMENT", "STITCHWIRE", "WIREPAIRSEGMENT"),
        "IfcCommunicationsAppliance": ("ANTENNA", "AUTOMATON", "COMPUTER", "FAX", "GATEWAY",
                                       "INTELLIGENTPERIPHERAL", "IPNETWORKEQUIPMENT",
                                       "LINESIDEELECTRONICUNIT", "MODEM", "NETWORKAPPLIANCE",
                                       "NETWORKBRIDGE", "NETWORKHUB", "OPTICALLINETERMINAL",
                                       "OPTICALNETWORKUNIT", "PRINTER", "RADIOBLOCKCENTER",
                                       "REPEATER", "ROUTER", "SCANNER", "TELECOMMAND",
                                       "TELEPHONYEXCHANGE", "TRANSITIONCOMPONENT",
                                       "TRANSPONDER", "TRANSPORTEQUIPMENT"),
        "IfcDiscreteAccessory": ("ANCHORPLATE", "BIRDPROTECTION", "BRACKET", "CABLEARRANGER",
                                 "ELASTIC_CUSHION", "EXPANSION_JOINT_DEVICE", "FILLER",
                                 "FLASHING", "INSULATOR", "LOCK", "PANEL_STRENGTHENING",
                                 "POINTMACHINEMOUNTINGDEVICE", "POINT_MACHINE_LOCKING_DEVICE",
                                 "RAILBRACE", "RAILPAD", "RAIL_LUBRICATION",
                                 "RAIL_MECHANICAL_EQUIPMENT", "SHOE", "SLIDINGCHAIR",
                                 "SOUNDABSORPTION", "TENSIONINGEQUIPMENT"),
        "IfcElectricDistributionBoard": ("CONSUMERUNIT", "DISTRIBUTIONBOARD",
                                         "MOTORCONTROLCENTRE", "SWITCHBOARD"),
        "IfcElectricFlowStorageDevice": ("BATTERY", "CAPACITOR", "CAPACITORBANK", "COMPENSATOR",
                                         "HARMONICFILTER", "INDUCTOR", "INDUCTORBANK",
                                         "RECHARGER", "UPS"),
        "IfcElementAssembly": ("ABUTMENT", "ACCESSORY_ASSEMBLY", "ARCH", "BEAM_GRID",
                               "BRACED_FRAME", "CROSS_BRACING", "DECK", "DILATATIONPANEL",
                               "ENTRANCEWORKS", "GIRDER", "GRID", "MAST", "PIER", "PYLON",
                               "RAIL_MECHANICAL_EQUIPMENT_ASSEMBLY", "REINFORCEMENT_UNIT",
                               "RIGID_FRAME", "SHELTER", "SIGNALASSEMBLY", "SLAB_FIELD",
                               "SUMPBUSTER", "SUPPORTINGASSEMBLY", "SUSPENSIONASSEMBLY",
                               "TRACKPANEL", "TRACTION_SWITCHING_ASSEMBLY",
                               "TRAFFIC_CALMING_DEVICE", "TRUSS", "TURNOUTPANEL"),
        "IfcMember": ("ARCH_SEGMENT", "BRACE", "CHORD", "COLLAR", "MEMBER", "MULLION", "PLATE",
                      "POST", "PURLIN", "RAFTER", "STAY_CABLE", "STIFFENING_RIB", "STRINGER",
                      "STRUCTURALCABLE", "STRUT", "STUD", "SUSPENDER", "SUSPENSION_CABLE",
                      "TIEBAR"),
        "IfcBuildingElementProxy": ("COMPLEX", "ELEMENT", "PARTIAL", "PROVISIONFORSPACE",
                                    "PROVISIONFORVOID"),
        "IfcSpace": ("BERTH", "EXTERNAL", "GFA", "INTERNAL", "PARKING", "SPACE"),
        "IfcSpatialZone": ("CONSTRUCTION", "FIRESAFETY", "INTERFERENCE", "LIGHTING",
                           "OCCUPANCY", "RESERVATION", "SECURITY", "THERMAL", "TRANSPORT",
                           "VENTILATION"),
    },
    "IFC4": {
        "IfcFurniture": ("CHAIR", "TABLE", "DESK", "BED", "FILECABINET", "SHELF", "SOFA"),
        "IfcCableCarrierSegment": ("CABLELADDERSEGMENT", "CABLETRAYSEGMENT",
                                   "CABLETRUNKINGSEGMENT", "CONDUITSEGMENT"),
        "IfcCableCarrierFitting": ("BEND", "CROSS", "REDUCER", "TEE"),
        "IfcCableSegment": ("BUSBARSEGMENT", "CABLESEGMENT", "CONDUCTORSEGMENT", "CORESEGMENT"),
        "IfcCommunicationsAppliance": ("ANTENNA", "COMPUTER", "FAX", "GATEWAY", "MODEM",
                                       "NETWORKAPPLIANCE", "NETWORKBRIDGE", "NETWORKHUB",
                                       "PRINTER", "REPEATER", "ROUTER", "SCANNER"),
        "IfcDiscreteAccessory": ("ANCHORPLATE", "BRACKET", "SHOE"),
        "IfcElectricDistributionBoard": ("CONSUMERUNIT", "DISTRIBUTIONBOARD",
                                         "MOTORCONTROLCENTRE", "SWITCHBOARD"),
        "IfcElectricFlowStorageDevice": ("BATTERY", "CAPACITORBANK", "HARMONICFILTER",
                                         "INDUCTORBANK", "UPS"),
        "IfcElementAssembly": ("ACCESSORY_ASSEMBLY", "ARCH", "BEAM_GRID", "BRACED_FRAME",
                               "GIRDER", "REINFORCEMENT_UNIT", "RIGID_FRAME", "SLAB_FIELD",
                               "TRUSS"),
        "IfcMember": ("BRACE", "CHORD", "COLLAR", "MEMBER", "MULLION", "PLATE", "POST", "PURLIN",
                      "RAFTER", "STRINGER", "STRUT", "STUD"),
        "IfcBuildingElementProxy": ("COMPLEX", "ELEMENT", "PARTIAL", "PROVISIONFORVOID",
                                    "PROVISIONFORSPACE"),
        "IfcSpace": ("SPACE", "PARKING", "GFA", "INTERNAL", "EXTERNAL"),
        "IfcSpatialZone": ("CONSTRUCTION", "FIRESAFETY", "LIGHTING", "OCCUPANCY", "SECURITY",
                           "THERMAL", "TRANSPORT", "VENTILATION"),
    },
}  # fmt: skip


class MappingError(ICTDesignError):
    """A class or predefined type the mapping does not know."""


@keywords("object_type")
def resolve(
    schema: str, ifc_class: str, predefined: str, *, object_type: str = ""
) -> tuple[str, str]:
    """The predefined type and object type to write for ``schema``: the IFC4X3 value where the
    schema has it, else ``USERDEFINED`` with the object type (or the IFC4X3 name) in
    ``ObjectType``.

    Parameters
    ----------
    schema
        The IFC schema.
    ifc_class
        The IFC class.
    predefined
        The IFC4X3 predefined type.
    object_type
        The object type, for ``USERDEFINED``.

    Returns
    -------
    tuple[str, str]
        (predefined type, object type).

    Raises
    ------
    MappingError
        The schema has no mapping for the class, or ``USERDEFINED`` has no object type.
    """
    try:
        values = ENUMERATIONS[schema][ifc_class]
    except KeyError:
        raise MappingError(f"No mapping for {ifc_class} in {schema}.") from None
    if predefined == "USERDEFINED":
        if not object_type:
            raise MappingError(f"{ifc_class}: USERDEFINED needs an object type.")
        return predefined, object_type
    if predefined in values:
        return predefined, object_type
    return "USERDEFINED", object_type or predefined
