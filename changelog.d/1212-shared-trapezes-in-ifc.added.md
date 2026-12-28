`ifc_model`, `to_ifc`, `beside_model` and `to_ifc_beside` take the trapezes to draw as `hung=`, such as those
`pathways.trapezes.fit_trapezes` or `PowerCooling.supports` picks. Trays and busways that line up then hang
from one trapeze in the IFC model, with every rod at its own size, and its clips, nuts and anchors match the
parts list. `planning.floor.hall_parts.model` does it with `share=True`. See
[Put power and cooling on a hall plan](https://docs.ictdesign.dev/howto/power-and-cooling/) (#1212).
