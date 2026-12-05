"""Regression for overlapping category labels in the public radar chart."""

from pathlib import Path

import pytest
from django.template.loader import render_to_string

from methodology.karma_radar import radar_chart


@pytest.mark.e2e
@pytest.mark.parametrize("width", [360, 768, 1200])
@pytest.mark.parametrize("count", [5, 6, 7, 8, 9, 10])
def test_radar_with_many_categories_keeps_labels_separate(page, width, count):
    """Each label stays visible and separate when several spokes share a side."""
    names = ["Business", "Creative", "Data Science", "Design", "Development", "Management", "Research", "Product", "Investment", "Other"][:count]
    chart = radar_chart([{"label": name, "points": f"{(i + 1) * 1000:,}"} for i, name in enumerate(names)])
    html = render_to_string("experts/_karma_radar.html", {"title": "Where they contribute", "test_id": "radar", "chart": chart})
    css = Path("static/css/design-system.css").read_text()
    page.set_viewport_size({"width": width, "height": 900})
    page.set_content(f"<style>{css}</style><div style='width:min(100%, 480px)'>{html}</div>")
    labels = page.locator(".karma-radar-label")
    assert labels.count() == len(names)
    boxes = [label.bounding_box() for label in labels.all()]
    assert all(box and box["width"] > 0 and box["height"] > 0 for box in boxes)
    for i, first in enumerate(boxes):
        for second in boxes[i + 1:]:
            assert (first["x"] + first["width"] <= second["x"] + 1 or
                    second["x"] + second["width"] <= first["x"] + 1 or
                    first["y"] + first["height"] <= second["y"] + 1 or
                    second["y"] + second["height"] <= first["y"] + 1)
