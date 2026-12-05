"""Hidden email Reach out state before mailbox lookup."""

from __future__ import annotations

import pytest
from django.test import Client
from django.urls import reverse

from methodology.services.expert_profile_preferences import save_privacy_preferences
from tests.support.experts_data import CedarDataset
from tests.support.experts_html import find_by_test_id
from tests.support.log_story import assert_log_story

pytestmark = pytest.mark.django_db
_HIDDEN = "Expert chose not to share contact information."


def test_email_off_keeps_card_and_disables_reach_out(
    client: Client, cedar_dataset: CedarDataset
) -> None:
    """Maria hidden email keeps the card, disables Reach out, keeps Recommend."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    save_privacy_preferences(
        maria,
        show_on_experts=True,
        share_email=False,
        request_id="cedar-privacy-email",
    )
    elena = cedar_dataset.users_by_username["esvensson"]
    client.force_login(elena)
    response = client.get(reverse("experts_list"), {"category": "design"})
    html = response.content.decode()
    assert "maria.rodriguez@example.com" not in html
    assert find_by_test_id(html, "experts-card-mrodriguez") is not None
    recommend = find_by_test_id(html, "experts-reach-out-disabled-mrodriguez")
    assert recommend is not None
    tooltip = find_by_test_id(html, "experts-reach-out-hidden-tooltip")
    tooltip_attrs = dict(tooltip.attributes)
    assert _HIDDEN in tooltip_attrs.get("title", "")
    rec = find_by_test_id(html, "experts-recommend-mrodriguez")
    rec_attrs = dict(rec.attributes)
    assert rec.name == "a" and rec_attrs.get("href", "").startswith("mailto:")


def test_expert_privacy_contact_log_story_happy(
    client: Client, cedar_dataset: CedarDataset, caplog
) -> None:
    """Prove contact_hidden branch logs email_lookup=false."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    save_privacy_preferences(
        maria,
        show_on_experts=True,
        share_email=False,
        request_id="cedar-privacy-contact-log",
    )
    client.force_login(cedar_dataset.users_by_username["esvensson"])
    with caplog.at_level("INFO"):
        client.get(reverse("experts_list"), {"category": "design"})
    assert_log_story(
        caplog,
        where="build_expert_contact_context",
        beats={"branch": ("reason=contact_hidden", "email_lookup=false")},
    )