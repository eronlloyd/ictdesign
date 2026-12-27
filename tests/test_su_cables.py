"""One SU's cords and optics, against NVIDIA's published tables and the fabrics in network.rail."""

import pytest

from ictdesign.cabling.build import parse
from ictdesign.data import rows
from ictdesign.network.rail import superpods
from ictdesign.network.su_cables import (
    SuCablesError,
    architectures,
    cord_lengths,
    cord_part_number,
    open_questions,
    published_totals,
    su_counts,
    su_part_types,
    su_parts,
)

SLUGS = list(architectures())
# Where the counts differ from NVIDIA's table, by how much. Each has an open question.
DIFFER = {
    ("dgx-b300-xdr", "compute switch optics"): 270,
    ("dgx-rubin-nvl8", "compute switch optics"): 270,
    ("dgx-rubin-nvl8", "in-band cords"): -288,
}


def test_the_counts_reproduce_nvidias_totals():
    found = {(t.architecture, t.name): t.difference for s in SLUGS for t in published_totals(s)}
    assert {k: d for k, d in found.items() if d} == DIFFER
    assert set(rows_of("total")) == {a for a, _ in found}
    for slug, _ in DIFFER:
        assert open_questions(slug)


def rows_of(table):
    return [r["architecture"] for r in rows("su_cables", table)]


def test_h100_compute_by_hand():
    # Four SUs of 32 nodes less one for the fabric manager: 127 nodes of 8 ports take 1,016
    # cords to the leaves, and 32 leaves of 32 uplinks take 1,024 to the spines.
    cords = next(t for t in published_totals("dgx-h100") if t.name == "compute cords")
    assert cords.counted == 127 * 8 + 32 * 32 == cords.published


@pytest.mark.parametrize("slug", SLUGS)
def test_node_cords_match_the_fabric_in_superpods(slug):
    a = architectures()[slug]
    pod = superpods()[a.superpod]
    assert a.nodes_per_su == pod["nodes_per_su"]
    cords = next(
        c for c in su_counts(slug) if (c.fabric, c.item) == ("compute", "node to leaf cord")
    )
    assert cords.quantity == a.nodes_per_su * pod["rails"] * pod["planes"]


@pytest.mark.parametrize("slug", SLUGS)
def test_optics_have_a_port_for_every_cord_end(slug):
    parts = su_part_types()
    for fabric in ("compute", "storage", "in-band", "front end"):
        by_item = {c.item: c for c in su_counts(slug) if c.fabric == fabric}
        node = by_item.get("node optic")
        if node is None or not node.part:
            continue  # the cable has its optics built in, or the document names none
        cord = by_item["node to leaf cord"]
        legs = 2 if cord.part == "mpo12-mmf-splitter" else 1
        assert node.quantity * parts[node.part].ports == cord.quantity * legs, fabric
        up = by_item["leaf to spine cord"].quantity if "leaf to spine cord" in by_item else 0
        leaf = by_item["leaf optic"]
        assert leaf.quantity * parts[leaf.part].ports == cord.quantity + up, fabric


@pytest.mark.parametrize("slug", SLUGS)
def test_a_cord_and_its_optics_are_the_same_media(slug):
    parts = su_part_types()
    for fabric in {c.fabric for c in su_counts(slug)}:
        used = {c.part for c in su_counts(slug) if c.fabric == fabric and c.part}
        assert len({parts[p].media for p in used}) <= 1, fabric


def test_every_row_says_how_it_is_known():
    parts = su_part_types()
    for slug, a in architectures().items():
        for c in su_counts(slug):
            assert c.status in {"published", "calculated", "inferred", "assumed", "not given"}
            assert (c.quantity is None) == (c.status == "not given")
            assert (not c.part) == (not c.part_status)
            assert not c.part or c.part in parts
            assert c.part_status in {"", "listed", "equivalent", "inferred"}
            if not a.names_parts:
                assert c.part_status != "listed"


def test_a_document_without_a_number_is_left_blank():
    blank = {k for k, a in architectures().items() if not a.document}
    assert blank == {"dgx-gb300", "dgx-vera-rubin-nvl72"}
    assert all("no document number" in architectures()[k].source for k in blank)


def test_assembly_strings_build():
    for p in su_part_types().values():
        if p.assembly:
            parse(p.assembly)


def test_su_parts_adds_over_fabrics():
    # B200: 256 to the leaves, 256 to the spines and 64 for storage.
    assert su_parts("dgx-b200")["mpo12-mmf-cord"] == 256 + 256 + 64
    assert "cat6-cord" not in su_parts("dgx-rubin-nvl8")


def test_cord_part_number_takes_the_next_length_up():
    assert cord_part_number("mpo12-mmf-cord", 30) == (30, "980-9I570-00N030")
    assert cord_part_number("mpo12-mmf-cord", 30.1) == (35, "980-9I570-00N035")
    assert cord_part_number("mpo12-mmf-splitter", 12)[0] == 15


def test_part_numbers_belong_to_one_part_each():
    numbers = [n for p in ("mpo12-mmf-cord", "mpo12-mmf-splitter", "mpo12-smf-cord")
               for n in cord_lengths(p).values()]  # fmt: skip
    numbers += [p.part_number for p in su_part_types().values() if p.part_number]
    assert len(numbers) == len(set(numbers))


def test_errors_say_what_to_use():
    with pytest.raises(SuCablesError, match="use one of dgx-h100"):
        su_counts("dgx-a100")
    with pytest.raises(SuCablesError, match="the longest is 50 m"):
        cord_part_number("mpo12-mmf-cord", 51)
    with pytest.raises(SuCablesError, match="more than 0 m"):
        cord_part_number("mpo12-mmf-cord", 0)
    with pytest.raises(SuCablesError, match="no list of lengths"):
        cord_lengths("cat6-cord")
