"""Serve exact cached CDN responses to isolated browsers, preserving all application requests."""

import base64
import json
import re
from functools import lru_cache
from pathlib import Path

import pytest


@lru_cache(maxsize=1)
def assets() -> dict:
    """Load the immutable browser assets fetched during test-image preparation."""
    return json.loads(Path("/opt/mimir-browser-assets.json").read_text())


@pytest.hookimpl(hookwrapper=True)
def pytest_fixture_setup(fixturedef, request):
    """Attach the real asset cache when the project creates its Playwright context."""
    outcome = yield
    if fixturedef.argname != "context" or outcome.excinfo:
        return
    ctx = outcome.get_result()
    if not hasattr(ctx, "route"):
        return

    def respond(route):
        cached = assets().get(route.request.url)
        if not cached:
            route.fallback()
            return
        route.fulfill(
            status=cached["status"],
            body=base64.b64decode(cached["body"]),
            headers={
                "Content-Type": cached["content_type"],
                **({"Access-Control-Allow-Origin": cached["cors"]} if cached.get("cors") else
                   {}),
            },
        )

    ctx.route(re.compile(r"^https://(?:cdn\.jsdelivr\.net|unpkg\.com|fonts\.googleapis\.com|fonts\.gstatic\.com|(?:kit|ka-f|ka-p)\.fontawesome\.com)/"), respond)
