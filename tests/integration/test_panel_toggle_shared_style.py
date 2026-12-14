"""Content Browser panel toggle uses the same component as the app-sidebar toggle (BUG-4)."""

from __future__ import annotations

import pytest
from django.contrib.auth.models import User
from django.test import Client
from django.urls import reverse

from methodology.models import Playbook
from tests.support.experts_html import find_by_test_id

SHARED = "mm-panel-toggle"
BOOTSTRAP_BUTTON_LOOK = {"btn", "btn-sm", "btn-outline-secondary", "border", "border-secondary", "rounded-circle"}


@pytest.fixture
def browser_html(db) -> str:
    user = User.objects.create_user(username="pat", email="pat@example.com", password="x")
    playbook = Playbook.objects.create(name="PB", author=user, category="development", visibility="public", status="released")
    client = Client()
    client.force_login(user)
    return client.get(reverse("browser_playbook", kwargs={"pk": playbook.pk})).content.decode("utf-8")


def _classes(html: str, test_id: str) -> set[str]:
    return set(dict(find_by_test_id(html, test_id).attributes)["class"].split())


@pytest.mark.django_db
def test_browser_toggle_with_shared_component_class(browser_html: str) -> None:
    assert SHARED in _classes(browser_html, "browser-toggle-left-panel")


@pytest.mark.django_db
def test_sidebar_toggle_with_shared_component_class(browser_html: str) -> None:
    assert SHARED in _classes(browser_html, "sidebar-collapse-toggle")


@pytest.mark.django_db
def test_browser_toggle_without_bootstrap_button_look(browser_html: str) -> None:
    leftovers = _classes(browser_html, "browser-toggle-left-panel") & BOOTSTRAP_BUTTON_LOOK
    assert not leftovers, f"dark-outline Bootstrap button classes must go: {sorted(leftovers)}"
