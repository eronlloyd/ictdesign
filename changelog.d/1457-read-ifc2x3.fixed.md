`read_ifc` and `site_from_ifc` read IFC2X3 files, which Revit exports by default. They stopped with
an error before. Ducts, trays and lights, which IFC2X3 tells apart only by their types, get the
classes the later schemas have for them, so a site has them as it has those of an IFC4 file (#1457).
