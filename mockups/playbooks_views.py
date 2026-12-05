"""DEBUG-only Playbooks list prototypes (category pills), no datastore reads."""

from __future__ import annotations

import logging
from urllib.parse import urlencode

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse

from methodology.models.playbook import Playbook
from methodology.services.expert_text import category_icon
from mockups.views import MOCK_INDEX_GROUPS, _index_group_with_hrefs

logger = logging.getLogger(__name__)

LIST_CATEGORY_ALL = "all"
SCREEN_ID = "FOB-PLAYBOOKS-LIST+FIND-1"

_CATEGORY_LABELS = dict(Playbook.CATEGORY_CHOICES)


def _card(
    *,
    pk: int,
    name: str,
    author_label: str,
    owned: bool,
    description: str,
    category: str,
    version: str,
    updated: str,
) -> dict:
    """Build one fixture card with a display label for its category.

    :param pk: Fixture id. Example: 50
    :param name: Title. Example: "EDA with Python, Pandas and Jupyter"
    :param author_label: Subtitle. Example: "by you"
    :param owned: Owner card vs public-by-others. Example: True
    :param description: Short blurb. Example: "Turn a datalake catalog…"
    :param category: Canonical slug. Example: "data_science"
    :param version: Display version. Example: "30.8"
    :param updated: Relative stamp. Example: "2 months ago"
    :return: Template row. Example: {"category_label": "Data Science", ...}
    """
    return {
        "pk": pk,
        "name": name,
        "author_label": author_label,
        "owned": owned,
        "description": description,
        "category": category,
        "category_label": _CATEGORY_LABELS[category],
        "status": "Released",
        "status_css": "success",
        "version": version,
        "updated": updated,
    }


# Representative fixture cards (fictional; mirrors remapped prod-ish mix).
MOCK_PLAYBOOKS = (
    _card(
        pk=3,
        name="Junior Edda",
        author_label="by admin",
        owned=True,
        description=(
            "End-to-end AI-assisted SaaS delivery across Kickoff through Incident Response."
        ),
        category="development",
        version="92.0",
        updated="2 months ago",
    ),
    _card(
        pk=50,
        name="EDA with Python, Pandas and Jupyter",
        author_label="by you",
        owned=True,
        description=(
            "Turn a datalake catalog into decision-ready EDA with information gain on Y."
        ),
        category="data_science",
        version="30.8",
        updated="2 months ago",
    ),
    _card(
        pk=45,
        name="Delivery Constraint & Opportunity Analysis",
        author_label="by you",
        owned=True,
        description=(
            "Reconstruct the delivery cycle from real events and rank what to eliminate."
        ),
        category="management",
        version="25.1",
        updated="2 months ago",
    ),
    _card(
        pk=51,
        name="Testing a Business Idea",
        author_label="by you",
        owned=True,
        description="Validate a venture hypothesis before building the product.",
        category="business",
        version="46.0",
        updated="just now",
    ),
    _card(
        pk=53,
        name="GUI for UX Design",
        author_label="by you",
        owned=True,
        description="Structure GUI exploration and critique for UX design work.",
        category="design",
        version="2.0",
        updated="just now",
    ),
    _card(
        pk=52,
        name="Video Production with Katalist",
        author_label="by you",
        owned=True,
        description="Produce narrative video assets with Katalist tooling.",
        category="creative",
        version="12.0",
        updated="just now",
    ),
    _card(
        pk=38,
        name="Playbook for Playbooks",
        author_label="by admin",
        owned=False,
        description="Map source material into a well-structured Mimir playbook.",
        category="research",
        version="14.0",
        updated="3 months ago",
    ),
    _card(
        pk=39,
        name="Program Graphs for Code Analysis",
        author_label="by admin",
        owned=False,
        description="Encode source as program graphs for variable-centric reasoning.",
        category="research",
        version="4.9",
        updated="6 months ago",
    ),
)


def playbooks_list(request: HttpRequest) -> HttpResponse:
    """Render FOB-PLAYBOOKS-LIST+FIND-1 with Experts-identical category pills.

    :param request: GET /mockups/playbooks/?category=design&guest=1
    :return: Rendered mockup. Example: HTTP 200 with Design cards only
    """
    category = _selected_category(request)
    is_guest = request.GET.get("guest") == "1"
    label = (
        "All categories"
        if category == LIST_CATEGORY_ALL
        else dict(Playbook.CATEGORY_CHOICES).get(category, category)
    )
    playbooks = _filtered_playbooks(category)
    logger.info(
        "Mockup: playbooks_list | category=%s guest=%s count=%s",
        category,
        is_guest,
        len(playbooks),
    )
    context = {
        "screen_id": SCREEN_ID,
        "selected_category": category,
        "selected_category_label": label,
        "category_options": _category_options(category, is_guest=is_guest),
        "playbooks": playbooks,
        "has_playbooks": bool(playbooks),
        "is_guest_browse": is_guest,
        "mockup_inventory": [
            _index_group_with_hrefs(group) for group in MOCK_INDEX_GROUPS
        ],
    }
    return render(request, "mockups/playbooks/list.html", context)


def _selected_category(request: HttpRequest) -> str:
    """Resolve category query the same way Experts does.

    :param request: Actual request. Example: GET ?category=design
    :return: Canonical slug or ``all``. Example: "design"
    """
    raw = request.GET.get("category")
    if raw in (None, "", LIST_CATEGORY_ALL):
        return LIST_CATEGORY_ALL
    valid = {slug for slug, _label in Playbook.CATEGORY_CHOICES}
    if raw in valid:
        return raw
    logger.info(
        "Mockup: playbooks_list | branch | reason=invalid_category category=%s",
        raw,
    )
    return LIST_CATEGORY_ALL


def _filtered_playbooks(category: str) -> list[dict]:
    """Filter fixture cards by stored category slug.

    :param category: Slug or ``all``. Example: "design"
    :return: Matching fixture rows. Example: one Design playbook
    """
    if category == LIST_CATEGORY_ALL:
        return list(MOCK_PLAYBOOKS)
    return [row for row in MOCK_PLAYBOOKS if row["category"] == category]


def _category_options(selected: str, *, is_guest: bool) -> list[dict]:
    """Build All + ten category pills with mockup URLs.

    :param selected: Active slug or ``all``. Example: "design"
    :param is_guest: When True, preserve guest=1 on links.
    :return: Pill dicts for the nav. Example: [{"label": "Design", "current": True}]
    :raises ValueError: Never for recognized selected values after resolution.
    """
    list_path = reverse("mockup_playbooks_list")

    def _url(slug: str) -> str:
        params: dict[str, str] = {"category": slug}
        if is_guest:
            params["guest"] = "1"
        return f"{list_path}?{urlencode(params)}"

    options = [
        {
            "label": "All categories",
            "icon": category_icon(LIST_CATEGORY_ALL),
            "url": _url(LIST_CATEGORY_ALL),
            "current": selected == LIST_CATEGORY_ALL,
            "test_id": "playbooks-category-all",
        }
    ]
    for slug, label in Playbook.CATEGORY_CHOICES:
        options.append(
            {
                "label": label,
                "icon": category_icon(slug),
                "url": _url(slug),
                "current": slug == selected,
                "test_id": f"playbooks-category-{slug}",
            }
        )
    return options
