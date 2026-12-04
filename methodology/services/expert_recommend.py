"""Recommend mailto links built only from public expert projections."""

from __future__ import annotations

import logging
from urllib.parse import quote

from methodology.services.expert_text import category_label, display_initials, format_karma, format_numeric_fallback
from methodology.services.experts_service import (
    ExpertProjection,
    PublicExpertBook,
    PublicExpertDetail,
)

logger = logging.getLogger(__name__)
_LOG = "expert_recommend"
_MAX_BODY_CHARS = 2000
_SUBJECT_PREFIX = "My recommendation: "


def build_expert_recommend_mailto(
    detail: PublicExpertDetail, *, profile_absolute_url: str
) -> str:
    """Compose an empty-To mailto for visitor-driven recommendations.

    :param detail: Allowlisted public detail. Example: Maria's Cedar payload.
    :param profile_absolute_url: Absolute profile URL. Example: "https://host/experts/mrodriguez/".
    :return: Safe mailto href without a recipient. Example: "mailto:?subject=...".
    :raises ValueError: For malformed detail values or profile URL.
    """
    if not isinstance(profile_absolute_url, str) or not profile_absolute_url.startswith(
        ("http://", "https://")
    ):
        raise ValueError("Profile URL must be an absolute http(s) URL.")
    username = detail["username"]
    logger.info("%s | beat=entry username=%s", _LOG, username)
    subject = f"{_SUBJECT_PREFIX}{detail['name']}"
    body = _recommend_body(detail, profile_absolute_url)
    body_chars = len(body)
    if body_chars > _MAX_BODY_CHARS:
        body = body[: _MAX_BODY_CHARS - 1] + "…"
    href = (
        f"mailto:?subject={quote(subject)}&body={quote(body)}"
    )
    logger.info(
        "%s | beat=exit username=%s body_chars=%s email_lookup=false",
        _LOG,
        username,
        body_chars,
    )
    return href


def build_expert_recommend_mailto_from_projection(
    projection: ExpertProjection,
    *,
    summary: str | None,
    public_books: tuple[PublicExpertBook, ...],
    profile_absolute_url: str,
) -> str:
    """Build recommend href from a leaderboard projection and public books.

    :param projection: Listed expert snapshot. Example: Maria projection.
    :param summary: Stored paragraph or None. Example: Cedar summary text.
    :param public_books: Released public titles. Example: Accessibility Audit Playbook.
    :param profile_absolute_url: Absolute profile URL. Example: "https://host/experts/mrodriguez/".
    :return: Empty-To mailto href. Example: "mailto:?subject=...".
    :raises ValueError: For invalid projection or URL inputs.
    """
    if projection.primary_category is None:
        raise ValueError("Recommend requires a resolved primary category.")
    detail: PublicExpertDetail = {
        "subject_id": projection.user_id,
        "username": projection.username,
        "name": projection.display_name,
        "initials": display_initials(projection.display_name),
        "total_karma": projection.total_points,
        "formatted_karma": format_karma(projection.total_points),
        "primary_category": category_label(projection.primary_category),
        "summary": summary or "",
        "numeric_fallback": format_numeric_fallback(
            len(public_books), projection.successful_gui_copy_count
        ),
        "source_rows": (),
        "category_rows": (),
        "public_playbooks": public_books,
    }
    return build_expert_recommend_mailto(
        detail, profile_absolute_url=profile_absolute_url
    )


def _recommend_body(detail: PublicExpertDetail, profile_url: str) -> str:
    """Format public contributions and the profile link for the mail body.

    :param detail: Public expert payload. Example: Maria detail dict.
    :param profile_url: Absolute profile link. Example: "https://x/experts/mrodriguez/".
    :return: Plain-text body. Example: summary line plus URL.
    """
    summary = detail["summary"].strip() or detail["numeric_fallback"]
    lines = [
        summary,
        f"Karma: {detail['formatted_karma']}",
        f"Primary category: {detail['primary_category']}",
    ]
    for book in detail["public_playbooks"]:
        lines.append(book["title"])
    lines.append(profile_url)
    return "\n".join(lines)