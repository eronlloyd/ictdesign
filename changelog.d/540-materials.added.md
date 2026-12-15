Style files now color 3D views and IFC files: `draw.Material` (color, transparency, edges) on a
`Style`, chosen per element by `draw.styles.material_of`, drives `ifc.view.model_view(style=)`
and the IFC writer's surface styles (`ifc.write.to_ifc(style=)`, `model_to_ifc(style=)`). The
built-in phases style grays existing work and shows work to be removed see-through in 3D.
Without a style sheet the output is unchanged.
