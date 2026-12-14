"""Integration tests: "How to use Playbooks?" informer on Playbook VIEW (BPE-08).

Covers FOB-PLAYBOOKS-VIEW_PLAYBOOK-09, 09a, 09b, 09c (server half), 09d and
FOB-COPY-PROMPT-VIEW-12 / GUEST-06. Real DB, real views, no mocks.
"""

from __future__ import annotations

import logging
import re
from html import unescape

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from methodology.models import Activity, Playbook, Workflow
from tests.support.experts_html import find_by_test_id
from tests.support.log_story import assert_log_story

INFORMER = "playbook-how-to-use"
METADATA = "metadata-section"
HOVER_HINT = "Look for this button on the workflow or activity to make & copy prompt"


@pytest.fixture
def playbook_with_workflows(db):
    author = User.objects.create_user(username="mike", password="x")
    playbook = Playbook.objects.create(
        name="React Frontend Development",
        description="Public book",
        category="development",
        author=author,
        visibility="public",
        status="released",
        version=1.2,
    )
    workflows = [
        Workflow.objects.create(
            playbook=playbook, name=name, abbreviation=abbr, order=order
        )
        for order, (name, abbr) in enumerate(
            [("Component Development", "CD"), ("Testing", "TS")], start=1
        )
    ]
    Activity.objects.create(
        workflow=workflows[0], name="Setup component structure", order=1
    )
    return playbook, workflows


def _get(client: Client, playbook: Playbook, query: str = "") -> str:
    response = client.get(
        reverse("playbook_detail", kwargs={"pk": playbook.pk}) + query
    )
    assert response.status_code == 200
    return response.content.decode("utf-8")


def _step_hrefs(html: str) -> list[str]:
    steps = find_by_test_id(html, "playbook-how-to-use-mcp-steps")
    return [dict(a.attributes)["href"] for a in _anchors(steps)]


def _anchors(element):
    return [c for c in _descendants(element) if getattr(c, "name", None) == "a"]


def _descendants(element):
    for child in getattr(element, "children", []):
        yield child
        yield from _descendants(child)


@pytest.mark.django_db
def test_informer_with_guest_viewer_shows_three_mcp_steps(
    playbook_with_workflows,
) -> None:
    playbook, _ = playbook_with_workflows
    html = _get(Client(), playbook)
    assert "How to use Playbooks?" in html
    assert _step_hrefs(html) == [
        reverse("register"),
        reverse("profile"),
        reverse("index") + "#mcp-config",
    ]
    assert 'data-testid="guest-auth-banner"' in html


@pytest.mark.django_db
def test_informer_with_signed_in_viewer_omits_register_step(
    playbook_with_workflows,
) -> None:
    playbook, _ = playbook_with_workflows
    client = Client()
    client.force_login(User.objects.create_user(username="maria", password="x"))
    html = _get(client, playbook)
    assert _step_hrefs(html) == [reverse("profile"), reverse("index") + "#mcp-config"]
    assert "playbook-how-to-use-register" not in html


@pytest.mark.django_db
def test_informer_sits_directly_above_metadata_inside_overview_tab(
    playbook_with_workflows,
) -> None:
    playbook, _ = playbook_with_workflows
    html = _get(Client(), playbook)
    informer_at = html.index(f'data-testid="{INFORMER}"')
    metadata_at = html.index(f'data-testid="{METADATA}"')
    overview_at = html.index('id="overview"')
    next_pane_at = html.index('id="workflows-content"')
    assert overview_at < informer_at < metadata_at < next_pane_at
    assert html.count(f'data-testid="{INFORMER}"') == 1
    tail = html[html.index("</section>", informer_at) + len("</section>") : metadata_at]
    tail = re.sub(r"<!--.*?-->", "", tail, flags=re.DOTALL)
    assert re.fullmatch(r'\s*<div class="card mb-4"\s*', tail), tail


@pytest.mark.django_db
def test_informer_with_embed_mode_is_not_rendered(playbook_with_workflows) -> None:
    playbook, _ = playbook_with_workflows
    html = _get(Client(), playbook, "?embed=1")
    assert INFORMER not in html


@pytest.mark.django_db
def test_informer_renders_collapsible_toggle_and_greyed_specimen(
    playbook_with_workflows,
) -> None:
    playbook, _ = playbook_with_workflows
    html = _get(Client(), playbook)
    toggle = dict(find_by_test_id(html, "playbook-how-to-use-toggle").attributes)
    assert toggle["aria-expanded"] == "true"
    assert toggle["data-bs-target"] == "#how-to-use-body"
    specimen = dict(
        find_by_test_id(html, "playbook-how-to-use-copy-specimen").attributes
    )
    assert specimen["aria-hidden"] == "true"
    assert "disabled" in specimen["class"].split()
    hint = dict(find_by_test_id(html, "playbook-how-to-use-copy-hint").attributes)
    assert hint["title"] == HOVER_HINT


@pytest.mark.django_db
@pytest.mark.parametrize("authenticated", [False, True])
def test_workflow_rows_with_any_viewer_have_copy_prompt_and_hidden_text(
    playbook_with_workflows, authenticated: bool
) -> None:
    playbook, workflows = playbook_with_workflows
    client = Client()
    if authenticated:
        client.force_login(User.objects.create_user(username="maria", password="x"))
    html = _get(client, playbook)
    section = html[
        html.index('data-testid="workflows-section"') : html.index(
            f'data-testid="{INFORMER}"'
        )
    ]
    for workflow in workflows:
        assert f'data-testid="copy-prompt-btn-workflow-{workflow.pk}"' in section
        assert f'data-testid="copy-prompt-text-workflow-{workflow.pk}"' in section
    text = unescape(html)
    assert "Setup component structure" in text  # workflow prompt lists its activities
    assert "Read the 'Component Development' workflow" in text


@pytest.mark.django_db
def test_workflow_copy_controls_with_signed_in_viewer_carry_no_karma_receipt(
    playbook_with_workflows,
) -> None:
    """Workflow is not a Karma entity; a receipt POST would be rejected (HTTP 400)."""
    playbook, workflows = playbook_with_workflows
    client = Client()
    client.force_login(User.objects.create_user(username="maria", password="x"))
    html = _get(client, playbook)
    control = dict(
        find_by_test_id(html, f"copy-prompt-btn-workflow-{workflows[0].pk}").attributes
    )
    assert not [k for k in control if k.startswith("data-copy-receipt")]


@pytest.mark.django_db
def test_playbook_detail_log_story_happy(playbook_with_workflows, caplog) -> None:
    playbook, workflows = playbook_with_workflows
    caplog.set_level(logging.INFO)
    _get(Client(), playbook)
    assert_log_story(
        caplog,
        where="informer variant=",
        beats={"branch": ["informer variant=guest", f"playbook={playbook.pk}"]},
    )
    assert_log_story(
        caplog,
        where="workflow copy prompts attached",
        beats={"processing": [f"count={len(workflows)}", f"playbook={playbook.pk}"]},
    )
