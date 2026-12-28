"""Pathway assemblies in IFC (#519, phase 3): accessories aggregated under each piece,
hardware counted in a property set, the assembly type named on every piece."""

from collections import Counter

import pytest

from ictdesign.ifc.model import ifc_model
from ictdesign.parts.assembly import parent_key
from ictdesign.pathways.assemblies import bom
from ictdesign.pathways.components import ComponentError
from ictdesign.pathways.trapezes import fit_trapezes
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect
from ictdesign.supports.strut import rod

from .ifc_room import needs_ifc, room


def _psets(e) -> dict:
    return {name: dict(props) for name, props in e.psets}


def test_every_piece_names_its_assembly_type():
    m = ifc_model(*room())
    pieces = [e for e in m.elements if e.key.startswith(("pathway:", "fitting:", "riser:"))
              and not e.parent]  # fmt: skip
    assert pieces
    for e in pieces:
        assert "ICT_Assembly" in _psets(e), e.key


def test_accessories_are_parts_and_hardware_is_counted():
    lay, plant = room()
    m = ifc_model(lay, plant)
    acc = [e for e in m.elements if e.ifc_class == "IfcDiscreteAccessory"]
    assert acc
    for e in acc:
        assert e.parent == parent_key(e.key) and not e.geometry
        assert e.origin == m.element(e.parent).origin
    # Every accessory of the bill of materials is written once, except a trapeze's strut and
    # rods, which the export already writes as members with their own shape.
    counts = {slug: q for q, unit, slug, _, level in bom(lay) if level == "accessory"
              and unit == "each" }  # fmt: skip
    written: dict[str, int] = {}
    for e in acc:
        slug = _psets(e)["ICT_Part"]["Part"][1]
        written[slug] = written.get(slug, 0) + 1
    assert written == counts
    support = next(e for e in m.elements if e.predefined == "SUPPORTINGASSEMBLY")
    hardware = _psets(support)["ICT_Hardware"]
    assert hardware["generic:hex-nut-3-8"] == ("IfcInteger", 4)  # two rods, two each
    assert not any(e.key.startswith(f"{support.key}/strut") for e in acc)


def test_ifc4_writes_accessories_as_userdefined():
    m = ifc_model(*room(), schema="IFC4")
    kinds = {(e.predefined, e.object_type) for e in m.elements
             if e.ifc_class == "IfcDiscreteAccessory"}  # fmt: skip
    # the runway tee's junction kits, and the conduit's coupling, straps and ends
    assert kinds == {("USERDEFINED", k) for k in ("JUNCTIONKIT", "COUPLING", "CONDUITCLAMP",
                                                  "BOXCONNECTOR", "BUSHING")}  # fmt: skip


def test_a_pull_box_is_a_junction_box_with_its_ends():
    from ictdesign.pathways.drops import PullBox

    lay, plant = room()
    feed = next(w for w in lay.pathways if w.product.startswith("conduit:"))
    (x0, y0), (x1, y1) = feed.points[:2]
    lay.pathway_items.append(PullBox("PB-1", (x0 + x1) / 2, (y0 + y1) / 2, feed.name))
    m = ifc_model(lay, plant)
    box = m.element("pull-box:PB-1")
    assert (box.ifc_class, box.predefined, box.tag) == ("IfcJunctionBox", "POWER", "PB-1")
    assert box.geometry[0].box[3] == 203.2  # 8 x 1 in
    ends = [e for e in m.elements if e.parent == box.key]
    assert sorted(e.object_type for e in ends) == ["BOXCONNECTOR"] * 2 + ["BUSHING"] * 2


@needs_ifc
def test_accessories_aggregate_under_their_piece_in_the_file():
    from ictdesign.ifc.write import to_ifc

    f = to_ifc(*room(), issued="2026-12-13")
    acc = f.by_type("IfcDiscreteAccessory")
    assert acc
    for a in acc:
        parent = a.Decomposes[0].RelatingObject
        assert parent.is_a("IfcCableCarrierSegment") or parent.is_a("IfcCableCarrierFitting") \
            or parent.is_a("IfcElementAssembly")  # fmt: skip
        assert a.ObjectPlacement.PlacementRelTo == parent.ObjectPlacement
        assert a.Representation is None


def test_pathways_side_by_side_hang_from_one_trapeze_when_shared():
    from ictdesign.pathways.assemblies import bom
    from ictdesign.pathways.trapezes import trapezes
    from ictdesign.spaces.floor import Floor, Layout, Pathway, rect

    hall = Layout(Floor("Corridor", rect(0, 0, 8000, 4000), ceiling_mm=3300))
    for n in range(4):
        points = ((400, 1000 + 160 * n), (7600, 1000 + 160 * n))
        hall.pathways.append(Pathway(f"C-{n + 1}", points, 55.8, 2800, product="conduit:emt-53"))

    def drawn(model, kind):
        return [e for e in model.elements if e.ifc_class == kind]

    own, shared = ifc_model(hall), ifc_model(hall, share=True)
    want = trapezes(hall, share=True)
    held = drawn(shared, "IfcElementAssembly")
    assert [e.key for e in held] == [t.frame.name for t in want]
    assert len(drawn(own, "IfcElementAssembly")) == 4 * len(held)
    assert all(len(e.supports) == 4 for e in held)  # one trapeze, four conduits
    rods = [e for e in drawn(shared, "IfcMember") if e.name.startswith("Threaded rod")]
    assert len(rods) == 2 * len(held)

    # Every conduit is still clamped to it, as the bill of materials counts them.
    clamps = [e for e in drawn(shared, "IfcDiscreteAccessory") if "strut clamp" in e.name]
    counted = sum(q for q, _, part, *_ in bom(hall, share=True) if part.endswith("conduit-clamp"))
    assert len(clamps) == counted == 4 * len(held)


def _two_tiers():
    """Two ladder trays, one over the other, whose shared trapezes need larger rods in places."""
    lay = Layout(Floor("Hall", rect(0, 0, 10000, 6000), ceiling_mm=4000))
    for name, z in (("Data", 3400), ("Power", 3000)):
        lay.pathways.append(Pathway(name, ((2000, 500), (2000, 5500)), 304.8, z,
                                    product="generic:ladder-12x4"))  # fmt: skip
    return lay


def test_shared_trapezes_are_drawn_on_the_rods_picked():
    lay = _two_tiers()
    hung = [t for t, _ in fit_trapezes(lay, share=True)]
    assert len({h.size for t in hung for h in t.frame.hangers}) > 1
    m = ifc_model(lay, hung=hung)
    supports = [e for e in m.elements if e.predefined == "SUPPORTINGASSEMBLY"]
    assert [e.key for e in supports] == [t.frame.name for t in hung]
    for t in hung:
        parts = [e for e in m.elements if e.parent == t.frame.name and e.geometry]
        rods = [e for e in parts if e.name.startswith("Threaded rod")]
        assert [e.name for e in rods] == [rod(h.size).name for h in t.frame.hangers]
        assert len(parts) == len(rods) + 2  # a strut for each tray
        for e, h, (x, y) in zip(rods, t.frame.hangers, t.rods, strict=True):
            bx, by, bz, wide, deep, high = e.geometry[0].box
            assert wide == deep == pytest.approx(rod(h.size).diameter_mm, abs=0.01)
            (ux, uy), mid = e.x_axis, (bx + wide / 2, by + deep / 2)
            assert e.origin[0] + mid[0] * ux - mid[1] * uy == pytest.approx(x, abs=0.01)
            assert -(e.origin[1] + mid[0] * uy + mid[1] * ux) == pytest.approx(y, abs=0.01)
            assert e.origin[2] + bz == pytest.approx(h.bottom_mm, abs=0.01)
            assert high == pytest.approx(h.length_mm, abs=0.01)


def test_the_model_counts_what_the_parts_list_does():
    lay = _two_tiers()
    hung = [t for t, _ in fit_trapezes(lay, share=True)]
    m = ifc_model(lay, hung=hung)
    want = {slug: q for q, _, slug, _, _ in bom(lay, hung=hung)}
    got: Counter[str] = Counter()
    for e in m.elements:
        if e.ifc_class == "IfcDiscreteAccessory":
            got[_psets(e)["ICT_Part"]["Part"][1]] += 1
        for slug, value in _psets(e).get("ICT_Hardware", {}).items():
            got[slug] += value[1]
    assert "generic:beam-clamp-1-2" in got and "generic:hold-down-clip" in got
    assert got == {slug: want[slug] for slug in got}
    keys = [e.key for e in m.elements]
    assert len(keys) == len(set(keys))
    by_name = {g.name: g.members for g in m.groups}
    assert hung[0].frame.name in by_name[hung[0].holds[0].pathway]
    with pytest.raises(ComponentError, match="leave out"):
        ifc_model(lay, hung=hung[1:])


@needs_ifc
def test_a_shared_trapeze_is_read_back_with_every_run_it_holds():
    from ictdesign.ifc.read import from_ifc
    from ictdesign.ifc.write import to_ifc

    lay = _two_tiers()
    hung = [t for t, _ in fit_trapezes(lay, share=True)]
    f = to_ifc(lay, hung=hung, issued="2026-12-28")
    read = from_ifc(f)
    held = [e for e in read.elements if e.predefined == "SUPPORTINGASSEMBLY"]
    assert len(held) == len(hung) and {len(e.supports) for e in held} == {2}
