"""E2E: own-profile summary shows paragraph breaks and still collapses (BUG-2)."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from e2e_helpers import login
from playwright.sync_api import Page, expect

from accounts.models import mark_email_verified
from methodology.models import ExpertProfile

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

User = get_user_model()
PASSWORD = "testpass123"
REGION = '[data-testid="profile-contribution-summary"]'
TOGGLE = '[data-testid="profile-summary-toggle"]'
PARAGRAPH = (
    "Pat maintains released playbooks, reviews improvement proposals and mentors "
    "new authors across several delivery teams. "
) * 3


@pytest.fixture
def pat(transactional_db):
    user = User.objects.create_user(username="pat", email="p@example.com", password=PASSWORD)
    mark_email_verified(user)
    ExpertProfile.objects.update_or_create(
        user=user,
        defaults={"contribution_summary": "\n\n".join([PARAGRAPH.strip()] * 3)},
    )
    return user


def _open(page: Page, live_server_url: str) -> None:
    login(page, live_server_url, "pat", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/auth/user/profile/")


def test_expanded_summary_shows_separate_paragraphs(page, live_server_url, pat):
    _open(page, live_server_url)
    page.click(TOGGLE)
    paragraphs = page.locator(f"{REGION} > p")
    assert paragraphs.count() == 3
    first, second = paragraphs.nth(0).bounding_box(), paragraphs.nth(1).bounding_box()
    gap = second["y"] - (first["y"] + first["height"])
    assert gap >= 8, f"paragraphs must be visually separated, gap={gap}px"


def test_collapsed_summary_is_clamped_to_four_lines(page, live_server_url, pat):
    _open(page, live_server_url)
    expect(page.locator(TOGGLE)).to_be_visible()
    line_height = page.evaluate(
        f"parseFloat(getComputedStyle(document.querySelector('{REGION}')).lineHeight)"
    )
    height = page.locator(REGION).bounding_box()["height"]
    assert height <= line_height * 4 + 2, f"collapsed height {height}px exceeds 4 lines"
    page.click(TOGGLE)
    assert page.locator(REGION).bounding_box()["height"] > height
