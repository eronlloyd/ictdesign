One part breakdown for racks and devices in the drawings, IFC, IngeTrazo and NetBox: rack, device,
module bay, module and port, with the frame's uprights, handles and vents, each under one id.
`draw.parts` lists the parts of a drawing (`part_tree`) and draws what repeats once (`Blocks`), and
`spaces.device_faces.face_tree` gives those of a device. An `.igz` rack now has its ports, bays and
handles as components, and an IFC rack its uprights, base and top as parts (#1061).
A floor has the same rooms, rows of racks and pathway runs as groups in its plan (`floor_plan`, or
`grouped=False` for loose shapes), in IFC (`IfcGroup`) and in an `.igz` file.
