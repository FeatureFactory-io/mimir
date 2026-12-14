"""Own-profile My PIPs / My playbooks: two representations, no squeeze (BUG-3)."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from methodology.models import Playbook, ProcessImprovementProposal
from tests.support.experts_html import find_by_test_id

LONG_TITLE = "Initialize delivery data and reconstruct pre-cutover history"
LONG_PLAYBOOK = "Delivery Constraint & Opportunity Analysis"


@pytest.fixture
def profile_html(db) -> str:
    user = User.objects.create_user(username="pat", email="pat@example.com", password="x")
    playbook = Playbook.objects.create(name=LONG_PLAYBOOK, author=user, category="development")
    ProcessImprovementProposal.objects.create(
        playbook=playbook, title=LONG_TITLE, summary="", created_by=user,
        status=ProcessImprovementProposal.STATUS_DRAFT,
    )
    client = Client()
    client.force_login(user)
    return client.get(reverse("profile")).content.decode("utf-8")


def _classes(html: str, test_id: str) -> set[str]:
    return set(dict(find_by_test_id(html, test_id).attributes)["class"].split())


@pytest.mark.django_db
@pytest.mark.parametrize("section", ["profile-pips-section", "profile-playbooks-section"])
def test_list_sections_stack_until_xxl(profile_html: str, section: str) -> None:
    classes = _classes(profile_html, section)
    assert {"col-12", "col-xxl-6"} <= classes
    assert "col-lg-6" not in classes, "side-by-side below xxl squeezes the table"


@pytest.mark.django_db
@pytest.mark.parametrize("entity", ["pips", "playbooks"])
def test_each_list_has_table_from_md_and_compact_list_below_md(profile_html: str, entity: str) -> None:
    table = _classes(profile_html, f"profile-{entity}-table-wrap")
    compact = _classes(profile_html, f"profile-{entity}-list")
    assert {"d-none", "d-md-block"} <= table
    assert "d-md-none" in compact


@pytest.mark.django_db
def test_compact_pip_list_carries_title_playbook_status_and_view_link(profile_html: str) -> None:
    compact = find_by_test_id(profile_html, "profile-pips-list")
    text = " ".join(str(c) for c in compact.children)
    html_text = profile_html[profile_html.index('data-testid="profile-pips-list"') :][:1500]
    assert LONG_TITLE in html_text and "Draft" in html_text
    assert "View this PIP" in html_text
