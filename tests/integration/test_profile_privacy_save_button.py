"""Own-profile privacy form: Save is a dirty-gated, right-aligned action (BUG-1).

Server contract only; the show/hide behaviour is proved in
tests/e2e/test_profile_ui_fixes.py.
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from tests.support.experts_html import find_by_test_id

ACTIONS_ID = "profile-privacy-actions"
SAVE_ID = "profile-privacy-save"


@pytest.fixture
def profile_html(db) -> str:
    user = User.objects.create_user(username="pat", email="pat@example.com", password="x")
    client = Client()
    client.force_login(user)
    response = client.get(reverse("profile"))
    assert response.status_code == 200
    return response.content.decode("utf-8")


@pytest.mark.django_db
def test_privacy_save_with_untouched_form_is_hidden_until_a_change(profile_html: str) -> None:
    save = dict(find_by_test_id(profile_html, SAVE_ID).attributes)
    assert "hidden" in save, "Save must not show before the user changes a selection"


@pytest.mark.django_db
def test_privacy_save_sits_in_a_right_aligned_action_row_after_the_checkboxes(
    profile_html: str,
) -> None:
    actions = dict(find_by_test_id(profile_html, ACTIONS_ID).attributes)
    assert {"d-flex", "justify-content-end"} <= set(actions["class"].split())
    assert profile_html.index('data-testid="profile-share-email"') < profile_html.index(
        f'data-testid="{ACTIONS_ID}"'
    ) < profile_html.index(f'data-testid="{SAVE_ID}"')


@pytest.mark.django_db
def test_privacy_form_exposes_initial_state_for_dirty_tracking(profile_html: str) -> None:
    form = dict(find_by_test_id(profile_html, "profile-privacy-form").attributes)
    assert "data-dirty-gated" in form
