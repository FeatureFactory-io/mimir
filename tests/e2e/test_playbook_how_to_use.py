"""E2E: "How to use Playbooks?" informer remembers its collapsed state.

Covers FOB-PLAYBOOKS-VIEW_PLAYBOOK-09c (client half) and the hover hint on the
greyed Copy Prompt specimen.

Run: make test-e2e  (or pytest tests/e2e/test_playbook_how_to_use.py)
"""

import pytest
from django.contrib.auth import get_user_model
from playwright.sync_api import Page, expect

from methodology.models import Playbook, Workflow

User = get_user_model()

INFORMER = '[data-testid="playbook-how-to-use"]'
TOGGLE = '[data-testid="playbook-how-to-use-toggle"]'
BODY = "#how-to-use-body"
HINT = '[data-testid="playbook-how-to-use-copy-hint"]'
HINT_TEXT = "Look for this button on the workflow or activity to make & copy prompt"


@pytest.fixture
def public_playbook(transactional_db):
    author = User.objects.create_user(username="howto_author", password="testpass123")
    playbook = Playbook.objects.create(
        name="HowToPlaybook",
        description="d",
        category="development",
        status="released",
        version="1.0",
        source="owned",
        author=author,
        visibility="public",
    )
    Workflow.objects.create(name="HowToWorkflow", playbook=playbook, order=1)
    return playbook


class TestHowToUseInformer:
    def test_collapse_choice_persists_across_page_loads(
        self, page: Page, live_server, public_playbook
    ):
        """Collapse once, reload: stays collapsed; expand again: stays expanded."""
        url = f"{live_server.url}/playbooks/{public_playbook.pk}/"
        page.goto(url)
        expect(page.locator(BODY)).to_be_visible()

        page.click(TOGGLE)
        expect(page.locator(BODY)).to_be_hidden()
        assert (
            page.evaluate("localStorage.getItem('mm-how-to-use-collapsed')") == "true"
        )

        page.goto(url)
        expect(page.locator(BODY)).to_be_hidden()
        expect(page.locator(TOGGLE)).to_have_attribute("aria-expanded", "false")

        page.click(TOGGLE)
        page.goto(url)
        expect(page.locator(BODY)).to_be_visible()

    def test_hover_on_greyed_specimen_shows_hint(
        self, page: Page, live_server, public_playbook
    ):
        """The disabled button itself ignores the mouse; its wrapper shows the tooltip."""
        page.goto(f"{live_server.url}/playbooks/{public_playbook.pk}/")
        page.evaluate("localStorage.removeItem('mm-how-to-use-collapsed')")
        page.reload()
        page.hover(HINT)
        expect(page.locator(".tooltip-inner")).to_have_text(HINT_TEXT)
