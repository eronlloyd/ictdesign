"""Our plant written back onto a civil sheet (#743, phase 6).

``overlay_drawing(review, calibration, page_size)`` draws a reviewed duct bank's fiber routing
plan in the sheet's own frame (mm from its top left, the page's size), so it lands on the civil
linework it was read from: every planned cable along its path, side by side where several
share a run, with its name, type, length and ducts; each structure circled (those a revision
added or moved called out with their tags); and a block that says what the layer is, with the
library's credit and notice. Everything is on the layer ``ICT-OVERLAY`` and its sublayers.

``overlay_pdf(pdf, review, calibration)`` writes it onto the civil page: the original page
untouched underneath, ours on top inside optional content groups a viewer lists in its layer
panel and can switch off, next to the civil layers already there. ``separate=True`` gives the
overlay alone on a page of the same size instead, for a viewer's overlay or compare tools. Over
a scanned page it works the same; the calibration then comes from two points picked by hand.
Needs ``ictdesign[pdf,markups]``.

>>> from ictdesign.audit import checklist
>>> from ictdesign.underlay import calibrate, linework, synth
>>> from ictdesign.underlay.ductbank import read_ductbank
>>> from ictdesign.underlay.features import read_civil
>>> from ictdesign.underlay.review import Cable, review
>>> s = synth(3, problems=())
>>> cal = calibrate.fit([(s.to_page(x.point), x.point) for x in s.structures])
>>> civil = read_civil(s.pdf, cal)
>>> r = review(read_ductbank(civil).site, checklist("osp-ductbank"), civil=civil,
...            cables=[Cable("F-1", "loose-tube-144", "Building A", "Building B")])
>>> out = overlay_pdf(s.pdf, r, cal)
>>> sorted({p.layer for p in linework.read_linework(out) if p.layer.startswith("ICT")})
['ICT-OVERLAY', 'ICT-OVERLAY-CABLES', 'ICT-OVERLAY-STRUCTURES']
"""

import math
from collections.abc import Iterable
from typing import TYPE_CHECKING, Any

from ..geometry.plan import line_length, offset_curve, point_along
from .calibrate import PT_MM

if TYPE_CHECKING:  # pragma: no cover - for the type checker only
    from ..draw import Drawing
    from .calibrate import Calibration
    from .review import Change, Review


__all__ = ["LAYER", "CABLE_COLORS", "overlay_drawing", "overlay_pdf"]

LAYER = "ICT-OVERLAY"
CABLE_COLORS = ("#e8590c", "#1971c2", "#2f9e44", "#9c36b5", "#c2255c", "#0c8599")
_DUCT_COLOR = "#6a3d9a"  # runs drawn without cables: a layout still to be cabled
GAP_MM = 1.4  # between cables sharing a run, on paper
WIDTH_MM = 0.7  # a cable's line on paper


def _paper(cal, h_pt: float, p):
    x, y = cal.to_page(p)
    return (round(x * PT_MM, 3), round((h_pt - y) * PT_MM, 3))


def overlay_drawing(
    rv: "Review",
    calibration: "Calibration",
    page_size: tuple[float, float],
    *,
    changes: "Iterable[Change]" = (),
    title: str = "Fiber routing overlay",
) -> "Drawing":
    """The fiber routing plan of a reviewed duct bank, drawn in a sheet's frame.

    Parameters
    ----------
    rv
        The ``review.Review``, its cables placed.
    calibration
        The sheet's tie to the site grid.
    page_size
        The sheet's page size, points.
    changes
        The ``review.Change``\\s to call out.
    title
        The overlay's title.

    Returns
    -------
    Drawing
        The overlay, in mm on a page of the sheet's size.
    """
    from ..cabling.osp import length_m
    from ..draw import Circle, Drawing, Layer, Polyline, Rect, Text
    from ..refsheets.layout import notice

    w_pt, h_pt = page_size
    d = Drawing(units="mm", font=2.5, stroke=0.25, title=title,
                layers={LAYER: Layer(6, label=LAYER),
                        f"{LAYER}/cables": Layer(6, label=f"{LAYER}-CABLES"),
                        f"{LAYER}/ducts": Layer(6, label=f"{LAYER}-DUCTS"),
                        f"{LAYER}/structures": Layer(6, label=f"{LAYER}-STRUCTURES")})  # fmt: skip
    d.view = (0.0, 0.0, w_pt * PT_MM, h_pt * PT_MM)
    site = rv.site
    routes = {x.name: x for x in site.pathways}
    sharing: dict[str, list[str]] = {}
    for pl in site.cables:
        for n in pl.path:
            sharing.setdefault(n, []).append(pl.name)
    positions = {}
    if rv.assignment is not None:
        positions = {c: {r: p.name for r, p in ps}
                     for c, ps in rv.assignment.positions.items()}  # fmt: skip
    common = max((n for n in sharing if n in routes and len(sharing[n]) == len(site.cables)),
                 key=lambda n: routes[n].length_m, default=None)  # fmt: skip
    for k, pl in enumerate(site.cables):
        color = CABLE_COLORS[k % len(CABLE_COLORS)]
        for n in pl.path:
            route = routes.get(n)
            if route is None:
                continue
            pts = [_paper(calibration, h_pt, p) for p in route.points]
            names = sharing[n]
            i = names.index(pl.name)
            off = (i - (len(names) - 1) / 2) * GAP_MM
            line = offset_curve(pts, off) if off else pts
            d.add(
                Polyline(
                    tuple(line),
                    stroke=color,
                    width=WIDTH_MM,
                    layer=f"{LAYER}/cables",
                    title=f"{pl.name} in {n} {positions.get(pl.name, {}).get(n, '')}",
                )
            )
        # Labels stacked beside the longest run every cable shares (else the cable's longest).
        n = common or max((x for x in pl.path if x in routes), key=lambda x: routes[x].length_m)
        pts = [_paper(calibration, h_pt, p) for p in routes[n].points]
        (x, y), ang = point_along(pts, line_length(pts) / 2)
        rot = float(ang)
        if rot > 90 or rot < -90:
            rot += 180 if rot < 0 else -180
        ducts = ", ".join(sorted(set(positions.get(pl.name, {}).values())))
        text = (f"{pl.name} · {pl.cable} · {length_m(site, pl):.0f} m"
                + (f" · duct {ducts}" if ducts else ""))  # fmt: skip
        o = GAP_MM * len(sharing[n]) / 2 + 3.0 + k * 3.0  # each label a line further out
        d.add(Text(x + math.sin(math.radians(rot)) * o, y - math.cos(math.radians(rot)) * o,
                   text, 2.2, color=color, rotate=rot, layer=f"{LAYER}/cables"))  # fmt: skip
    # Runs no cable takes (a layout still to be cabled) are drawn dashed, with their ends tagged.
    tagged = set()
    for route in site.pathways:
        if route.name in sharing or not hasattr(route, "ducts"):
            continue
        pts = [_paper(calibration, h_pt, p) for p in route.points]
        d.add(Polyline(tuple(pts), stroke=_DUCT_COLOR, width=WIDTH_MM, dash=True,
                       layer=f"{LAYER}/ducts",
                       title=f"{route.name}: ({route.ducts}) ducts, "
                             f"{route.a} to {route.b}"))  # fmt: skip
        (x, y), ang = point_along(pts, line_length(pts) / 2)
        rot = float(ang)
        if rot > 90 or rot < -90:
            rot += 180 if rot < 0 else -180
        o = 3.0
        d.add(Text(x + math.sin(math.radians(rot)) * o, y - math.cos(math.radians(rot)) * o,
                   f"{route.name} · ({route.ducts}) ducts · {route.length_m:.0f} m", 2.2,
                   color=_DUCT_COLOR, rotate=rot, layer=f"{LAYER}/ducts"))  # fmt: skip
        tagged |= {route.a, route.b}
    moved = {t for c in changes for t in c.refs}
    for s in site.structures:
        x, y = _paper(calibration, h_pt, s.point)
        new = s.tag in moved
        d.add(
            Circle(
                x,
                y,
                2.4,
                stroke=CABLE_COLORS[0] if new else "#000000",
                width=0.35,
                fill="none",
                layer=f"{LAYER}/structures",
            ),
            *(
                [
                    Text(
                        x + 3.2,
                        y - 3.2,
                        f"{s.tag} (revised)",
                        2.2,
                        anchor="start",
                        color=CABLE_COLORS[0],
                        layer=f"{LAYER}/structures",
                    )
                ]
                if new
                else [
                    Text(
                        x + 3.2,
                        y - 3.2,
                        s.tag,
                        2.2,
                        anchor="start",
                        color=_DUCT_COLOR,
                        layer=f"{LAYER}/structures",
                    )
                ]
                if s.tag in tagged
                else []
            ),
        )
    bx, by = 30.0, 30.0
    lines = [title.upper(), "ICT layer over the civil sheet; switch it off in the layer panel.",
             *(f"{pl.name}: {pl.cable}, {' > '.join(pl.path)}" for pl in site.cables),
             "Generated by ictdesign.dev from the sheet's linework; verify before use.",
             notice()]  # fmt: skip
    hgt = 4.0 + 3.6 * len(lines)
    d.add(Rect(bx, by, 150.0, hgt, stroke="#000000", width=0.25, fill="#ffffff", layer=LAYER))
    for i, t in enumerate(lines):
        d.add(Text(bx + 3, by + 5 + 3.6 * i, t, 3.0 if i == 0 else 2.4, anchor="start",
                   layer=LAYER))  # fmt: skip
    return d


def _merge_oc(root, extra) -> None:
    """Add the optional content groups of ``extra`` (an ``/OCProperties``) to ``root``'s."""
    from pypdf.generic import ArrayObject, DictionaryObject, NameObject

    extra = extra.get_object()
    if "/OCProperties" not in root:
        root[NameObject("/OCProperties")] = extra
        return
    oc = root["/OCProperties"].get_object()
    groups = oc.setdefault(NameObject("/OCGs"), ArrayObject())
    for g in extra.get("/OCGs", []):
        groups.append(g)
    d, ed = oc.setdefault(NameObject("/D"), DictionaryObject()), extra.get("/D", {})
    for key in ("/Order", "/ON", "/OFF"):
        if key in ed:
            target = d.setdefault(NameObject(key), ArrayObject())
            target.extend(ed[key])


def overlay_pdf(
    pdf: bytes,
    rv: "Review",
    calibration: "Calibration",
    page: int = 0,
    *,
    changes: "Iterable[Change]" = (),
    separate: bool = False,
    title: str = "Fiber routing overlay",
) -> bytes:
    """The civil sheet with the fiber routing plan on top, as its own layers.

    Parameters
    ----------
    pdf
        The civil sheet.
    rv
        The ``review.Review``, its cables placed.
    calibration
        The sheet's tie to the site grid.
    page
        The page, from 0.
    changes
        ``review.Change``\\s to call out.
    separate
        Whether to give the overlay alone, on a page of the sheet's size.
    title
        The overlay's title.

    Returns
    -------
    bytes
        The PDF.
    """
    import io

    import pypdf

    from ..draw.pdf import pdf_pages
    from ..refsheets.layout import notice
    from .linework import page_size

    size = page_size(pdf, page)
    d = overlay_drawing(rv, calibration, size, changes=changes, title=title)
    layer = pdf_pages([d], title=title, invariant=True, keywords=(notice(),),
                      subject="ICT overlay on a civil sheet")  # fmt: skip
    if separate:
        return layer
    reader = pypdf.PdfReader(io.BytesIO(layer))
    writer = pypdf.PdfWriter(clone_from=pypdf.PdfReader(io.BytesIO(bytes(pdf))))
    target = writer.pages[page]
    box = target.mediabox
    if float(box.left) or float(box.bottom):
        target.merge_translated_page(reader.pages[0], float(box.left), float(box.bottom))
    else:
        target.merge_page(reader.pages[0])
    root: Any = reader.trailer["/Root"]
    oc: Any = root.get_object().get("/OCProperties")
    if oc is not None:
        # The groups were copied with the page's resources; point the catalog at those copies.
        resources: Any = target["/Resources"]
        props: Any = resources.get_object().get("/Properties", {})
        copied = {str(v.get_object().get("/Name")): v for v in props.values()}
        groups = [copied.get(str(g.get_object().get("/Name")), g) for g in oc["/OCGs"]]
        from pypdf.generic import ArrayObject, DictionaryObject, NameObject

        def mapped(arr):
            out = ArrayObject()
            for x in arr:
                if isinstance(x.get_object(), ArrayObject):
                    out.append(mapped(x.get_object()))
                else:
                    out.append(copied.get(str(x.get_object().get("/Name")), x))
            return out

        dflt = oc["/D"]
        extra = DictionaryObject({
            NameObject("/OCGs"): ArrayObject(groups),
            NameObject("/D"): DictionaryObject({
                NameObject(k): mapped(dflt[k]) for k in ("/Order", "/ON", "/OFF") if k in dflt}),
        })  # fmt: skip
        _merge_oc(writer._root_object, extra)
    writer.add_metadata({"/Keywords": notice()})
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()
