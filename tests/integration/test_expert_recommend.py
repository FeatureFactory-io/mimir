"""Recommend mailto built from public projections only."""

from __future__ import annotations

from urllib.parse import parse_qs, unquote, urlparse

import pytest
from django.test import Client
from django.urls import reverse

from tests.support.experts_data import CedarDataset
from tests.support.experts_html import find_by_test_id
from tests.support.log_story import assert_log_story

pytestmark = pytest.mark.django_db


def _parse_mailto(href: str) -> tuple[str, str]:
    parsed = urlparse(href)
    query = parse_qs(parsed.query)
    return unquote(query["subject"][0]), unquote(query["body"][0])


def test_guest_recommend_mailto_has_empty_to_and_public_body(
    client: Client, cedar_dataset: CedarDataset, caplog
) -> None:
    """Guest Bob gets Recommend with empty To and no expert email in the body."""
    client.logout()
    response = client.get(reverse("experts_list"), {"category": "design"})
    html = response.content.decode()
    link = find_by_test_id(html, "experts-recommend-mrodriguez")
    href = dict(link.attributes)["href"]
    assert href.startswith("mailto:")
    assert urlparse(href).path in ("", None)
    subject, body = _parse_mailto(href)
    assert subject == "My recommendation: Maria Rodriguez"
    assert body.startswith("Maria Rodriguez maintains Accessibility Audit Playbook")
    assert "Karma:" not in body
    assert "maria.rodriguez@example.com" not in body
    assert body.endswith("/experts/mrodriguez/")


def test_expert_recommend_log_story_happy(
    client: Client, cedar_dataset: CedarDataset, caplog
) -> None:
    """Prove recommend builder logs body_chars and email_lookup=false."""
    with caplog.at_level("INFO"):
        client.get(reverse("experts_list"), {"category": "design"})
    assert_log_story(
        caplog,
        where="expert_recommend",
        beats={
            "entry": ("beat=entry", "username=mrodriguez"),
            "exit": ("beat=exit", "email_lookup=false", "body_chars="),
        },
    )