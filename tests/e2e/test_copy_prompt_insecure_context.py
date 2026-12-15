"""E2E: Copy Prompt still copies when the Clipboard API is unavailable (BUG: HTTP staging).

``navigator.clipboard`` exists only in secure contexts (HTTPS / localhost). On the plain-HTTP
idle environment it is undefined, so the button must fall back to ``execCommand('copy')``.
"""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from playwright.sync_api import Page, expect

from methodology.models import Activity, Playbook, Workflow

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

User = get_user_model()
NO_CLIPBOARD_API = """
Object.defineProperty(navigator, 'clipboard', {value: undefined, configurable: true});
window.__copied = [];
document.addEventListener('copy', () => {
  window.__copied.push(document.getSelection().toString());
}, true);
"""
SUCCESS_TOAST = '[data-testid="copy-prompt-toast"]'
ERROR_TOAST = '[data-testid="copy-prompt-error-toast"]'


@pytest.fixture
def content(transactional_db):
    author = User.objects.create_user(username="mike", password="x")
    playbook = Playbook.objects.create(
        name="React Frontend Development", author=author,
        visibility="public", status="released", version=1.2,
    )
    workflow = Workflow.objects.create(playbook=playbook, name="Component Development", order=1)
    activity = Activity.objects.create(
        workflow=workflow, name="Setup component structure",
        guidance="## Overview\nScaffold the folder structure.", order=1,
    )
    return playbook, workflow, activity


def _copy_and_read(page: Page, url: str, source_testid: str) -> tuple[str, list[str]]:
    page.add_init_script(NO_CLIPBOARD_API)
    page.goto(url)
    assert page.evaluate("navigator.clipboard") is None
    expected = page.locator(f'[data-testid="{source_testid}"]').input_value()
    page.locator('[data-testid="copy-prompt-btn"]').first.click()
    expect(page.locator(SUCCESS_TOAST)).to_be_visible()
    expect(page.locator(ERROR_TOAST)).not_to_be_visible()
    return expected, page.evaluate("window.__copied")


def test_workflow_copy_without_clipboard_api_copies_full_prompt(page, live_server_url, content):
    _, workflow, _ = content
    url = f"{live_server_url}/playbooks/{workflow.playbook_id}/workflows/{workflow.pk}/"
    expected, copied = _copy_and_read(page, url, f"copy-prompt-text-workflow-{workflow.pk}")
    assert copied == [expected]
    assert f"/workflows/{workflow.pk}/" in expected  # the URL prompt this change added


def test_activity_copy_without_clipboard_api_copies_full_prompt(page, live_server_url, content):
    _, workflow, activity = content
    url = (
        f"{live_server_url}/playbooks/{workflow.playbook_id}"
        f"/workflows/{workflow.pk}/activities/{activity.pk}/"
    )
    expected, copied = _copy_and_read(page, url, f"copy-prompt-text-activity-{activity.pk}")
    assert copied == [expected]
    assert "## Overview\nScaffold the folder structure." in expected


def test_copy_when_every_method_fails_still_shows_the_error_toast(page, live_server_url, content):
    _, workflow, _ = content
    page.add_init_script(
        NO_CLIPBOARD_API + "document.execCommand = () => false;"
    )
    page.goto(f"{live_server_url}/playbooks/{workflow.playbook_id}/workflows/{workflow.pk}/")
    page.locator('[data-testid="copy-prompt-btn"]').first.click()
    expect(page.locator(ERROR_TOAST)).to_be_visible()
    expect(page.locator(SUCCESS_TOAST)).not_to_be_visible()
