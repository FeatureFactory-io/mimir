"""Header action toolbars must wrap inside a phone-width screen (issue #339)."""

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.urls import reverse
from playwright.sync_api import expect

from methodology.models import Activity, Playbook, Workflow

PHONE = {"width": 375, "height": 800}


def _log_in(client, page, live_server_url, user):
    client.force_login(user)
    name = settings.SESSION_COOKIE_NAME
    page.context.add_cookies(
        [{"name": name, "value": client.cookies[name].value, "url": live_server_url}]
    )


def _pages(user, status, version):
    playbook = Playbook.objects.create(
        name=f"Toolbar {status}", category="development", status=status,
        version=version, source="owned", author=user, visibility="public",
    )
    workflow = Workflow.objects.create(name="Flow", playbook=playbook, order=1)
    activity = Activity.objects.create(workflow=workflow, name="First", order=1)
    return [
        reverse("playbook_detail", args=[playbook.pk]),
        reverse("workflow_detail", args=[playbook.pk, workflow.pk]),
        reverse("activity_detail", args=[playbook.pk, workflow.pk, activity.pk]),
    ]


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("status,version", [("draft", "0.1"), ("released", "1.0")])
def test_header_toolbar_with_phone_width_stays_on_screen(
    client, page, live_server_url, status, version
):
    user = get_user_model().objects.create_user(username="toolbar_user")
    _log_in(client, page, live_server_url, user)
    page.set_viewport_size(PHONE)

    for url in _pages(user, status, version):
        page.goto(live_server_url + url)
        toolbar = page.locator(".hg-page-header [role=toolbar]")
        expect(toolbar).to_be_visible()
        for button in toolbar.locator(".btn:visible").all():
            box = button.bounding_box()
            assert box["x"] + box["width"] <= PHONE["width"], (url, box)
