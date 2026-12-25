"""The browser-test server must survive the parallel requests a real page makes."""

import pytest
from playwright.sync_api import Page

from tests.e2e.test_content_browser_layout_position import *  # noqa: F401,F403

PARALLEL_REQUESTS = 60


@pytest.mark.django_db(transaction=True)
def test_live_server_with_parallel_graph_requests_answers_every_one(
    page: Page, live_server, layout_user, layout_playbook
):
    """A database connection shared between server threads answers some with 500."""
    login(page, live_server.url, "layout_user", "testpass123")
    statuses = page.evaluate(
        "async ([url, n]) => (await Promise.all(Array.from({length: n}, "
        "() => fetch(url)))).map(r => r.status)",
        [f"{live_server.url}/api/playbooks/{layout_playbook.pk}/graph/", PARALLEL_REQUESTS],
    )
    assert statuses == [200] * PARALLEL_REQUESTS
