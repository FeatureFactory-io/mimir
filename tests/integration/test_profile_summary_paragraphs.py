"""Own-profile contribution summary keeps its paragraph breaks (BUG-2).

The public Experts profile renders stored summaries with ``linebreaks``; the
own profile used a single ``<p>``, collapsing paragraphs into one solid block.
"""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from methodology.models import ExpertProfile
from tests.support.experts_html import _walk_elements, find_by_test_id
from django.test.html import parse_html

SUMMARY = "Pat maintains two released playbooks.\n\nThey also review PIPs.\n\nLast line, one more."


@pytest.fixture
def own_profile_html(db) -> str:
    user = User.objects.create_user(username="pat", email="pat@example.com", password="x")
    ExpertProfile.objects.update_or_create(user=user, defaults={"contribution_summary": SUMMARY})
    client = Client()
    client.force_login(user)
    return client.get(reverse("profile")).content.decode("utf-8")


def _paragraphs(html: str) -> list[str]:
    region = find_by_test_id(html, "profile-contribution-summary")
    return [
        "".join(child.children).strip() if all(isinstance(c, str) for c in child.children) else ""
        for child in region.children
        if getattr(child, "name", None) == "p"
    ]


@pytest.mark.django_db
def test_own_summary_with_blank_lines_renders_one_paragraph_per_block(own_profile_html: str) -> None:
    assert _paragraphs(own_profile_html) == [
        "Pat maintains two released playbooks.",
        "They also review PIPs.",
        "Last line, one more.",
    ]


@pytest.mark.django_db
def test_own_summary_region_is_a_block_container_not_a_single_paragraph(own_profile_html: str) -> None:
    region = find_by_test_id(own_profile_html, "profile-contribution-summary")
    assert region.name == "div"
    attributes = dict(region.attributes)
    assert attributes["id"] == "own-contribution-summary"
    assert dict(find_by_test_id(own_profile_html, "profile-summary-toggle").attributes)[
        "aria-controls"
    ] == attributes["id"]
