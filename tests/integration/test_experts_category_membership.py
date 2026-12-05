"""Category discovery includes credited secondary categories."""

import pytest

from methodology.services.experts_service import ExpertsService


@pytest.mark.django_db
def test_secondary_category_awards_make_contributor_discoverable(cedar_baseline):
    """Maria's Development awards qualify her despite her Design badge."""
    service = ExpertsService()
    results = service.list_listed_experts("development", correlation_id="category-membership")
    by_name = {person.username: person for person in results}
    assert by_name["mrodriguez"].primary_category == "design"
    assert dict(by_name["mrodriguez"].category_points)["development"] == 1000
    assert "nberg" not in by_name


@pytest.mark.django_db
def test_secondary_category_awards_appear_in_web_leaderboard(client, cedar_baseline):
    """The public page and MCP projection apply the same membership rule."""
    response = client.get("/experts/?category=development")
    assert response.status_code == 200
    assert [(row["username"], row["total_points"]) for row in response.context["people"]] == [
        ("sreed", 15400), ("mchen", 12450), ("mrodriguez", 8200), ("jlee", 6100)
    ]
