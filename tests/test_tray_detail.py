"""Baskets and ventilated trays drawn in fine detail."""

import math

import pytest

from ictdesign.ifc.model import IfcModelError, ifc_model
from ictdesign.spaces.floor import Floor, Layout, Pathway, rect


def segments(product="generic:basket-12x4", points=((200, 600), (2600, 600)), **kwargs):
    lay = Layout(Floor("Hall", rect(0, 0, 4000, 4000), ceiling_mm=3200))
    lay.pathways.append(Pathway("T", points, product=product, elevation_mm=2600, **kwargs))
    return lay


def shapes(model, ifc_class):
    return [e.geometry for e in model.elements if e.ifc_class == ifc_class and e.geometry]


def test_a_basket_is_drawn_wire_by_wire():
    lay = segments()
    [usual] = shapes(ifc_model(lay), "IfcCableCarrierSegment")
    [fine] = shapes(ifc_model(lay, detail="fine"), "IfcCableCarrierSegment")
    assert len(usual) == 1
    assert {g.kind for g in fine} == {"disk"}
    across = [g for g in fine if len(g.path) == 4]
    assert len(across) == round((2400 - 101.6) / 101.6) + 1  # a wire every 4 in


def test_a_baskets_bend_is_wire_too_and_as_wide_as_the_tray():
    lay = segments(points=((500, 500), (500, 2500), (2500, 2500)))
    [bend] = shapes(ifc_model(lay, detail="fine"), "IfcCableCarrierFitting")
    assert {g.kind for g in bend} == {"disk"}
    for g in bend:
        if len(g.path) == 4 and g.path[0][2] > g.path[1][2]:
            assert math.dist(g.path[1], g.path[2]) >= 304.8 - 1


def test_a_ladder_is_the_same_in_both():
    lay = segments("generic:ladder-12x4")
    assert ifc_model(lay).elements == ifc_model(lay, detail="fine").elements


def test_an_unknown_detail_is_refused():
    with pytest.raises(IfcModelError):
        ifc_model(segments(), detail="finest")
