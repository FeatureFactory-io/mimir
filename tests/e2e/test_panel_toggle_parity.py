"""E2E: the Content Browser panel toggle looks like the app-sidebar toggle (BUG-4)."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from e2e_helpers import login
from playwright.sync_api import Page

from accounts.models import mark_email_verified
from methodology.models import Playbook

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

User = get_user_model()
PASSWORD = "testpass123"
STYLE_PROPS = (
    "width", "height", "borderTopWidth", "borderTopColor", "borderTopStyle",
    "borderTopLeftRadius", "backgroundColor", "color", "boxShadow", "fontSize",
)
DESKTOP = {"width": 1512, "height": 982}


@pytest.fixture
def playbook(transactional_db):
    user = User.objects.create_user(username="pat", email="p@example.com", password=PASSWORD)
    mark_email_verified(user)
    return Playbook.objects.create(name="PB", author=user, category="development",
                                   visibility="public", status="released")


def _style(page: Page, test_id: str) -> dict:
    return page.evaluate(
        """([id, props]) => {
          const cs = getComputedStyle(document.querySelector(`[data-testid="${id}"]`));
          return Object.fromEntries(props.map((p) => [p, cs[p]]));
        }""",
        [test_id, list(STYLE_PROPS)],
    )


def test_browser_toggle_matches_sidebar_toggle(page, live_server_url, playbook):
    page.set_viewport_size(DESKTOP)
    login(page, live_server_url, "pat", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/browser/{playbook.pk}/")
    page.wait_for_selector('[data-testid="browser-toggle-left-panel"]')
    sidebar = _style(page, "sidebar-collapse-toggle")
    browser = _style(page, "browser-toggle-left-panel")
    assert browser == sidebar, {k: (browser[k], sidebar[k]) for k in STYLE_PROPS if browser[k] != sidebar[k]}
