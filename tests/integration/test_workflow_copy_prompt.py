"""Integration tests: Copy Prompt on Workflow VIEW header (FOB-COPY-PROMPT-VIEW-13)."""

from __future__ import annotations

import html as html_module
import logging

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from methodology.models import Activity, Playbook, Workflow
from tests.support.experts_html import find_by_test_id
from tests.support.log_story import assert_log_story


@pytest.fixture
def workflow(db):
    author = User.objects.create_user(username="mike", password="x")
    playbook = Playbook.objects.create(
        name="React Frontend Development",
        author=author,
        visibility="public",
        status="released",
        version=1.2,
    )
    workflow = Workflow.objects.create(
        playbook=playbook, name="Component Development", order=1
    )
    Activity.objects.create(
        workflow=workflow, name="Setup component structure", order=1
    )
    return workflow


def _detail(client: Client, workflow: Workflow) -> str:
    url = reverse(
        "workflow_detail",
        kwargs={"playbook_pk": workflow.playbook_id, "pk": workflow.pk},
    )
    response = client.get(url)
    assert response.status_code == 200
    return response.content.decode("utf-8")


@pytest.mark.django_db
@pytest.mark.parametrize("authenticated", [False, True])
def test_workflow_detail_header_has_copy_prompt_before_back(
    workflow, authenticated: bool
) -> None:
    client = Client()
    if authenticated:
        client.force_login(User.objects.create_user(username="maria", password="x"))
    html = _detail(client, workflow)
    button = dict(find_by_test_id(html, "copy-prompt-btn").attributes)
    assert button["title"] == "Copy prompt to use in your ADE"
    assert html.index('data-testid="copy-prompt-btn"') < html.index(
        'data-testid="workflow-back-btn"'
    )
    assert html.index('data-testid="workflow-header-actions"') < html.index(
        'data-testid="copy-prompt-btn"'
    )
    text = find_by_test_id(html, f"copy-prompt-text-workflow-{workflow.pk}")
    assert text.name == "textarea"
    assert "Setup component structure" in html


@pytest.mark.django_db
def test_workflow_detail_copy_button_has_no_karma_receipt(workflow) -> None:
    client = Client()
    client.force_login(User.objects.create_user(username="maria", password="x"))
    button = dict(
        find_by_test_id(_detail(client, workflow), "copy-prompt-btn").attributes
    )
    assert not [k for k in button if k.startswith("data-copy-receipt")]


@pytest.mark.django_db
def test_workflow_detail_log_story_happy(workflow, caplog) -> None:
    caplog.set_level(logging.INFO)
    _detail(Client(), workflow)
    assert_log_story(
        caplog,
        where="workflow copy prompt built",
        beats={"processing": [f"workflow={workflow.pk}"]},
    )


@pytest.mark.django_db
def test_workflow_detail_copy_prompt_contains_absolute_workflow_and_activity_urls(
    workflow,
) -> None:
    """FOB-COPY-PROMPT-SERVICE-09 through the real view: URLs use the request host."""
    activity = workflow.activities.get()
    html = html_module.unescape(_detail(Client(), workflow))
    root = f"http://testserver/playbooks/{workflow.playbook_id}/workflows/{workflow.pk}/"
    assert f"({root})" in html
    assert f"- Setup component structure: {root}activities/{activity.pk}/" in html


@pytest.mark.django_db
def test_playbook_overview_workflow_row_prompt_contains_activity_urls(workflow) -> None:
    """The Overview-tab row prompt carries the same URLs as the Workflow page."""
    activity = workflow.activities.get()
    url = reverse("playbook_detail", kwargs={"pk": workflow.playbook_id})
    html = html_module.unescape(Client().get(url).content.decode("utf-8"))
    expected = (
        f"http://testserver/playbooks/{workflow.playbook_id}"
        f"/workflows/{workflow.pk}/activities/{activity.pk}/"
    )
    assert expected in html


@pytest.mark.django_db
def test_activity_detail_copy_prompt_contains_its_absolute_url(workflow) -> None:
    """FOB-COPY-PROMPT-SERVICE-10 through the real Activity view."""
    activity = workflow.activities.get()
    path = reverse(
        "activity_detail", args=[workflow.playbook_id, workflow.pk, activity.pk]
    )
    html = html_module.unescape(Client().get(path).content.decode("utf-8"))
    assert f"- http://testserver{path}." in html
