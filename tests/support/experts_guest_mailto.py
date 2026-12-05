"""Guest mailto disclosure assertion shared with the DB-free browser runner."""

from __future__ import annotations

import re
from html import unescape
from urllib.parse import unquote

_MAILTO_WITH_DESTINATION = re.compile(r"mailto:(?!\?)", re.IGNORECASE)


def assert_guest_mailto_policy(document: str) -> None:
    """Allow Recommend mailto links while forbidding Reach out recipients.

    :param document: Raw or decoded HTML. Example: guest Experts list response.
    :return: None when all rendered mailto destinations have an empty To.
    :raises AssertionError: If a mailto includes a recipient destination.
    """
    if _MAILTO_WITH_DESTINATION.search(unquote(unescape(document))):
        raise AssertionError("Guest HTML contains a Reach out mail destination")
