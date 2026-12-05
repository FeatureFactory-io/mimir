"""Playbooks list category pills filter owned and guest-visible cards."""

from __future__ import annotations

import pytest
from django.urls import reverse

from methodology.models import Playbook


@pytest.fixture
def maria(django_user_model):
    return django_user_model.objects.create_user(
        username="maria_cat", password="x", email="maria_cat@example.com"
    )


@pytest.fixture
def design_and_dev(maria):
    design = Playbook.objects.create(
        name="Design Book",
        description="A design methodology for product teams here.",
        category="design",
        visibility="public",
        status="released",
        author=maria,
        version=1.0,
    )
    development = Playbook.objects.create(
        name="Dev Book",
        description="A development methodology for product teams.",
        category="development",
        visibility="public",
        status="released",
        author=maria,
        version=1.0,
    )
    return design, development


@pytest.mark.django_db
def test_guest_playbook_list_with_category_design_shows_only_design(
    client, design_and_dev
):
    """Guest ?category=design keeps Design and hides Development."""
    design, development = design_and_dev
    response = client.get(reverse("playbook_list"), {"category": "design"})
    assert response.status_code == 200
    body = response.content
    assert b'data-testid="playbooks-category-tabs"' in body
    assert b"fa-pen-ruler" in body
    assert f"public-playbook-card-{design.pk}".encode() in body
    assert f"public-playbook-card-{development.pk}".encode() not in body


@pytest.mark.django_db
def test_guest_playbook_list_with_empty_category_shows_empty_alert(client, maria):
    """Guest Investment filter with no matching books shows the empty category alert."""
    Playbook.objects.create(
        name="Only Design",
        description="A design methodology for product teams here.",
        category="design",
        visibility="public",
        status="released",
        author=maria,
        version=1.0,
    )
    response = client.get(reverse("playbook_list"), {"category": "investment"})
    assert response.status_code == 200
    assert b'data-testid="playbooks-category-empty"' in response.content
    assert b"Investment" in response.content
