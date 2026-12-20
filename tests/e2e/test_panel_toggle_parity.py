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


# --- BUG-5 (regression of BUG-4): toggles must be visible and not covered -----------------

SIDEBAR = "sidebar-collapse-toggle"
BROWSER = "browser-toggle-left-panel"
HIT_TEST_JS = """([id]) => {
  const el = document.querySelector(`[data-testid="${id}"]`);
  const cs = getComputedStyle(el);
  const r = el.getBoundingClientRect();
  const top = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
  const root = document.getElementById('browser-root');
  const rr = root ? root.getBoundingClientRect() : null;
  return {
    display: cs.display, visibility: cs.visibility,
    reachable: !!top && (top === el || el.contains(top)),
    insideRoot: rr ? (r.left >= rr.left - 0.5 && r.right <= rr.right + 0.5) : null,
  };
}"""


def _hit(page: Page, test_id: str) -> dict:
    return page.evaluate(HIT_TEST_JS, [test_id])


def test_sidebar_toggle_is_displayed_and_clickable_on_content_browser(page, live_server_url, playbook):
    page.set_viewport_size(DESKTOP)
    login(page, live_server_url, "pat", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/browser/{playbook.pk}/")
    page.wait_for_selector(f'[data-testid="{BROWSER}"]')
    state = _hit(page, SIDEBAR)
    assert state["display"] != "none", "app-sidebar collapse toggle must not be hidden"
    assert state["reachable"], "app-sidebar collapse toggle is covered by another element"


def test_sidebar_toggle_is_displayed_on_a_regular_page(page, live_server_url, playbook):
    page.set_viewport_size(DESKTOP)
    login(page, live_server_url, "pat", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/playbooks/")
    state = _hit(page, SIDEBAR)
    assert state["display"] != "none" and state["reachable"], state


@pytest.mark.parametrize("collapsed", [False, True])
def test_browser_toggle_stays_fully_visible_and_clickable(page, live_server_url, playbook, collapsed):
    page.set_viewport_size(DESKTOP)
    login(page, live_server_url, "pat", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/browser/{playbook.pk}/")
    page.wait_for_selector(f'[data-testid="{BROWSER}"]')
    if collapsed:
        page.click(f'[data-testid="{BROWSER}"]')
        page.wait_for_timeout(400)
    state = _hit(page, BROWSER)
    assert state["insideRoot"], f"toggle is clipped by the browser root (collapsed={collapsed})"
    assert state["reachable"], f"toggle is covered by another element (collapsed={collapsed})"


def _sidebar_collapsed(page: Page) -> bool:
    return page.evaluate(
        "() => document.documentElement.classList.contains('mm-sidebar-collapsed')"
    )


def _wait_sidebar_settled(page: Page, collapsed: bool) -> None:
    page.wait_for_function(
        """(want) => {
          const collapsed = document.documentElement.classList.contains('mm-sidebar-collapsed');
          const sidebar = document.querySelector('.mm-app-sidebar');
          if (!sidebar || collapsed !== want) return false;
          const width = sidebar.getBoundingClientRect().width;
          return want ? width <= 1 : width >= 200;
        }""",
        arg=collapsed,
        timeout=3000,
    )


def test_sidebar_click_settles_expanded_and_collapsed_without_hiding_graph_toggle(
    page, live_server_url, playbook
):
    page.set_viewport_size(DESKTOP)
    login(page, live_server_url, "pat", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/browser/{playbook.pk}/")
    page.wait_for_selector(f'[data-testid="{BROWSER}"]')
    page.evaluate("() => localStorage.removeItem('mm-sidebar-collapsed')")
    page.reload()
    page.wait_for_selector(f'[data-testid="{BROWSER}"]')
    assert not _sidebar_collapsed(page)
    _wait_sidebar_settled(page, False)
    page.locator(f'[data-testid="{SIDEBAR}"]').click()
    _wait_sidebar_settled(page, True)
    assert _sidebar_collapsed(page)
    for test_id in (SIDEBAR, BROWSER):
        state = _hit(page, test_id)
        assert state["display"] != "none" and state["reachable"], (test_id, state)
    page.locator(f'[data-testid="{SIDEBAR}"]').click()
    _wait_sidebar_settled(page, False)
    assert not _sidebar_collapsed(page)


def test_collapsed_graph_toggle_centres_ten_px_from_browser_root(
    page, live_server_url, playbook
):
    page.set_viewport_size(DESKTOP)
    login(page, live_server_url, "pat", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/browser/{playbook.pk}/")
    page.wait_for_selector(f'[data-testid="{BROWSER}"]')
    page.locator(f'[data-testid="{BROWSER}"]').click()
    page.wait_for_function(
        """() => {
          const panel = document.getElementById('browser-left-panel');
          return panel && panel.classList.contains('browser-collapsed')
            && panel.getBoundingClientRect().width <= 1;
        }""",
        timeout=3000,
    )
    geometry = page.evaluate(
        """() => {
          const root = document.getElementById('browser-root').getBoundingClientRect();
          const toggle = document.querySelector('[data-testid="browser-toggle-left-panel"]')
            .getBoundingClientRect();
          return {centre: toggle.left + toggle.width / 2 - root.left, width: toggle.width};
        }"""
    )
    assert abs(geometry["centre"] - 10) <= 1, geometry
    assert _hit(page, BROWSER)["reachable"]
    assert _hit(page, SIDEBAR)["reachable"]
