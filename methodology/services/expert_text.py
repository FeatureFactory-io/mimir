"""Shared pure presentation primitives; no ORM, profile query or contact data."""

from __future__ import annotations

from urllib.parse import urlencode

from methodology.models.playbook import Playbook

CATEGORY_LABELS = dict(Playbook.CATEGORY_CHOICES)
LIST_CATEGORY_ALL = "all"

# Font Awesome Pro solid glyph for the All-categories pill.
ALL_CATEGORIES_ICON = "fa-grid-2"

# One FA Pro solid icon per Playbook.CATEGORY_CHOICES slug (Experts + Playbooks).
CATEGORY_ICONS = {
    "product": "fa-cube",
    "development": "fa-code",
    "research": "fa-flask",
    "design": "fa-pen-ruler",
    "data_science": "fa-chart-scatter",
    "creative": "fa-paintbrush",
    "business": "fa-briefcase",
    "investment": "fa-chart-line",
    "management": "fa-arrow-progress",
    "other": "fa-ellipsis",
}


def format_karma(points: int) -> str:
    """Format nonnegative integral Karma using thousands separators.

    :param points: Live numeric total. Example: 8200.
    :return: Readable numeric text. Example: "8,200".
    :raises ValueError: For boolean, noninteger or negative values.
    """
    if type(points) is not int or points < 0:
        raise ValueError("Karma points must be a nonnegative integer.")
    return f"{points:,}"


def category_label(category_slug: str) -> str:
    """Resolve an internal category slug using existing Playbook choices.

    :param category_slug: Recognized canonical slug. Example: "design".
    :return: Existing user-facing category label. Example: "Design".
    :raises ValueError: For an unsupported or malformed slug.
    """
    if not isinstance(category_slug, str) or category_slug not in CATEGORY_LABELS:
        raise ValueError("Unrecognized playbook category.")
    return CATEGORY_LABELS[category_slug]


def category_icon(category_slug: str) -> str:
    """Return the FA Pro solid icon name for a category slug or ``all``.

    :param category_slug: Canonical slug or ``all``. Example: "design"
    :return: Icon class fragment without the ``fa-solid`` prefix. Example: "fa-pen-ruler"
    :raises ValueError: For an unsupported or malformed slug.
    """
    if category_slug == LIST_CATEGORY_ALL:
        return ALL_CATEGORIES_ICON
    if not isinstance(category_slug, str) or category_slug not in CATEGORY_ICONS:
        raise ValueError("Unrecognized playbook category.")
    return CATEGORY_ICONS[category_slug]


def resolve_list_category(raw: str | None) -> str:
    """Normalize a ``?category=`` query to a known slug or ``all``.

    :param raw: Query value. Example: "design"
    :return: Canonical slug or ``all``. Example: "design"
    """
    if raw in (None, "", LIST_CATEGORY_ALL):
        return LIST_CATEGORY_ALL
    if isinstance(raw, str) and raw in CATEGORY_LABELS:
        return raw
    return LIST_CATEGORY_ALL


def category_pill_options(
    selected_category: str,
    *,
    list_path: str,
    test_id_prefix: str,
) -> tuple[dict[str, object], ...]:
    """Build All + ten category pill dicts for the shared include.

    :param selected_category: Active slug or ``all``. Example: "design"
    :param list_path: List URL path. Example: "/playbooks/"
    :param test_id_prefix: Hook prefix. Example: "playbooks-category"
    :return: Ordered option dicts with icon, url, current, test_id.
    :raises ValueError: For an unsupported selected slug other than ``all``.
    """
    if selected_category != LIST_CATEGORY_ALL:
        category_label(selected_category)
    options: list[dict[str, object]] = [
        {
            "slug": LIST_CATEGORY_ALL,
            "label": "All categories",
            "icon": category_icon(LIST_CATEGORY_ALL),
            "url": f"{list_path}?{urlencode({'category': LIST_CATEGORY_ALL})}",
            "current": selected_category == LIST_CATEGORY_ALL,
            "test_id": f"{test_id_prefix}-all",
        }
    ]
    options.extend(
        {
            "slug": slug,
            "label": label,
            "icon": category_icon(slug),
            "url": f"{list_path}?{urlencode({'category': slug})}",
            "current": slug == selected_category,
            "test_id": f"{test_id_prefix}-{slug}",
        }
        for slug, label in CATEGORY_LABELS.items()
    )
    return tuple(options)


def display_initials(display_name: str) -> str:
    """Return uppercase initials from at most the first two name components.

    :param display_name: Nonblank public display name. Example: "Maria Rodriguez".
    :return: At most two initials. Example: "MR".
    :raises ValueError: For a nonstring or blank name.
    """
    if not isinstance(display_name, str) or not display_name.strip():
        raise ValueError("Display name must be nonblank text.")
    return "".join(component[0].upper() for component in display_name.split()[:2])


def format_numeric_fallback(
    released_public_playbook_count: int, successful_gui_copy_count: int
) -> str:
    """Format current public-book and eligible GUI author-copy counts.

    :param released_public_playbook_count: Current public releases. Example: 2.
    :param successful_gui_copy_count: GUI author-consumption events. Example: 47.
    :return: Singular-aware fallback. Example: "2 released playbooks · 47 copies".
    :raises ValueError: For boolean, noninteger or negative counts.
    """
    books = format_karma(released_public_playbook_count)
    copies = format_karma(successful_gui_copy_count)
    book_label = "playbook" if released_public_playbook_count == 1 else "playbooks"
    copy_label = "copy" if successful_gui_copy_count == 1 else "copies"
    return f"{books} released {book_label} · {copies} {copy_label}"
