"""Playbook detail Metadata author → public Experts profile link."""

from __future__ import annotations

from decimal import Decimal

import pytest
from django.test import Client
from django.urls import reverse

from methodology.models import ExpertProfile, Playbook
from methodology.services.experts_service import ExpertsService
from tests.support.experts_data import CedarDataset
from tests.support.experts_html import element_text, find_by_test_id

_APATEL_PLAYBOOK_PK = 6301
_MARIA_PLAYBOOK_PK = 6101


@pytest.mark.django_db
def test_metadata_author_links_for_public_expert(
    client: Client, cedar_dataset: CedarDataset
) -> None:
    """Cedar apatel (listed, positive Karma) renders an Experts profile link.

    :param client: Django test client. Example: anonymous GET.
    :param cedar_dataset: Real Cedar baseline. Example: playbook 6301 by apatel.
    :return: None when link href and test ids match the contract.
    :raises AssertionError: If plain text or wrong destination is shown.
    """
    playbook = cedar_dataset.playbooks_by_pk[_APATEL_PLAYBOOK_PK]
    response = client.get(reverse("playbook_detail", kwargs={"pk": playbook.pk}))
    assert response.status_code == 200
    link = find_by_test_id(response.content, "playbook-metadata-author-link")
    assert link.name == "a"
    href = dict(link.attributes)["href"]
    assert href == reverse("expert_detail", kwargs={"username": "apatel"})
    assert element_text(link) == "apatel"


@pytest.mark.django_db
def test_metadata_author_plain_text_for_zero_karma_author(
    client: Client, cedar_dataset: CedarDataset
) -> None:
    """Cedar nberg (zero Karma) on a readable public book shows plain username.

    :param client: Django test client. Example: anonymous GET.
    :param cedar_dataset: Real Cedar baseline. Example: Nora with total_points=0.
    :return: None when only the text span is present.
    :raises AssertionError: If a profile link is rendered.
    """
    nberg = cedar_dataset.users_by_username["nberg"]
    assert ExpertsService().project_user(nberg.pk).total_points == 0
    playbook = Playbook.objects.create(
        name="Accessible Workshop Starter Public Read",
        description="Readable public book for metadata author link test",
        category="product",
        author=nberg,
        visibility="public",
        status="released",
        version=Decimal("1.0"),
        source="owned",
    )
    response = client.get(reverse("playbook_detail", kwargs={"pk": playbook.pk}))
    assert response.status_code == 200
    text = find_by_test_id(response.content, "playbook-metadata-author-text")
    assert element_text(text) == "nberg"
    assert 'data-testid="playbook-metadata-author-link"' not in response.content.decode(
        "utf-8"
    )


@pytest.mark.django_db
def test_metadata_author_plain_text_when_author_unlisted(
    client: Client, cedar_dataset: CedarDataset
) -> None:
    """Unlisted positive-Karma author stays plain text (no /experts/ leak).

    :param client: Django test client. Example: authenticated viewer.
    :param cedar_dataset: Real Cedar baseline. Example: Maria's public book 6101.
    :return: None when author text is not linked.
    :raises AssertionError: If expert_detail href appears in metadata.
    """
    maria = cedar_dataset.users_by_username["mrodriguez"]
    ExpertProfile.objects.update_or_create(
        user_id=maria.pk,
        defaults={"show_on_experts": False, "share_email": True},
    )
    playbook = cedar_dataset.playbooks_by_pk[_MARIA_PLAYBOOK_PK]
    client.force_login(cedar_dataset.users_by_username["esvensson"])
    response = client.get(reverse("playbook_detail", kwargs={"pk": playbook.pk}))
    assert response.status_code == 200
    text = find_by_test_id(response.content, "playbook-metadata-author-text")
    assert element_text(text) == "mrodriguez"
    html = response.content.decode("utf-8")
    assert 'data-testid="playbook-metadata-author-link"' not in html