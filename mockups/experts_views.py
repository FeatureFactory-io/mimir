"""DEBUG-only Experts prototypes using the Cedar fixture, without datastore reads."""

from __future__ import annotations

import json
import logging
import math
from pathlib import Path
from types import SimpleNamespace
from urllib.parse import urlencode

from django.conf import settings
from django.http import Http404, HttpRequest, HttpResponse
from django.shortcuts import render
from django.urls import reverse

from methodology.context_processors import build_shell_context
from methodology.models.playbook import Playbook
from methodology.services.expert_text import category_icon
from mockups.views import MOCK_INDEX_GROUPS, _index_group_with_hrefs

logger = logging.getLogger(__name__)
DATA_FILE = Path(settings.BASE_DIR) / "test-data/experts/cedar-rfp-01.json"
CATEGORIES = Playbook.CATEGORY_CHOICES
SOURCE_LABELS = {
    "Released": "Released playbooks",
    "PIP": "PIP contributions",
    "Consumption": "Consumption",
    "Learning": "Learning",
}
_RADAR_CENTER = 50.0
_RADAR_RADIUS = 32.0
_RADAR_RINGS = (0.25, 0.5, 0.75, 1.0)
_RADAR_FLOOR = 0.34


def _data() -> dict:
    """Read public fictional design data.

    :return: Cedar domain fixture dictionary.
    :raises FileNotFoundError: When the required design fixture is absent.
    """
    return json.loads(DATA_FILE.read_text())


def _person(person: dict) -> dict:
    """Project fixture fields into template display values without DB access.

    :param person: One fixture person.
    :return: Independent template dictionary with formatted points and initials.
    """
    result = dict(person)
    result["formatted_karma"] = f"{person['total_karma']:,}"
    result["initials"] = "".join(part[0] for part in person["name"].split()[:2])
    result["source_rows"] = [
        {"label": SOURCE_LABELS[key], "points": f"{value:,}"}
        for key, value in person.get("karma_by_source", {}).items()
    ]
    result["hint"] = person.get("summary") or (
        f"{len(person.get('public_playbooks', []))} released playbooks · {person.get('copy_count', 0)} copies"
    )
    result["category_rows"] = [
        {"label": key, "points": f"{value:,}"}
        for key, value in person.get("karma_by_category", {}).items()
    ]
    result["source_chart"] = _radar_chart(result["source_rows"])
    result["category_chart"] = _radar_chart(result["category_rows"])
    return result


def _radar_chart(rows: list[dict]) -> dict:
    """Map the same breakdown rows onto one radar plot.

    :param rows: Label and formatted points. Example: [{"label": "Design", "points": "13,900"}]
    :return: Geometry for the shared radar include. Example: {"spokes": [{"label": "Design", "points": "13,900", "place": "top"}], "empty": False}
    """
    amounts = [_radar_amount(row["points"]) for row in rows]
    peak = max(amounts) if amounts else 0
    spokes = [
        _radar_spoke(index, len(rows), row, amounts[index], peak)
        for index, row in enumerate(rows)
    ]
    summary = ", ".join(f"{row['label']} {row['points']}" for row in rows)
    return {
        "spokes": spokes,
        "polygon": " ".join(spoke["point"] for spoke in spokes),
        "rings": [f"{_RADAR_RADIUS * step:.2f}" for step in _RADAR_RINGS],
        "axes": [_radar_axis(index, len(rows)) for index in range(len(rows))],
        "summary": summary or "No karma in this breakdown",
        "radius": f"{_RADAR_RADIUS:.2f}",
        "has_sides": any(spoke["place"] in {"left", "right"} for spoke in spokes),
        "empty": not rows,
    }


def _radar_scale(amount: int, peak: int) -> float:
    """Keep smaller spokes apart while the largest still meets the outer ring.

    :param amount: Spoke amount. Example: 400
    :param peak: Largest amount on this chart. Example: 10000
    :return: Radius fraction from 0 to 1. Example: 0.37
    """
    if peak <= 0 or amount <= 0:
        return 0.0
    return _RADAR_FLOOR + (1.0 - _RADAR_FLOOR) * (amount / peak)


def _radar_amount(points: str) -> int:
    """Parse a formatted Karma amount.

    :param points: Display amount. Example: "13,900"
    :return: Integer amount. Example: 13900
    """
    return int(str(points).replace(",", ""))


def _radar_spoke(index: int, count: int, row: dict, amount: int, peak: int) -> dict:
    """Place one labeled value on the radar.

    :param index: Zero-based spoke. Example: 0
    :param count: Spoke count. Example: 2
    :param row: Display row. Example: {"label": "Design", "points": "13,900"}
    :param amount: Numeric points. Example: 13900
    :param peak: Largest amount in this chart. Example: 13900
    :return: Spoke geometry. Example: {"label": "Design", "place": "top", "point": "50.00,24.00"}
    """
    angle = _radar_angle(index, count)
    scale = _radar_scale(amount, peak)
    x = _RADAR_CENTER + math.cos(angle) * _RADAR_RADIUS * scale
    y = _RADAR_CENTER + math.sin(angle) * _RADAR_RADIUS * scale
    return {
        "label": row["label"],
        "points": row["points"],
        "place": _radar_place(angle),
        "point": f"{x:.2f},{y:.2f}",
        "x": f"{x:.2f}",
        "y": f"{y:.2f}",
    }


def _radar_axis(index: int, count: int) -> dict:
    """Draw one full spoke out to the outer ring.

    :param index: Zero-based spoke. Example: 1
    :param count: Spoke count. Example: 4
    :return: Outer end of the axis. Example: {"x2": "76.00", "y2": "50.00"}
    """
    angle = _radar_angle(index, count)
    return {
        "x2": f"{_RADAR_CENTER + math.cos(angle) * _RADAR_RADIUS:.2f}",
        "y2": f"{_RADAR_CENTER + math.sin(angle) * _RADAR_RADIUS:.2f}",
    }


def _radar_angle(index: int, count: int) -> float:
    """Space spokes evenly, starting at the top.

    :param index: Zero-based spoke. Example: 0
    :param count: Spoke count. Example: 4
    :return: Radians. Example: -1.5708
    """
    return -math.pi / 2 + (2 * math.pi * index / count)


def _radar_place(angle: float) -> str:
    """Choose the label side from the dominant axis.

    :param angle: Spoke angle in radians. Example: -1.5708
    :return: top, right, bottom, or left. Example: "top"
    """
    if abs(math.cos(angle)) > abs(math.sin(angle)):
        return "right" if math.cos(angle) > 0 else "left"
    return "top" if math.sin(angle) < 0 else "bottom"


def _context(request: HttpRequest, screen_id: str) -> dict:
    """Build a fictional shell without replacing request.user or reading accounts.

    :param request: Anonymous prototype request; guest=1 selects guest chrome.
    :param screen_id: Traceability ID from the journey.
    :return: Shell context and shared mockup inventory.
    """
    authenticated = request.GET.get("guest") != "1"
    actor = SimpleNamespace(
        is_authenticated=authenticated,
        is_staff=False,
        username="esvensson",
        first_name="Elena",
        last_name="Svensson",
    )
    shell_request = SimpleNamespace(user=actor, path="/experts/")
    context = build_shell_context(shell_request)
    context.update(
        {
            "user": actor,
            "screen_id": screen_id,
            "mock_authenticated": authenticated,
            "guest_query": "" if authenticated else "?guest=1",
            "nav_section": "experts",
            "unread_notification_count": 0,
            "pip_nav_unread_count": 0,
            "mockup_inventory": [
                _index_group_with_hrefs(group) for group in MOCK_INDEX_GROUPS
            ],
        }
    )
    for section in context["sidebar_sections"]:
        if section["id"] == "collaborate":
            section["items"].append(
                {
                    "slug": "experts",
                    "label": "Experts",
                    "url": reverse("mockup_experts_list"),
                    "testid": "nav-experts",
                    "icon": "fa-solid fa-user-graduate",
                    "active": True,
                }
            )
    return context


def experts_list(request: HttpRequest) -> HttpResponse:
    """Render ranked fixture cards for a selected playbook category.

    :param request: Prototype request with optional category/guest/state.
    :return: HTML design reference with persistent mockup chrome.
    """
    requested = (request.GET.get("category") or "all").casefold()
    guest = request.GET.get("guest") == "1"
    if requested not in {"all", *(value.casefold() for pair in CATEGORIES for value in pair)}:
        requested = "all"
    if requested in {"", "all"}:
        selected_slug = "all"
        selected_label = "All categories"
        people = [
            _person(p) for p in _data()["people"] if p["total_karma"] > 0
        ]
    else:
        selected_label = next(
            (
                label
                for slug, label in CATEGORIES
                if requested in {slug.casefold(), label.casefold()}
            ),
            "Design",
        )
        selected_slug = next(
            (slug for slug, label in CATEGORIES if label == selected_label),
            "design",
        )
        people = [
            _person(p)
            for p in _data()["people"]
            if p.get("karma_by_category", {}).get(selected_label, 0) > 0 and p["total_karma"] > 0
        ]
    people.sort(key=lambda p: (-p["total_karma"], p["username"]))
    context = _context(request, "FOB-EXPERTS-LIST+FIND-1")
    context.update(
        {
            "people": people[:5],
            "selected_category": selected_label,
            "categories": CATEGORIES,
            "category_options": _mock_category_options(selected_slug, guest=guest),
            "state": request.GET.get("state", "loaded"),
        }
    )
    logger.info(
        "Experts mockup list category=%s count=%s",
        selected_label,
        len(people[:5]),
    )
    return render(request, "mockups/experts/list.html", context)


def _mock_category_options(selected_slug: str, *, guest: bool) -> list[dict]:
    """Build Experts mockup pills with FA Pro icons for the shared include.

    :param selected_slug: Active category slug or ``all``. Example: "design"
    :param guest: Preserve guest=1 on links when True.
    :return: Pill option dicts for ``includes/category_pills.html``.
    """
    list_path = reverse("mockup_experts_list")

    def _url(slug: str) -> str:
        params: dict[str, str] = {"category": slug}
        if guest:
            params["guest"] = "1"
        return f"{list_path}?{urlencode(params)}"

    options = [
        {
            "label": "All categories",
            "icon": category_icon("all"),
            "url": _url("all"),
            "current": selected_slug == "all",
            "test_id": "experts-category-all",
        }
    ]
    for slug, label in CATEGORIES:
        options.append(
            {
                "label": label,
                "icon": category_icon(slug),
                "url": _url(slug),
                "current": slug == selected_slug,
                "test_id": f"experts-category-{slug}",
            }
        )
    return options


def expert_detail(request: HttpRequest, username: str) -> HttpResponse:
    """Render one eligible fixture profile and its public evidence.

    :param request: Prototype request; guest=1 disables contact.
    :param username: Fixture username.
    :return: Public profile design reference.
    :raises Http404: When the fixture person is missing or has no points.
    """
    person = next(
        (
            p
            for p in _data()["people"]
            if p["username"] == username and p["total_karma"] > 0
        ),
        None,
    )
    if person is None:
        raise Http404("Expert not found")
    context = _context(request, "FOB-EXPERT-VIEW-1")
    context["person"] = _person(person)
    logger.info(
        "Experts mockup detail username=%s source_spokes=%s category_spokes=%s",
        username,
        len(context["person"]["source_chart"]["spokes"]),
        len(context["person"]["category_chart"]["spokes"]),
    )
    return render(request, "mockups/experts/detail.html", context)


def expert_own_profile(request: HttpRequest) -> HttpResponse:
    """Render Maria's contribution section using existing account layout patterns.

    :param request: Prototype request, without live account authentication.
    :return: Own-profile design reference.
    """
    person = next(p for p in _data()["people"] if p["username"] == "mrodriguez")
    context = _context(request, "FOB-PROFILE-VIEW-1")
    context["person"] = _person(person)
    logger.info(
        "Experts mockup own profile username=%s source_spokes=%s category_spokes=%s",
        person["username"],
        len(context["person"]["source_chart"]["spokes"]),
        len(context["person"]["category_chart"]["spokes"]),
    )
    context["user"] = SimpleNamespace(
        is_authenticated=True,
        is_staff=False,
        username="mrodriguez",
        first_name="Maria",
        last_name="Rodriguez",
    )
    return render(request, "mockups/experts/own_profile.html", context)


def expert_playbook(request: HttpRequest, pk: int) -> HttpResponse:
    """Render public fixture evidence without querying a live playbook.

    :param request: Prototype request.
    :param pk: Numeric fixture playbook identifier.
    :return: Playbook evidence design reference.
    :raises Http404: When no public released fixture book matches.
    """
    book = next(
        (
            b
            for p in _data()["people"]
            for b in p.get("public_playbooks", [])
            if b["pk"] == pk
        ),
        None,
    )
    if book is None:
        raise Http404("Public playbook not found")
    context = _context(request, "FOB-PLAYBOOKS-VIEW_PLAYBOOK-1")
    context["book"] = book
    return render(request, "mockups/experts/playbook.html", context)
