"""Pure geometry for the production Karma radar charts."""

from __future__ import annotations

import math
from typing import Mapping

RADAR_CENTER = 50.0
RADAR_RADIUS = 32.0
_RADAR_RINGS = (0.25, 0.5, 0.75, 1.0)
_RADAR_FLOOR = 0.34


def radar_chart_for_rows(rows: tuple[Mapping[str, object], ...] | list[Mapping[str, object]]) -> dict:
    """Build a radar from breakdown rows that already exist on the profile.

    :param rows: Label and points. Example: ({"label": "Design", "points": 7200},)
    :return: Plot geometry. Example: {"empty": False, "spokes": [{"label": "Design", "points": "7200"}]}
    :raises ValueError: When a points value is not numeric text.
    """
    return radar_chart(
        [{"label": str(row["label"]), "points": str(row["points"])} for row in rows]
    )


def radar_chart(rows: list[Mapping[str, str]]) -> dict:
    """Map display rows onto one radar plot.

    :param rows: Label and formatted points. Example: [{"label": "Design", "points": "13,900"}]
    :return: Plot geometry. Example: {"spokes": [{"label": "Design", "place": "top"}], "empty": False}
    :raises ValueError: When a points value is not a formatted integer.
    """
    amounts = [_radar_amount(row["points"]) for row in rows]
    peak = max(amounts) if amounts else 0
    spokes = [
        _radar_spoke(index, len(rows), row, amounts[index], peak)
        for index, row in enumerate(rows)
    ]
    if len(spokes) > 4:
        _place_many_labels(spokes)
    summary = ", ".join(f"{row['label']} {row['points']}" for row in rows)
    return {
        "spokes": spokes,
        "polygon": " ".join(spoke["point"] for spoke in spokes),
        "rings": [f"{RADAR_RADIUS * step:.2f}" for step in _RADAR_RINGS],
        "axes": [_radar_axis(index, len(rows)) for index in range(len(rows))],
        "summary": summary or "No karma in this breakdown",
        "radius": f"{RADAR_RADIUS:.2f}",
        "has_sides": any(spoke["place"] in {"left", "right"} for spoke in spokes),
        "many_labels": len(spokes) > 4,
        "label_rows": (len(spokes) - 1) // 2,
        "empty": not rows,
    }


def _place_many_labels(spokes: list[dict]) -> None:
    """Assign distinct rows to labels on each side, in spoke order.

    :param spokes: Mutable chart spokes in clockwise order.
    :return: None; each spoke receives a unique side and grid row.
    """
    count = len(spokes)
    for index, spoke in enumerate(spokes):
        angle = _radar_angle(index, count)
        if index == 0:
            spoke.update(place="top", row=1)
        elif count % 2 == 0 and index == count // 2:
            spoke.update(place="bottom", row=(count - 1) // 2 + 2)
        else:
            right = math.cos(angle) > 0
            rank = index if right else count - index
            spoke.update(place="right" if right else "left", row=rank + 1)


def _radar_amount(points: str) -> int:
    """Parse a formatted Karma amount.

    :param points: Display amount. Example: "13,900"
    :return: Integer amount. Example: 13900
    :raises ValueError: When the text is not an integer. Example: "n/a"
    """
    try:
        return int(str(points).replace(",", ""))
    except (TypeError, ValueError) as exc:
        raise ValueError(f"Karma amount must be a formatted integer, got {points!r}.") from exc


def _radar_scale(amount: int, peak: int) -> float:
    """Keep smaller spokes apart while the largest still meets the outer ring.

    :param amount: Spoke amount. Example: 400
    :param peak: Largest amount on this chart. Example: 10000
    :return: Radius fraction from 0 to 1. Example: 0.3664
    """
    if peak <= 0 or amount <= 0:
        return 0.0
    return _RADAR_FLOOR + (1.0 - _RADAR_FLOOR) * (amount / peak)


def _radar_spoke(
    index: int, count: int, row: Mapping[str, str], amount: int, peak: int
) -> dict:
    """Place one labeled value on the radar.

    :param index: Zero-based spoke. Example: 0
    :param count: Spoke count. Example: 2
    :param row: Display row. Example: {"label": "Design", "points": "13,900"}
    :param amount: Numeric points. Example: 13900
    :param peak: Largest amount in this chart. Example: 13900
    :return: Spoke geometry. Example: {"label": "Design", "place": "top", "point": "50.00,18.00"}
    """
    angle = _radar_angle(index, count)
    scale = _radar_scale(amount, peak)
    x_pos = RADAR_CENTER + math.cos(angle) * RADAR_RADIUS * scale
    y_pos = RADAR_CENTER + math.sin(angle) * RADAR_RADIUS * scale
    return {
        "label": row["label"],
        "points": row["points"],
        "place": _radar_place(angle),
        "point": f"{x_pos:.2f},{y_pos:.2f}",
        "x": f"{x_pos:.2f}",
        "y": f"{y_pos:.2f}",
    }


def _radar_axis(index: int, count: int) -> dict:
    """Draw one full spoke out to the outer ring.

    :param index: Zero-based spoke. Example: 1
    :param count: Spoke count. Example: 4
    :return: Outer end of the axis. Example: {"x2": "82.00", "y2": "50.00"}
    """
    angle = _radar_angle(index, count)
    return {
        "x2": f"{RADAR_CENTER + math.cos(angle) * RADAR_RADIUS:.2f}",
        "y2": f"{RADAR_CENTER + math.sin(angle) * RADAR_RADIUS:.2f}",
    }


def _radar_angle(index: int, count: int) -> float:
    """Space spokes evenly, starting at the top.

    :param index: Zero-based spoke. Example: 0
    :param count: Spoke count. Example: 4
    :return: Radians. Example: -1.5708
    """
    return -math.pi / 2 + (2 * math.pi * index / count)


def _radar_place(angle: float) -> str:
    """Choose the label side from the dominant axis.

    :param angle: Spoke angle in radians. Example: -1.5708
    :return: top, right, bottom, or left. Example: "top"
    """
    if abs(math.cos(angle)) > abs(math.sin(angle)):
        return "right" if math.cos(angle) > 0 else "left"
    return "top" if math.sin(angle) < 0 else "bottom"
