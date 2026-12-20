"""Highlight search query matches in result display text."""

import re

from django.utils.html import escape
from django.utils.safestring import SafeString, mark_safe


def highlight_search_term(text: str, query: str) -> SafeString:
    """Wrap case-insensitive query matches in ``<mark class="mm-search-highlight">``.

    :param text: Plain text to display (escaped before highlighting).
    :param query: User search query; empty query returns escaped text only.
    :return: Safe HTML string with highlighted spans.
    """
    if text is None:
        return mark_safe("")
    raw = str(text)
    needle = (query or "").strip()
    if not needle:
        return mark_safe(escape(raw))
    pattern = re.compile(re.escape(needle), re.IGNORECASE)
    parts: list[str] = []
    cursor = 0
    for match in pattern.finditer(raw):
        parts.append(escape(raw[cursor:match.start()]))
        parts.append(
            f'<mark class="mm-search-highlight">{escape(match.group(0))}</mark>'
        )
        cursor = match.end()
    parts.append(escape(raw[cursor:]))
    return mark_safe("".join(parts))
