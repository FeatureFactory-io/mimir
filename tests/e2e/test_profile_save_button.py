"""E2E: own-profile privacy Save appears only after a change, bottom-right (BUG-1)."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from e2e_helpers import login
from playwright.sync_api import Page, expect

from accounts.models import mark_email_verified

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

User = get_user_model()
PASSWORD = "testpass123"
SAVE = '[data-testid="profile-privacy-save"]'
SHOW = '[data-testid="profile-show-on-experts"]'
EMAIL = '[data-testid="profile-share-email"]'
ACTIONS = '[data-testid="profile-privacy-actions"]'


@pytest.fixture
def profile_user(transactional_db):
    user = User.objects.create_user(username="savebtn", email="s@example.com", password=PASSWORD)
    mark_email_verified(user)
    return user


def _open_profile(page: Page, live_server_url: str) -> None:
    login(page, live_server_url, "savebtn", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/auth/user/profile/")


def test_save_is_hidden_until_a_selection_changes(page, live_server_url, profile_user):
    _open_profile(page, live_server_url)
    expect(page.locator(SAVE)).to_be_hidden()
    page.uncheck(SHOW)
    expect(page.locator(SAVE)).to_be_visible()


def test_save_hides_again_when_selection_is_restored(page, live_server_url, profile_user):
    _open_profile(page, live_server_url)
    page.uncheck(EMAIL)
    expect(page.locator(SAVE)).to_be_visible()
    page.check(EMAIL)
    expect(page.locator(SAVE)).to_be_hidden()


def test_save_is_right_aligned_below_the_checkboxes(page, live_server_url, profile_user):
    _open_profile(page, live_server_url)
    page.uncheck(SHOW)
    save = page.locator(SAVE).bounding_box()
    email = page.locator(EMAIL).bounding_box()
    row = page.locator('[data-testid="profile-privacy-form"]').bounding_box()
    assert save["y"] >= email["y"] + email["height"], "Save must sit below the checkboxes"
    assert abs((save["x"] + save["width"]) - (row["x"] + row["width"])) <= 2, (
        "Save must end at the right edge of the form's content box"
    )


def test_save_persists_the_change_and_hides_after_reload(page, live_server_url, profile_user):
    _open_profile(page, live_server_url)
    page.uncheck(SHOW)
    page.click(SAVE)
    page.wait_for_load_state("domcontentloaded")
    expect(page.locator(SHOW)).not_to_be_checked()
    expect(page.locator(SAVE)).to_be_hidden()
