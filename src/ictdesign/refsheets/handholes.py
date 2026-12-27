"""Reference sheet: typical hand holes, pull boxes and maintenance holes (precast vaults), each
drawn to scale in plan and section and dimensioned, from ``pathways.structure_details`` and
``data/osp_structures.toml``. The sizes are generic rows typical of makers' catalogs, not
products."""

from ..pathways.structure_details import (
    cover_text,
    detail_types,
    gallery,
    heaviest_setting,
    rating_text,
)
from ..pathways.structures import KINDS, StructureType, rating
from ..units import mm_to_in, n_to_lbf
from .data import DataTable, Field, Value
from .layout import ReferenceSheet

HANDHOLE_SCALE = 25.0
VAULT_SCALE = 50.0
FONT_MM = 5.0  # the details' text, legible on the wide format once fitted


def _row(t: StructureType) -> dict[str, Value]:
    s = heaviest_setting(t.rating) if t.rating else None
    return {
        "id": t.slug, "name": t.label, "kind": KINDS[t.kind][1],
        "inside_length_in": round(mm_to_in(t.inside_length_mm)),
        "inside_width_in": round(mm_to_in(t.inside_width_mm)),
        "inside_depth_in": round(mm_to_in(t.inside_depth_mm)),
        "inside_length_mm": round(t.inside_length_mm),
        "inside_width_mm": round(t.inside_width_mm),
        "inside_depth_mm": round(t.inside_depth_mm),
        "cover": cover_text(t), "rating": rating(t.rating).label if t.rating else "",
        "design_load_lbf": round(n_to_lbf(rating(t.rating).design_load_n)) if t.rating else 0,
        "heaviest_setting": s.label if s else "", "use": t.use, "source": t.source,
    }  # fmt: skip


def structure_table() -> DataTable:
    """A row for each below-grade structure type on the sheet, smallest first.

    >>> row = structure_table().rows[3]
    >>> row["id"], row["inside_length_mm"], row["heaviest_setting"]
    ('handhole-17x30x24-t15', 762, 'Driveway or parking lot, occasional deliberate vehicle')
    """
    found = (*detail_types(["pull-box", "handhole"]), *detail_types(["maintenance-hole"]))
    return DataTable(
        "structures", "Hand holes and maintenance holes", "name",
        (Field("name", "Structure"), Field("kind", "Kind"),
         Field("inside_length_in", "Inside length", "in"),
         Field("inside_width_in", "Inside width", "in"),
         Field("inside_depth_in", "Inside depth", "in"),
         Field("inside_length_mm", "Inside length", "mm"),
         Field("inside_width_mm", "Inside width", "mm"),
         Field("inside_depth_mm", "Inside depth", "mm"),
         Field("cover", "Cover"), Field("rating", "Cover rating"),
         Field("design_load_lbf", "Design load", "lbf"),
         Field("heaviest_setting", "Heaviest setting"), Field("use", "Typical use")),
        tuple(_row(t) for t in found),
    )  # fmt: skip


def handholes_and_vaults() -> ReferenceSheet:
    """Typical hand holes and pull boxes (page 1, at 1:20) and maintenance holes, the precast
    vaults a splicer enters (page 2, at 1:50), each in plan and section with its inside size
    in inches and millimeters, its cover, its load rating and its typical use.

    >>> s = handholes_and_vaults()
    >>> s.pages, s.category
    (2, 'Outside plant')
    """
    small = detail_types(["pull-box", "handhole"])
    large = detail_types(["maintenance-hole"])
    alt = (
        "Two pages of outside plant structures, each drawn to scale in plan and in section "
        "along its length, with grade, its cover, its walls, a duct through each end wall and "
        "the soil round it, and dimensioned in inches and millimeters. Page 1, hand holes and "
        f"a pull box at 1:{HANDHOLE_SCALE:g}: "
        + "; ".join(f"{t.label}: {cover_text(t)}; {rating_text(t)}" for t in small)
        + f". Page 2, maintenance holes (precast vaults) at 1:{VAULT_SCALE:g}: "
        + "; ".join(f"{t.label}: {cover_text(t)}; {rating_text(t)}" for t in large)
        + "."
    )
    return ReferenceSheet(
        slug="hand-holes-and-vaults",
        title="Hand holes and vaults: typical sizes, to scale",
        lede=(
            "A hand hole is worked from grade; a maintenance hole (a precast vault) is big "
            "enough to climb into. Pick the size from the closure and slack it must hold, and "
            "the cover rating from where it sits: sidewalk, driveway, off roadway or roadway."
        ),
        body=gallery(
            small,
            scale_ratio=HANDHOLE_SCALE,
            columns=3,
            font_mm=FONT_MM,
            title="Hand holes and pull boxes",
        ),
        more=(
            gallery(
                large,
                scale_ratio=VAULT_SCALE,
                columns=2,
                font_mm=FONT_MM,
                title="Maintenance holes (precast vaults)",
            ),
        ),
        alt=alt,
        notes=(
            "Typical sizes, not products: makers offer most in several depths, with their own "
            "walls and covers. L × W × D are inside. Hand holes and pull boxes (polymer "
            "concrete) stand open-bottomed on gravel; maintenance holes (precast concrete) "
            "have a floor. SCTE 77 tiers rate covers off the road, AASHTO H-20 in it. An "
            "equipment vault (CEV) is a site space, not one of these.",
        ),
        sources=(
            "Typical of polymer concrete hand hole and pull box makers' catalogs (generic rows, "
            "not products)",
            "Typical of precast concrete communications maintenance hole makers' catalogs "
            "(generic rows, not products)",
            "ANSI/SCTE 77 tier design loads and application guidance, as makers' catalogs "
            "reproduce them",
            "AASHTO H-20 highway loading, as precast makers rate maintenance holes",
        ),
        verify=(
            "ANSI/SCTE 77 tier loads and application guidance (#670)",
            "AASHTO H-20 rating of precast maintenance holes (#670)",
        ),  # fmt: skip
        formats=("wide", "letter", "a4"),
        data=(structure_table(),),
        category="Outside plant",
        revision=2,  # the ictdesign.dev logo in the footer
    )
