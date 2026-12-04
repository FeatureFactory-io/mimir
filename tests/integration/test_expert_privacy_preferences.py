"""Expert privacy preference save and default reads."""

from __future__ import annotations

import pytest
from django.test import Client
from django.urls import reverse

from methodology.models import ExpertProfile
from tests.support.experts_data import CedarDataset
from tests.support.log_story import assert_log_story

pytestmark = pytest.mark.django_db
_SAVE_LOG = "profile_privacy_save"


def test_profile_without_expert_row_defaults_privacy_on(
    client: Client, cedar_dataset: CedarDataset
) -> None:
    """Missing ExpertProfile row shows both preferences checked on GET."""
    nora = cedar_dataset.users_by_username["nberg"]
    ExpertProfile.objects.filter(user=nora).delete()
    client.force_login(nora)
    response = client.get(reverse("profile"))
    assert response.status_code == 200
    assert response.context["show_on_experts"] is True
    assert response.context["share_email"] is True


def test_profile_privacy_post_saves_flags_without_changing_karma(
    client: Client, cedar_dataset: CedarDataset
) -> None:
    """POST persists board-off while Karma totals stay the same."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    client.force_login(maria)
    before = client.get(reverse("profile"))
    assert before.context["contributions"]["total_karma"] == 8200
    response = client.post(
        reverse("profile"),
        {
            "privacy_form": "1",
            "share_email": "on",
        },
    )
    assert response.status_code == 302
    profile = ExpertProfile.objects.get(user=maria)
    assert profile.show_on_experts is False
    assert profile.share_email is True
    after = client.get(reverse("profile"))
    assert after.context["contributions"]["total_karma"] == 8200


def test_profile_privacy_save_log_story_happy(
    client: Client, cedar_dataset: CedarDataset, caplog
) -> None:
    """Prove profile privacy save logging beats on POST."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    client.force_login(maria)
    with caplog.at_level("INFO"):
        client.post(
            reverse("profile"),
            {"privacy_form": "1", "show_on_experts": "on", "share_email": "on"},
        )
    assert_log_story(
        caplog,
        where=_SAVE_LOG,
        beats={
            "entry": ("beat=entry", "actor_user_id="),
            "branch": ("beat=branch", "show_on_experts=True", "share_email=True"),
            "exit": ("beat=exit", "actor_user_id="),
        },
    )