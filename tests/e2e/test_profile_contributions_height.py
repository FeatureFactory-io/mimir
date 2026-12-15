"""E2E: "Your contributions" is as tall as the two chart cards beside it (collapsed/empty)."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from e2e_helpers import login
from playwright.sync_api import Page

from accounts.models import mark_email_verified
from methodology.models import ExpertProfile

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

User = get_user_model()
PASSWORD = "testpass123"
LG_VIEWPORTS = {  # IA §11 viewports at or above Bootstrap lg (992px), where the rail sits beside
    "wide-low": (1280, 800),
    "large-desktop": (1920, 1080),
    "laptop": (1512, 982),
    "tablet-landscape": (1024, 768),
}
SUBPIXEL_TOLERANCE_PX = 1.5
LONG_SUMMARY = "\n\n".join(["A paragraph of contribution summary text. " * 12] * 4)

MEASURE_JS = """() => {
  const card = document.querySelector('[data-testid="profile-karma-card"]').getBoundingClientRect();
  const rail = document.querySelector('.profile-rail').getBoundingClientRect();
  const last = [...document.querySelectorAll('.profile-rail .hg-card')].pop().getBoundingClientRect();
  return {cardTop: card.top, cardBottom: card.bottom, railTop: rail.top, railBottom: last.bottom};
}"""


def _open(page: Page, live_server_url: str, size: tuple[int, int]) -> None:
    page.set_viewport_size({"width": size[0], "height": size[1]})
    login(page, live_server_url, "pat", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/auth/user/profile/")


@pytest.fixture(params=["empty-summary", "collapsed-long-summary"])
def pat(request, transactional_db):
    user = User.objects.create_user(username="pat", email="p@example.com", password=PASSWORD)
    mark_email_verified(user)
    summary = LONG_SUMMARY if request.param == "collapsed-long-summary" else ""
    ExpertProfile.objects.update_or_create(
        user=user, defaults={"contribution_summary": summary}
    )
    return user


@pytest.mark.parametrize("name", LG_VIEWPORTS)
def test_contributions_card_with_collapsed_summary_is_never_shorter_than_rail(
    page, live_server_url, pat, name
):
    """Stretches to the rail's height; may be taller only when its own content needs it."""
    _open(page, live_server_url, LG_VIEWPORTS[name])
    m = page.evaluate(MEASURE_JS)
    assert abs(m["cardTop"] - m["railTop"]) <= SUBPIXEL_TOLERANCE_PX, f"tops differ at {name}: {m}"
    assert m["cardBottom"] >= m["railBottom"] - SUBPIXEL_TOLERANCE_PX, (
        f"'Your contributions' ends above the chart cards at {name}: {m}"
    )


@pytest.mark.parametrize("name", LG_VIEWPORTS)
def test_contributions_card_without_summary_matches_rail_height_exactly(
    page, live_server_url, name
):
    user = User.objects.create_user(username="pat", email="p@example.com", password=PASSWORD)
    mark_email_verified(user)
    ExpertProfile.objects.update_or_create(user=user, defaults={"contribution_summary": ""})
    _open(page, live_server_url, LG_VIEWPORTS[name])
    m = page.evaluate(MEASURE_JS)
    assert abs(m["cardBottom"] - m["railBottom"]) <= SUBPIXEL_TOLERANCE_PX, (
        f"'Your contributions' is not as tall as the chart cards at {name}: {m}"
    )
