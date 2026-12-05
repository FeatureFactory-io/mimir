"""Unit tests for the production Karma radar geometry."""

from __future__ import annotations

import math

import pytest

from methodology.karma_radar import RADAR_CENTER, RADAR_RADIUS, radar_chart

_SOURCES = (
    {"label": "Released playbooks", "points": "10,000"},
    {"label": "PIP contributions", "points": "3,000"},
    {"label": "Consumption", "points": "2,000"},
    {"label": "Learning", "points": "400"},
)


def _distance(point: str) -> float:
    """Return the distance from the radar center to a spoke point.

    :param point: SVG point. Example: "50.00,18.00"
    :return: Distance in viewBox units. Example: 32.0
    """
    x_text, y_text = point.split(",")
    return math.hypot(float(x_text) - RADAR_CENTER, float(y_text) - RADAR_CENTER)


def test_radar_chart_with_four_sources_places_largest_on_outer_ring() -> None:
    """Put the largest source on the outer ring at the top.

    :return: None. Example: Released playbooks reaches radius 32.
    :raises AssertionError: If the largest spoke is inside the outer ring.
    """
    chart = radar_chart(list(_SOURCES))
    places = [spoke["place"] for spoke in chart["spokes"]]
    assert places == ["top", "right", "bottom", "left"]
    assert chart["has_sides"] is True
    assert abs(_distance(chart["spokes"][0]["point"]) - RADAR_RADIUS) < 0.02
    assert chart["spokes"][0]["label"] == "Released playbooks"
    assert chart["spokes"][0]["points"] == "10,000"


def test_radar_chart_with_small_spoke_stays_apart_from_center() -> None:
    """Keep a small amount off the center while it stays inside the outer ring.

    :return: None. Example: Learning 400 is between the floor and the rim.
    :raises AssertionError: If the small spoke sits on the center or the rim.
    """
    chart = radar_chart(list(_SOURCES))
    distance = _distance(chart["spokes"][3]["point"])
    assert distance > RADAR_RADIUS * 0.3
    assert distance < RADAR_RADIUS


def test_radar_chart_with_empty_rows_is_empty() -> None:
    """Report an empty chart when no rows are supplied.

    :return: None. Example: empty is True and spokes is [].
    :raises AssertionError: If an empty input still draws spokes.
    """
    chart = radar_chart([])
    assert chart["empty"] is True
    assert chart["spokes"] == []
    assert chart["summary"] == "No karma in this breakdown"


def test_radar_chart_with_two_categories_uses_top_and_bottom() -> None:
    """Place two category spokes on the vertical axis.

    :return: None. Example: Design is top and Development is bottom.
    :raises AssertionError: If a two-spoke chart uses a side label.
    """
    chart = radar_chart(
        [
            {"label": "Design", "points": "13,900"},
            {"label": "Development", "points": "1,500"},
        ]
    )
    assert [spoke["place"] for spoke in chart["spokes"]] == ["top", "bottom"]
    assert chart["has_sides"] is False
    assert abs(_distance(chart["spokes"][0]["point"]) - RADAR_RADIUS) < 0.02


def test_radar_chart_with_blank_amount_raises_value_error() -> None:
    """Reject a spoke amount that is not a formatted integer.

    :return: None. Example: points "n/a" raises ValueError.
    :raises AssertionError: If a non-numeric amount is accepted.
    """
    with pytest.raises(ValueError, match="Karma amount"):
        radar_chart([{"label": "Design", "points": "n/a"}])
