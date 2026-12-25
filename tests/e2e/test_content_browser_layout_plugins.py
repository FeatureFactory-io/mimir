"""Every layout offered in the picker must really run, not silently fall back."""

import pytest
from playwright.sync_api import Page

from tests.e2e.test_content_browser_layout_position import *  # noqa: F401,F403


@pytest.mark.django_db(transaction=True)
def test_layout_catalog_with_every_entry_registers_its_plugin(
    page: Page, live_server, layout_user, layout_playbook
):
    """A missing or unreachable plugin logs a fallback warning; none may appear."""
    warnings: list[str] = []
    page.on(
        "console",
        lambda m: warnings.append(m.text) if "failed (plugin" in m.text else None,
    )
    login(page, live_server.url, "layout_user", "testpass123")
    page.goto(f"{live_server.url}/browser/{layout_playbook.pk}/")
    wait_for_cy_graph(page)
    keys = page.evaluate("() => _LAYOUT_CATALOG.map(e => e.key)")
    assert len(keys) > 10
    for key in keys:
        page.evaluate(f"() => _applyLayout('{key}')")
    page.wait_for_timeout(1500)
    assert warnings == []
