"""DEBUG-only prototype: "How to use Playbooks?" informer on View Playbook (BPE-08).

No datastore reads; all data is hardcoded fixtures.
"""

from __future__ import annotations

import logging

from django.http import HttpRequest, HttpResponse
from django.shortcuts import render

logger = logging.getLogger(__name__)

SCREEN_ID = "FOB-PLAYBOOKS-VIEW_PLAYBOOK-1"

VIEWER_GUEST = "guest"
VIEWER_MEMBER = "member"

MOCK_PLAYBOOK = {
    "pk": 1,
    "name": "Edda",
    "description": "Develop, deploy and operate web-based SaaS products.",
    "category": "Development",
    "version": "1.0",
    "status": "Released",
    "status_color": "primary",
    "visibility": "Public",
    "author": "denis",
    "updated": "2 weeks",
    "created": "3 months",
    "source": "Owned",
}

MOCK_WORKFLOWS = (
    {
        "pk": 11,
        "name": "Envision the System",
        "abbreviation": "ESM",
        "description": "User journey, screen flows, feature files, mockups.",
    },
    {
        "pk": 12,
        "name": "Define Architecture",
        "abbreviation": "DTA",
        "description": "Technical decisions across 16 domains into the SAO.",
    },
    {
        "pk": 13,
        "name": "Build Feature",
        "abbreviation": "BPE",
        "description": "Plan, implement, test and ship one feature.",
    },
)

MOCK_STATS = (
    {
        "key": "workflows",
        "label": "Workflows",
        "count": 3,
        "icon": "fa-diagram-project",
        "tone": "primary",
    },
    {
        "key": "phases",
        "label": "Phases",
        "count": 8,
        "icon": "fa-bars-progress",
        "tone": "info",
    },
    {
        "key": "activities",
        "label": "Activities",
        "count": 33,
        "icon": "fa-list-check",
        "tone": "success",
    },
    {
        "key": "artifacts",
        "label": "Artifacts",
        "count": 12,
        "icon": "fa-gift",
        "tone": "warning",
    },
    {
        "key": "agents",
        "label": "Agents",
        "count": 5,
        "icon": "fa-brain-circuit",
        "tone": "primary",
    },
    {
        "key": "skills",
        "label": "Skills",
        "count": 12,
        "icon": "fa-hand-holding-magic",
        "tone": "danger",
    },
    {
        "key": "rules",
        "label": "Rules",
        "count": 38,
        "icon": "fa-scale-balanced",
        "tone": "secondary",
    },
)


def _context(*, viewer: str, collapsed: bool) -> dict:
    """Build the template context for one informer state.

    :param viewer: ``guest`` or ``member``. Example: "guest"
    :param collapsed: Informer starts collapsed (user chose to hide it earlier).
    :return: Template context dict.
    :raises ValueError: if ``viewer`` is not a known viewer kind.
    """
    if viewer not in (VIEWER_GUEST, VIEWER_MEMBER):
        raise ValueError(f"Unknown viewer kind: {viewer!r}")
    return {
        "screen_id": SCREEN_ID,
        "playbook": MOCK_PLAYBOOK,
        "workflows": MOCK_WORKFLOWS,
        "stats": MOCK_STATS,
        "is_guest": viewer == VIEWER_GUEST,
        "informer_collapsed": collapsed,
        "copy_prompt_text": "Follow the playbook activity below. (fixture text)",
        "mockup_page_id": "playbook-how-to-use",
        "force_clipboard_error": False,
    }


def _render_state(
    request: HttpRequest, *, viewer: str, collapsed: bool
) -> HttpResponse:
    """Log the chosen state and render the View Playbook mockup."""
    logger.info(
        "Mockup: playbook_how_to_use | viewer=%s collapsed=%s user=%s",
        viewer,
        collapsed,
        getattr(request.user, "username", "anonymous"),
    )
    return render(
        request,
        "mockups/playbooks/detail_how_to_use.html",
        _context(viewer=viewer, collapsed=collapsed),
    )


def how_to_use_guest(request: HttpRequest) -> HttpResponse:
    """FOB-PLAYBOOKS-VIEW_PLAYBOOK-1: informer for an anonymous visitor (full text)."""
    return _render_state(request, viewer=VIEWER_GUEST, collapsed=False)


def how_to_use_member(request: HttpRequest) -> HttpResponse:
    """FOB-PLAYBOOKS-VIEW_PLAYBOOK-1: informer for a signed-in user (steps 1-2 done)."""
    return _render_state(request, viewer=VIEWER_MEMBER, collapsed=False)


def how_to_use_collapsed(request: HttpRequest) -> HttpResponse:
    """FOB-PLAYBOOKS-VIEW_PLAYBOOK-1: informer collapsed by the user earlier."""
    return _render_state(request, viewer=VIEWER_GUEST, collapsed=True)
