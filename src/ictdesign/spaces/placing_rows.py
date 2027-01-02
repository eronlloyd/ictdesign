"""The rows that the racks of a room plan stand in, to work on a row as one thing.

A plan says where each rack stands, not which row it is in. ``rows`` finds them: racks that face the
same way, side by side with their fronts in line.

>>> from ictdesign.spaces import placing
>>> plan = placing.from_text('''
... room TR-1, 20 ft x 12 ft
... rack R1, generic-2-post-45u, facing south
...   left 2 ft from west wall
...   rear 3 ft from north wall
... rack R2, generic-2-post-45u, facing south
...   left 6 in from R1 right
...   front aligned with R1 front
... rack R3, generic-2-post-45u, facing south
...   left 6 ft from R2 right
...   front aligned with R1 front
... ''')
>>> rows(plan)
[('R1', 'R2'), ('R3',)]
"""

from .placing import COMPASS, EPS_MM, RoomPlan, positions

__all__ = ["rows"]

GAP_MM = 305.0  # a vertical cable manager fits between two racks of one row


def rows(plan: RoomPlan, gap_mm: float = GAP_MM) -> list[tuple[str, ...]]:
    """The racks of a room plan, row by row.

    Parameters
    ----------
    plan
        The room plan.
    gap_mm
        The most space between two racks of one row, such as for a vertical cable manager.

    Returns
    -------
    list[tuple[str, ...]]
        The names in each row, west to east or north to south. A rack by itself is a row of one.
        The rows are in the order the plan has their first racks.
    """
    boxes = positions(plan)
    order = {i.name: n for n, i in enumerate(plan.items)}
    lines: dict[tuple[str, float], list[str]] = {}
    for it in plan.items:
        if it.kind != "rack":
            continue
        dx, dy = COMPASS[it.facing]
        x0, y0, x1, y1 = boxes[it.name]
        front = {(0, 1): y1, (0, -1): y0, (1, 0): x1, (-1, 0): x0}[dx, dy]
        line = next((k for k in lines if k[0] == it.facing and abs(k[1] - front) <= EPS_MM), None)
        lines.setdefault(line or (it.facing, front), []).append(it.name)
    out = []
    for (facing, _), names in lines.items():
        along = 0 if facing in ("north", "south") else 1
        names.sort(key=lambda n: boxes[n][along])
        row = names[:1]
        for name in names[1:]:
            if boxes[name][along] - boxes[row[-1]][along + 2] > gap_mm + EPS_MM:
                out.append(tuple(row))
                row = []
            row.append(name)
        out.append(tuple(row))
    return sorted(out, key=lambda row: min(order[n] for n in row))
