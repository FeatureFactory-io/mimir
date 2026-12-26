"""Responsive workflow activity flow tests."""

import pytest
from django.contrib.auth import get_user_model
from django.urls import reverse
from playwright.sync_api import expect

from methodology.models import Activity, Playbook, Workflow


@pytest.mark.django_db(transaction=True)
def test_activity_flow_switches_direction_on_resize(page, live_server_url):
    user = get_user_model().objects.create_user(username="flow_user")
    playbook = Playbook.objects.create(
        name="Flow Playbook", category="development", status="released",
        version="1.0", source="owned", author=user, visibility="public",
    )
    workflow = Workflow.objects.create(name="Flow Workflow", playbook=playbook, order=1)
    first = Activity.objects.create(workflow=workflow, name="First", order=1)
    second = Activity.objects.create(
        workflow=workflow, name="Second", order=2, predecessor=first
    )
    Activity.objects.create(workflow=workflow, name="Third", order=3)
    page.goto(live_server_url + reverse("workflow_detail", args=[playbook.pk, workflow.pk]))

    desktop = page.get_by_test_id("activities-graph")
    mobile = page.get_by_test_id("activities-graph-mobile")
    expect(desktop).to_be_visible()
    expect(mobile).to_be_hidden()
    first_box = desktop.get_by_text("First", exact=True).bounding_box()
    second_box = desktop.get_by_text("Second", exact=True).bounding_box()
    assert first_box["x"] < second_box["x"]

    page.set_viewport_size({"width": 375, "height": 800})
    expect(desktop).to_be_hidden()
    expect(mobile).to_be_visible()
    first_label = mobile.get_by_text("First", exact=True)
    second_label = mobile.get_by_text("Second", exact=True)
    assert first_label.bounding_box()["y"] < second_label.bounding_box()["y"]
    assert second_label.bounding_box()["y"] < mobile.get_by_text("Third", exact=True).bounding_box()["y"]
    assert first_label.bounding_box()["height"] >= 12
    second_label.click()
    assert page.url.endswith(f"/activities/{second.pk}/")
    page.go_back()

    page.set_viewport_size({"width": 1280, "height": 720})
    expect(desktop).to_be_visible()
    expect(mobile).to_be_hidden()
