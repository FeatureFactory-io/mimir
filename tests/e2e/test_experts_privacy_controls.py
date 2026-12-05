"""Playwright proofs for Experts privacy controls and guest Recommend."""

from __future__ import annotations

import re

import pytest
from django.urls import reverse
from e2e_helpers import login
from playwright.sync_api import Page, expect

from tests.support.experts_data import CEDAR_PASSWORD, CedarDataset

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]


def test_maria_board_off_yields_404_for_elena(
    page: Page,
    live_server_url: str,
    cedar_dataset: CedarDataset,
) -> None:
    """Maria unlists herself; Elena no longer sees her card and gets 404 on detail."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    elena = cedar_dataset.users_by_username["esvensson"]
    base = live_server_url.rstrip("/")
    login(page, live_server_url, maria.username, CEDAR_PASSWORD)
    page.goto(f"{base}{reverse('profile')}")
    page.uncheck('[data-testid="profile-show-on-experts"]')
    page.click('[data-testid="profile-privacy-save"]')
    page.context.clear_cookies()
    login(page, live_server_url, elena.username, CEDAR_PASSWORD)
    page.goto(f"{base}{reverse('experts_list')}?category=design")
    expect(page.get_by_test_id("experts-card-mrodriguez")).to_have_count(0)
    page.goto(f"{base}{reverse('expert_detail', kwargs={'username': 'mrodriguez'})}")
    expect(page.get_by_test_id("expert-unavailable")).to_be_visible()


def test_maria_email_off_disables_reach_out_but_recommend_works(
    page: Page,
    live_server_url: str,
    cedar_dataset: CedarDataset,
) -> None:
    """Hidden email keeps the card; Reach out is disabled; Recommend mailto remains."""
    maria = cedar_dataset.users_by_username["mrodriguez"]
    elena = cedar_dataset.users_by_username["esvensson"]
    base = live_server_url.rstrip("/")
    login(page, live_server_url, maria.username, CEDAR_PASSWORD)
    page.goto(f"{base}{reverse('profile')}")
    page.uncheck('[data-testid="profile-share-email"]')
    page.click('[data-testid="profile-privacy-save"]')
    page.context.clear_cookies()
    login(page, live_server_url, elena.username, CEDAR_PASSWORD)
    page.goto(f"{base}{reverse('experts_list')}?category=design")
    recommend = page.get_by_test_id("experts-recommend-mrodriguez")
    expect(recommend).to_have_attribute("href", re.compile(r"^mailto:\?"))
    expect(
        page.get_by_test_id("experts-reach-out-disabled-mrodriguez")
    ).to_be_disabled()
    page.context.clear_cookies()
    for path in (
        f"{reverse('experts_list')}?category=design",
        reverse("expert_detail", kwargs={"username": maria.username}),
    ):
        page.goto(f"{base}{path}")
        wrapper = page.get_by_test_id("experts-reach-out-hidden-tooltip")
        disabled = wrapper.get_by_test_id("experts-reach-out-disabled-mrodriguez")
        expect(disabled).to_be_disabled()
        expect(disabled).not_to_have_attribute("href", re.compile(r".*"))
        expect(wrapper).to_contain_text(
            "Expert chose not to share contact information."
        )
        expect(recommend).to_have_attribute("href", re.compile(r"^mailto:\?"))
        assert maria.email not in page.content()


def test_guest_recommend_has_empty_to(
    page: Page,
    live_server_url: str,
    cedar_dataset: CedarDataset,
) -> None:
    """Anonymous visitor gets the same empty-To Recommend href on the Design list."""
    _ = cedar_dataset
    base = live_server_url.rstrip("/")
    page.goto(f"{base}{reverse('experts_list')}?category=design")
    href = page.get_by_test_id("experts-recommend-mrodriguez").get_attribute("href")
    assert href is not None and href.startswith("mailto:?")
