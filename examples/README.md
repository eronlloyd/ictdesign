# Examples

Scripts that use the library end to end. Run any of them from the repository root with
`python examples/<folder>/<script>.py`; each says at the top what it writes. They are also the
source of the images in the docs (`python scripts/docs_images.py` regenerates those), so copy one
as a starting point for your own work.

| Script | What it does | Docs |
|---|---|---|
| `channel/draw_channel.py` | The tutorial's channel: two switches, LC cords and a 1.2 km link through two panels, drawn with its loss budget | [Tutorial](https://www.ictdesign.dev/intro/tutorial01/) |
| `channel/link.toml` | A channel as TOML, for `ictutils channel` | [Command line](https://www.ictdesign.dev/howto/command-line/) |
| `catalog/make_catalog.py` | A cable assembly catalog from `catalog/skus.toml`: index, spec sheets, kit sheets and a PDF | [Catalog](https://www.ictdesign.dev/howto/catalog/) |
| `racks/cabinet_views.py` | A network cabinet in plan, side, front and rear views with its clearances, and its elevations with ports | [Data hall](https://www.ictdesign.dev/howto/floor-plan/) |
| `floor/data_hall.py` | A data hall: floor, grids, spaces and the cabling hierarchy, rows in hot and cold aisles, perforated tiles, telecom and power pathways, cable routes to the MDA, layout checks (and a copy with a mistake for each), capacity studies both ways, NetBox JSON, DXF and a PDF set | [Data hall](https://www.ictdesign.dev/howto/floor-plan/) |
| `floor/hall_views.py` | The same hall in height: pathway tiers, lights and sprinklers, cold aisle containment, ICT pathway zones that follow their spaces, height checks (and a copy with a mistake for each), row elevations and sections | [Coordinate a data hall in height](https://www.ictdesign.dev/howto/hall-views/) |
| `floor/sample_floors.py` | Two made-up floors as an architect's IFC models, with furniture, fire ratings and labeled telecom rooms: six apartments with an IDF off the corridor, and an office suite with a reception desk, seven cubicles, three private offices, a TR and a conference room. Needs `ictdesign[ifc]` | [Work areas](https://www.ictdesign.dev/reference/cabling/work_areas/) |
| `sheets/h100_su.py` | A 23-sheet Division 27 construction set for one NVIDIA DGX H100 scalable unit in a fictional colocation hall: cover and index, notes and design basis, plans, enlarged plans, elevations, a section, rack elevations, bonding and single lines, schedules and MEP coordination sheets, with a title block on every sheet, as one PDF | [Drawing sets](https://www.ictdesign.dev/howto/drawing-sets/) |
| `sheets/su_cables.py` | The cable assemblies one scalable unit of each of nine NVIDIA DGX SuperPOD reference architectures takes, by fabric: 13 A3 sheets with every cord drawn, the optic at each end, NVIDIA's part, the count and what it rests on, then the cord lengths, the checks against NVIDIA's totals and the documents, as one PDF | [NVIDIA cable sheets](https://www.ictdesign.dev/resources/nvidia-cable-sheets/) |
| `guides/h100_cluster.py` | The explanatory figures of the H100 cluster design guide: how a cluster is nested, the four networks a node joins, one switch on a rail against three across rails, and what a scalable unit holds, with every count from `network.rail` | [Designing an NVIDIA H100 cluster](https://www.ictdesign.dev/resources/design-guides/h100-cluster/) |
| `blog/trace.py` | The path trace of one channel through two patch panels and an MPO trunk, drawn from the sample TRACE record `docs/blog/files/row-a.trace.toml` | [Introducing TRACE](https://www.ictdesign.dev/blog/2026/12/10/trace/) |
| `live/equipment.py` | Equipment for live pages: a four-port module whose ports show their state, with the stylesheet a page uses to change state without a redraw; three rack units patched with catalog cords hung to their length; a generic fiber tester with a screen | [Live equipment](https://www.ictdesign.dev/howto/live-equipment/) |
| `capacity/plan.py` | A building's capacity plan from `capacity/dc1-rev-a.toml` and `dc1-rev-b.toml`: each discipline's figures with the parameters behind them, the problems found, open assumptions by owner and the changes between revisions, as Markdown | [Capacity plan](https://www.ictdesign.dev/howto/capacity-plan/) |
| `reference/thumbnails.py` | A thumbnail for each area of the API reference, each drawn by that area's own code and fitted in the same 16:10 frame on white | [API reference](https://www.ictdesign.dev/reference/) |

PDF output needs `pip install ictdesign[pdf]` and DXF output `ictdesign[dxf]`; the scripts skip them without.
