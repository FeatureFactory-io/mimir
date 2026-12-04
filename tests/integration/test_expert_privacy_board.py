"""Board listing and public detail respect Show me on Experts."""

from __future__ import annotations

import pytest
from django.test import Client
from django.urls import reverse

from methodology.models import ExpertProfile
from methodology.services.expert_profile_preferences import save_privacy_preferences
from tests.support.experts_data import CedarDataset
from tests.support.experts_html import find_by_test_id
from tests.support.log_story import assert_log_story

pytestmark = pytest.mark.django_db


def test_design_list_omits_unlisted_maria_and_detail_is_404(
    client: Client, cedar_dataset: CedarDataset
) -> None:
    """Maria board-off drops her from Design five and 404s her profile."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    save_privacy_preferences(
        maria,
        show_on_experts=False,
        share_email=True,
        request_id="cedar-privacy-board",
    )
    elena = cedar_dataset.users_by_username["esvensson"]
    client.force_login(elena)
    response = client.get(reverse("experts_list"), {"category": "design"})
    assert response.status_code == 200
    html = response.content.decode()
    assert 'data-testid="experts-card-mrodriguez"' not in html
    assert find_by_test_id(html, "experts-card-tmartin") is not None
    detail = client.get(reverse("expert_detail", kwargs={"username": "mrodriguez"}))
    assert detail.status_code == 404


def test_category_all_returns_top_five_by_total_karma(
    client: Client, cedar_dataset: CedarDataset
) -> None:
    """All categories ranks the global top five by total Karma."""
    client.force_login(cedar_dataset.users_by_username["esvensson"])
    response = client.get(reverse("experts_list"), {"category": "all"})
    assert response.status_code == 200
    assert response.context["count"] == 5
    assert response.context["people"][0]["username"] == "sreed"


def test_expert_privacy_board_log_story_reject(
    client: Client, cedar_dataset: CedarDataset, caplog
) -> None:
    """Prove unlisted detail logs reason=unlisted before 404 exit."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    save_privacy_preferences(
        maria,
        show_on_experts=False,
        share_email=True,
        request_id="cedar-privacy-detail",
    )
    with caplog.at_level("INFO"):
        client.get(reverse("expert_detail", kwargs={"username": maria.username}))
    assert_log_story(
        caplog,
        where="expert_detail",
        beats={"branch": ("branch", "reason=unlisted")},
    )