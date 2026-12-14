"""E2E: My PIPs / My playbooks never overlap or scroll at IA viewports (BUG-3)."""

from __future__ import annotations

import pytest
from django.contrib.auth import get_user_model
from e2e_helpers import login
from playwright.sync_api import Page

from accounts.models import mark_email_verified
from methodology.models import Playbook, ProcessImprovementProposal

pytestmark = [pytest.mark.e2e, pytest.mark.django_db(transaction=True)]

User = get_user_model()
PASSWORD = "testpass123"
VIEWPORTS = {  # IA §11 target CSS viewports
    "wide-low": (1280, 800),
    "large-desktop": (1920, 1080),
    "laptop": (1512, 982),
    "tablet-portrait": (768, 1024),
    "tablet-landscape": (1024, 768),
    "phone": (390, 844),
    "minimum-phone": (360, 800),
}
MD_BREAKPOINT = 768


@pytest.fixture
def pat(transactional_db):
    user = User.objects.create_user(username="pat", email="p@example.com", password=PASSWORD)
    mark_email_verified(user)
    for name in ("Delivery Constraint & Opportunity Analysis", "Edda with a very long name indeed"):
        playbook = Playbook.objects.create(name=name, author=user, category="development")
        ProcessImprovementProposal.objects.create(
            playbook=playbook,
            title="Initialize delivery data and reconstruct pre-cutover history",
            summary="", created_by=user, status=ProcessImprovementProposal.STATUS_DRAFT,
        )
    return user


def _open(page: Page, live_server_url: str, size: tuple[int, int]) -> None:
    page.set_viewport_size({"width": size[0], "height": size[1]})
    login(page, live_server_url, "pat", PASSWORD)
    page.goto(f"{live_server_url.rstrip('/')}/auth/user/profile/")


@pytest.mark.parametrize("name", VIEWPORTS)
def test_no_page_overflow_overlap_or_inner_scroll(page, live_server_url, pat, name):
    width, height = VIEWPORTS[name]
    _open(page, live_server_url, (width, height))
    metrics = page.evaluate(
        """() => {
          const box = (id) => document.querySelector(`[data-testid="${id}"]`).getBoundingClientRect();
          const pips = box('profile-pips-section'), books = box('profile-playbooks-section');
          const overlap = !(pips.right <= books.left + 1 || books.right <= pips.left + 1
                         || pips.bottom <= books.top + 1 || books.bottom <= pips.top + 1);
          const scrollers = [...document.querySelectorAll(
            '[data-testid="profile-pips-section"] .table-responsive, [data-testid="profile-playbooks-section"] .table-responsive')]
            .filter((el) => el.offsetParent !== null)
            .filter((el) => el.scrollWidth > el.clientWidth + 1).length;
          return {overlap, scrollers,
                  pageOverflow: document.documentElement.scrollWidth > document.documentElement.clientWidth + 1};
        }"""
    )
    assert not metrics["overlap"], f"cards overlap at {name}"
    assert metrics["scrollers"] == 0, f"table scrolls horizontally at {name}"
    assert not metrics["pageOverflow"], f"page overflows horizontally at {name}"


@pytest.mark.parametrize("name", VIEWPORTS)
def test_representation_matches_breakpoint(page, live_server_url, pat, name):
    width, height = VIEWPORTS[name]
    _open(page, live_server_url, (width, height))
    table_visible = page.locator('[data-testid="profile-pips-table-wrap"]').is_visible()
    list_visible = page.locator('[data-testid="profile-pips-list"]').is_visible()
    assert table_visible == (width >= MD_BREAKPOINT)
    assert list_visible == (width < MD_BREAKPOINT)
