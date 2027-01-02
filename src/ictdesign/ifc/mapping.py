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

from ..errors import ICTDesignError

__all__ = [
    "SCHEMAS",
    "ENUMERATIONS",
    "DEPRECATED",
    "PROPERTY_ENUMERATIONS",
    "resolve",
    "MappingError",
]

SCHEMAS = ("IFC4X3_ADD2", "IFC4")

ENUMERATIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "IFC4X3_ADD2": {
        "IfcActuator": ("ELECTRICACTUATOR", "HANDOPERATEDACTUATOR", "HYDRAULICACTUATOR",
                        "PNEUMATICACTUATOR", "THERMOSTATICACTUATOR"),
        "IfcAlarm": ("BELL", "BREAKGLASSBUTTON", "LIGHT", "MANUALPULLBOX", "RAILWAYCROCODILE",
                     "RAILWAYDETONATOR", "SIREN", "WHISTLE"),
        "IfcAudioVisualAppliance": ("AMPLIFIER", "CAMERA", "COMMUNICATIONTERMINAL", "DISPLAY",
                                    "MICROPHONE", "PLAYER", "PROJECTOR", "RECEIVER",
                                    "RECORDINGEQUIPMENT", "SPEAKER", "SWITCHER", "TELEPHONE",
                                    "TUNER"),
        "IfcController": ("FLOATING", "MULTIPOSITION", "PROGRAMMABLE", "PROPORTIONAL",
                          "TWOPOSITION"),
        "IfcDoor": ("BOOM_BARRIER", "DOOR", "GATE", "TRAPDOOR", "TURNSTILE"),
        "IfcLightFixture": ("DIRECTIONSOURCE", "POINTSOURCE", "SECURITYLIGHTING"),
        "IfcRailing": ("BALUSTRADE", "FENCE", "GUARDRAIL", "HANDRAIL"),
        "IfcSensor": ("CO2SENSOR", "CONDUCTANCESENSOR", "CONTACTSENSOR", "COSENSOR",
                      "EARTHQUAKESENSOR", "FIRESENSOR", "FLOWSENSOR",
                      "FOREIGNOBJECTDETECTIONSENSOR", "FROSTSENSOR", "GASSENSOR", "HEATSENSOR",
                      "HUMIDITYSENSOR", "IDENTIFIERSENSOR", "IONCONCENTRATIONSENSOR",
                      "LEVELSENSOR", "LIGHTSENSOR", "MOISTURESENSOR", "MOVEMENTSENSOR",
                      "OBSTACLESENSOR", "PHSENSOR", "PRESSURESENSOR", "RADIATIONSENSOR",
                      "RADIOACTIVITYSENSOR", "RAINSENSOR", "SMOKESENSOR", "SNOWDEPTHSENSOR",
                      "SOUNDSENSOR", "TEMPERATURESENSOR", "TRAINSENSOR",
                      "TURNOUTCLOSURESENSOR", "WHEELSENSOR", "WINDSENSOR"),
        "IfcTransformer": ("CHOPPER", "COMBINED", "CURRENT", "FREQUENCY", "INVERTER",
                           "RECTIFIER", "VOLTAGE"),
        "IfcHeatExchanger": ("PLATE", "SHELLANDTUBE", "TURNOUTHEATING"),
        "IfcUnitaryEquipment": ("AIRCONDITIONINGUNIT", "AIRHANDLER", "DEHUMIDIFIER",
                                "ROOFTOPUNIT", "SPLITSYSTEM"),
        "IfcPipeSegment": ("CULVERT", "FLEXIBLESEGMENT", "GUTTER", "RIGIDSEGMENT", "SPOOL"),
        "IfcValve": ("AIRRELEASE", "ANTIVACUUM", "CHANGEOVER", "CHECK", "COMMISSIONING",
                     "DIVERTING", "DOUBLECHECK", "DOUBLEREGULATING", "DRAWOFFCOCK", "FAUCET",
                     "FLUSHING", "GASCOCK", "GASTAP", "ISOLATING", "MIXING", "PRESSUREREDUCING",
                     "PRESSURERELIEF", "REGULATING", "SAFETYCUTOFF", "STEAMTRAP", "STOPCOCK"),
        "IfcPipeFitting": ("BEND", "CONNECTOR", "ENTRY", "EXIT", "JUNCTION", "OBSTRUCTION",
                           "TRANSITION"),
        "IfcCovering": ("CEILING", "CLADDING", "COPING", "FLOORING", "INSULATION", "MEMBRANE",
                        "MOLDING", "ROOFING", "SKIRTINGBOARD", "SLEEVING", "TOPPING",
                        "WRAPPING"),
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
        "IfcDistributionChamberElement": ("FORMEDDUCT", "INSPECTIONCHAMBER", "INSPECTIONPIT",
                                          "MANHOLE", "METERCHAMBER", "SUMP", "TRENCH",
                                          "VALVECHAMBER"),
        "IfcJunctionBox": ("DATA", "POWER"),
        "IfcOutlet": ("AUDIOVISUALOUTLET", "COMMUNICATIONSOUTLET", "DATAOUTLET", "POWEROUTLET",
                      "TELEPHONEOUTLET"),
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
        "IfcBeam": ("BEAM", "CORNICE", "DIAPHRAGM", "EDGEBEAM", "GIRDER_SEGMENT", "HATSTONE",
                    "HOLLOWCORE", "JOIST", "LINTEL", "PIERCAP", "SPANDREL", "T_BEAM"),
        "IfcColumn": ("COLUMN", "PIERSTEM", "PIERSTEM_SEGMENT", "PILASTER", "STANDCOLUMN"),
        "IfcSlab": ("APPROACH_SLAB", "BASESLAB", "FLOOR", "LANDING", "PAVING", "ROOF", "SIDEWALK",
                    "TRACKSLAB", "WEARING"),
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
        "IfcActuator": ("ELECTRICACTUATOR", "HANDOPERATEDACTUATOR", "HYDRAULICACTUATOR",
                        "PNEUMATICACTUATOR", "THERMOSTATICACTUATOR"),
        "IfcAlarm": ("BELL", "BREAKGLASSBUTTON", "LIGHT", "MANUALPULLBOX", "SIREN", "WHISTLE"),
        "IfcAudioVisualAppliance": ("AMPLIFIER", "CAMERA", "DISPLAY", "MICROPHONE", "PLAYER",
                                    "PROJECTOR", "RECEIVER", "SPEAKER", "SWITCHER",
                                    "TELEPHONE", "TUNER"),
        "IfcController": ("FLOATING", "MULTIPOSITION", "PROGRAMMABLE", "PROPORTIONAL",
                          "TWOPOSITION"),
        "IfcDoor": ("DOOR", "GATE", "TRAPDOOR"),
        "IfcLightFixture": ("DIRECTIONSOURCE", "POINTSOURCE", "SECURITYLIGHTING"),
        "IfcRailing": ("BALUSTRADE", "GUARDRAIL", "HANDRAIL"),
        "IfcSensor": ("CO2SENSOR", "CONDUCTANCESENSOR", "CONTACTSENSOR", "COSENSOR",
                      "FIRESENSOR", "FLOWSENSOR", "FROSTSENSOR", "GASSENSOR", "HEATSENSOR",
                      "HUMIDITYSENSOR", "IDENTIFIERSENSOR", "IONCONCENTRATIONSENSOR",
                      "LEVELSENSOR", "LIGHTSENSOR", "MOISTURESENSOR", "MOVEMENTSENSOR",
                      "PHSENSOR", "PRESSURESENSOR", "RADIATIONSENSOR", "RADIOACTIVITYSENSOR",
                      "SMOKESENSOR", "SOUNDSENSOR", "TEMPERATURESENSOR", "WINDSENSOR"),
        "IfcTransformer": ("CURRENT", "FREQUENCY", "INVERTER", "RECTIFIER", "VOLTAGE"),
        "IfcHeatExchanger": ("PLATE", "SHELLANDTUBE"),
        "IfcUnitaryEquipment": ("AIRCONDITIONINGUNIT", "AIRHANDLER", "DEHUMIDIFIER",
                                "ROOFTOPUNIT", "SPLITSYSTEM"),
        "IfcPipeSegment": ("CULVERT", "FLEXIBLESEGMENT", "GUTTER", "RIGIDSEGMENT", "SPOOL"),
        "IfcValve": ("AIRRELEASE", "ANTIVACUUM", "CHANGEOVER", "CHECK", "COMMISSIONING",
                     "DIVERTING", "DOUBLECHECK", "DOUBLEREGULATING", "DRAWOFFCOCK", "FAUCET",
                     "FLUSHING", "GASCOCK", "GASTAP", "ISOLATING", "MIXING", "PRESSUREREDUCING",
                     "PRESSURERELIEF", "REGULATING", "SAFETYCUTOFF", "STEAMTRAP", "STOPCOCK"),
        "IfcPipeFitting": ("BEND", "CONNECTOR", "ENTRY", "EXIT", "JUNCTION", "OBSTRUCTION",
                           "TRANSITION"),
        "IfcFurniture": ("CHAIR", "TABLE", "DESK", "BED", "FILECABINET", "SHELF", "SOFA"),
        "IfcCableCarrierSegment": ("CABLELADDERSEGMENT", "CABLETRAYSEGMENT",
                                   "CABLETRUNKINGSEGMENT", "CONDUITSEGMENT"),
        "IfcCableCarrierFitting": ("BEND", "CROSS", "REDUCER", "TEE"),
        "IfcCableSegment": ("BUSBARSEGMENT", "CABLESEGMENT", "CONDUCTORSEGMENT", "CORESEGMENT"),
        "IfcCommunicationsAppliance": ("ANTENNA", "COMPUTER", "FAX", "GATEWAY", "MODEM",
                                       "NETWORKAPPLIANCE", "NETWORKBRIDGE", "NETWORKHUB",
                                       "PRINTER", "REPEATER", "ROUTER", "SCANNER"),
        "IfcDistributionChamberElement": ("FORMEDDUCT", "INSPECTIONCHAMBER", "INSPECTIONPIT",
                                          "MANHOLE", "METERCHAMBER", "SUMP", "TRENCH",
                                          "VALVECHAMBER"),
        "IfcJunctionBox": ("DATA", "POWER"),
        "IfcOutlet": ("AUDIOVISUALOUTLET", "COMMUNICATIONSOUTLET", "DATAOUTLET", "POWEROUTLET",
                      "TELEPHONEOUTLET"),
        "IfcDiscreteAccessory": ("ANCHORPLATE", "BRACKET", "SHOE"),
        "IfcElectricDistributionBoard": ("CONSUMERUNIT", "DISTRIBUTIONBOARD",
                                         "MOTORCONTROLCENTRE", "SWITCHBOARD"),
        "IfcElectricFlowStorageDevice": ("BATTERY", "CAPACITORBANK", "HARMONICFILTER",
                                         "INDUCTORBANK", "UPS"),
        "IfcCovering": ("CEILING", "CLADDING", "FLOORING", "INSULATION", "MEMBRANE", "MOLDING",
                        "ROOFING", "SKIRTINGBOARD", "SLEEVING", "WRAPPING"),
        "IfcElementAssembly": ("ACCESSORY_ASSEMBLY", "ARCH", "BEAM_GRID", "BRACED_FRAME",
                               "GIRDER", "REINFORCEMENT_UNIT", "RIGID_FRAME", "SLAB_FIELD",
                               "TRUSS"),
        "IfcBeam": ("BEAM", "JOIST", "HOLLOWCORE", "LINTEL", "SPANDREL", "T_BEAM"),
        "IfcColumn": ("COLUMN", "PILASTER"),
        "IfcSlab": ("BASESLAB", "FLOOR", "LANDING", "ROOF"),
        "IfcMember": ("BRACE", "CHORD", "COLLAR", "MEMBER", "MULLION", "PLATE", "POST", "PURLIN",
                      "RAFTER", "STRINGER", "STRUT", "STUD"),
        "IfcBuildingElementProxy": ("COMPLEX", "ELEMENT", "PARTIAL", "PROVISIONFORVOID",
                                    "PROVISIONFORSPACE"),
        "IfcSpace": ("SPACE", "PARKING", "GFA", "INTERNAL", "EXTERNAL"),
        "IfcSpatialZone": ("CONSTRUCTION", "FIRESAFETY", "LIGHTING", "OCCUPANCY", "SECURITY",
                           "THERMAL", "TRANSPORT", "VENTILATION"),
    },
}  # fmt: skip


DEPRECATED: dict[str, dict[str, dict[str, str]]] = {
    "IFC4X3_ADD2": {
        "IfcCableCarrierFitting": {"TEE": "JUNCTION", "CROSS": "JUNCTION", "REDUCER": "TRANSITION"},
        "IfcSpace": {"INTERNAL": "SPACE", "EXTERNAL": "SPACE"},
        "IfcBuildingElementProxy": {
            "PROVISIONFORSPACE": "USERDEFINED",
            "PROVISIONFORVOID": "USERDEFINED",
        },
    },
}
"""Values a schema still lists but deprecates, and what to write instead (buildingSMART rule
IFC102): IFC 4.3 folds tees and crosses into ``JUNCTION`` and reducers into ``TRANSITION``;
a proxy's provisions have no replacement, so they become ``USERDEFINED``."""

PROPERTY_ENUMERATIONS: dict[str, dict[str, tuple[str, ...]]] = {
    "IFC4X3_ADD2": {
        "PEnum_ConduitShapeType": ("CIRCULAR", "OVAL", "OTHER", "NOTKNOWN", "UNSET"),
        "PEnum_ElementStatus": ("DEMOLISH", "EXISTING", "NEW", "TEMPORARY", "OTHER", "NOTKNOWN",
                                "UNSET"),
    },
    "IFC4": {
        "PEnum_ConduitShapeType": ("CIRCULAR", "OVAL", "OTHER", "NOTKNOWN", "UNSET"),
        "PEnum_ElementStatus": ("NEW", "EXISTING", "DEMOLISH", "TEMPORARY", "OTHER", "NOTKNOWN",
                                "UNSET"),
    },
}  # fmt: skip
"""The standard property enumerations the library writes, as each schema defines them: a
property whose value kind is one of these is written as an ``IfcPropertyEnumeratedValue``
(buildingSMART rule PSE001)."""


class MappingError(ICTDesignError):
    """A class or predefined type the mapping does not know."""


def resolve(
    schema: str, ifc_class: str, predefined: str, *, object_type: str = ""
) -> tuple[str, str]:
    """The predefined type and object type to write for ``schema``: the IFC4X3 value where the
    schema has it, else ``USERDEFINED`` with the object type (or the IFC4X3 name) in
    ``ObjectType``. A value the schema deprecates becomes its replacement (``DEPRECATED``).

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
    old, predefined = (
        predefined,
        DEPRECATED.get(schema, {}).get(ifc_class, {}).get(predefined, predefined),
    )
    if predefined == "USERDEFINED":
        return predefined, object_type or old
    if predefined in values:
        return predefined, object_type
    return "USERDEFINED", object_type or predefined
