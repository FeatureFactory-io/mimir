"""Verify original bug journeys on the serving revision before issue closure."""

from __future__ import annotations

import json
import re
import subprocess
from datetime import UTC, datetime
from html import unescape
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from .cloud_issue_episode import REPO_URL

HOST = "mimir.featurefactory.io"
PRIOR_FIXES = {
    "203": "5669da699547f4ab50fd91c5f6c8fb523c5ff42a",
}


def observe_serving() -> dict[str, str]:
    """Read the public health document from the production hostname.

    :return: Health fields used as serving identity. Example: {"revision": "v0.0.88"}
    """
    request = Request(
        f"https://{HOST}/health/",
        headers={"Cache-Control": "no-cache"},
    )
    with urlopen(request, timeout=12) as response:
        payload = json.loads(response.read(20000))
    return {
        "status": str(payload.get("status", "")),
        "revision": str(payload.get("revision", "")),
        "database": str(payload.get("checks", {}).get("database", "")),
        "environment": str(payload.get("environment", "")),
    }


def serving_contains_required_commit(
    revision: str, required: str, tracker: Any = None
) -> bool:
    """Return whether the serving release commit contains the required merge.

    :param revision: Public health revision. Example: "v0.0.88"
    :param required: Full merge SHA. Example: "5669da699547f4ab50fd91c5f6c8fb523c5ff42a"
    :param tracker: Optional GitHub tracker when local tags are absent.
    :return: True only when the serving commit is a descendant of the merge.
    """
    serving = _revision_commit(revision, tracker)
    if not serving or not required:
        return False
    try:
        result = subprocess.run(
            ["git", "merge-base", "--is-ancestor", required, serving],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return _github_contains(tracker, required, serving)
    if result.returncode in {0, 1}:
        return result.returncode == 0
    return _github_contains(tracker, required, serving)


def required_commit(row: dict[str, Any]) -> str:
    """Resolve the merge that serving verification must find.

    :param row: Canonical issue episode.
    :return: Full SHA or empty when the repair has not merged.
    """
    integration = row.get("bpe09_handoff", {}).get("integration") or {}
    merged = str(integration.get("commit") or "")
    if merged:
        return merged
    return PRIOR_FIXES.get(str(row.get("subject", "")), "")


def verify_serving_journey(
    issue: str, health: dict[str, Any], journey: dict[str, Any]
) -> dict[str, Any]:
    """Judge one original journey against serving health and captured evidence.

    :param issue: Tracker number. Example: "306"
    :param health: observe_serving() result.
    :param journey: Captured journey evidence for that issue.
    :return: Receipt with journey_passed and close eligibility inputs.
    """
    healthy = (
        health.get("status") == "healthy"
        and health.get("database") == "ok"
        and bool(health.get("revision"))
    )
    passed = healthy and _journey_matches(issue, journey)
    return {
        "issue": issue,
        "health": health,
        "journey": journey,
        "journey_passed": passed,
        "checked_at": datetime.now(UTC).isoformat(),
    }


def close_allowed(receipt: dict[str, Any]) -> bool:
    """Allow closure only after the serving revision contains the fix and the journey passed.

    :param receipt: verify_serving_journey() plus serving_contains_fix.
    :return: True when both serving identity and the original journey passed.
    """
    health = receipt.get("health") or {}
    return bool(
        receipt.get("serving_contains_fix")
        and receipt.get("journey_passed")
        and health.get("status") == "healthy"
        and health.get("database") == "ok"
    )


def reconcile_row(
    table: Any, tracker: Any, row: dict[str, Any], health: dict[str, Any]
) -> dict[str, Any]:
    """Retain custody until the serving revision contains the fix and the journey passes.

    :param table: Canonical ledger table.
    :param tracker: GitHub tracker used only for receipts.
    :param row: Episode in prior-evidence-review or awaiting-serving-verification.
    :param health: Current serving health.
    :return: Serving receipt. Does not close the GitHub issue.
    """
    required = required_commit(row)
    contains = bool(required) and serving_contains_required_commit(
        str(health.get("revision", "")), required, tracker
    )
    issue = str(row.get("subject", ""))
    receipt = verify_serving_journey(issue, health, capture_serving_journey(issue))
    receipt["serving_contains_fix"] = contains
    receipt["required_commit"] = required
    receipt["close_allowed"] = close_allowed(receipt)
    _record_waiting(table, row, receipt)
    return receipt


def capture_serving_journey(issue: str) -> dict[str, Any]:
    """Collect serving-page evidence for the original bug journey.

    :param issue: Tracker number. Example: "306"
    :return: Journey evidence. Missing authenticated surfaces stay empty and fail closed.
    """
    if issue == "302":
        return _capture_search_highlights()
    if issue == "306":
        return _capture_activity_relationships()
    if issue == "203":
        return {"duplicate_status": None, "draft_preserved": False, "corrected_status": None}
    return {}


def activity_artifact_links(html: str) -> list[str]:
    """Extract artifact paths from a served activity document.

    :param html: Activity detail HTML.
    :return: Unique artifact paths in document order.
    """
    found: list[str] = []
    for match in re_artifact_paths(html):
        if match not in found:
            found.append(match)
    return found


def highlighted_terms(html: str) -> list[str]:
    """Read highlighted search terms and restore original spelling.

    :param html: Search results HTML.
    :return: Unescaped mark contents.
    """
    marks = []
    for raw in re_highlight_marks(html):
        text = unescape(raw)
        if text not in marks:
            marks.append(text)
    return marks


def re_artifact_paths(html: str) -> list[str]:
    return re.findall(r"/artifacts/\d+/", html)


def re_highlight_marks(html: str) -> list[str]:
    return re.findall(
        r'<mark class="mm-search-highlight">(.*?)</mark>',
        html,
        flags=re.IGNORECASE | re.DOTALL,
    )


def _capture_activity_relationships() -> dict[str, Any]:
    html = _fetch_text("/playbooks/3/workflows/173/activities/739/")
    links = activity_artifact_links(html)
    api_status, payload = _fetch_json("/api/activities/739/")
    input_ids = []
    if isinstance(payload, dict):
        input_ids = [
            item.get("id")
            for item in payload.get("input_artifacts") or []
            if isinstance(item, dict)
        ]
    return {
        "activity_artifact_links": links,
        "clipboard_links": [],
        "mcp_status": api_status,
        "mcp_input_ids": input_ids,
        "copy_control_present": "data-copy-prompt-trigger" in html,
    }


def _capture_search_highlights() -> dict[str, Any]:
    highlighted: list[str] = []
    pages = {}
    for query in ("R&D", "O'Brien"):
        status, html = _fetch_text_status("/search/?q=" + query.replace("&", "%26").replace("'", "%27"))
        pages[query] = status
        highlighted.extend(highlighted_terms(html))
    return {"highlighted": highlighted, "search_status": pages}


def _fetch_text(path: str) -> str:
    return _fetch_text_status(path)[1]


def _fetch_text_status(path: str) -> tuple[int, str]:
    request = Request(
        f"https://{HOST}{path}",
        headers={"Cache-Control": "no-cache"},
    )
    try:
        with urlopen(request, timeout=12) as response:
            return int(response.status), response.read(2_000_000).decode("utf-8", "replace")
    except HTTPError as exc:
        body = exc.read(20000).decode("utf-8", "replace") if exc.fp else ""
        return int(exc.code), body
    except URLError:
        return 0, ""


def _fetch_json(path: str) -> tuple[int, Any]:
    status, body = _fetch_text_status(path)
    try:
        return status, json.loads(body) if body else {}
    except json.JSONDecodeError:
        return status, {}


def _revision_commit(revision: str, tracker: Any = None) -> str:
    tag = revision if str(revision).startswith("v") else f"v{revision}"
    try:
        result = subprocess.run(
            ["git", "rev-parse", f"{tag}^{{commit}}"],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return _github_tag_commit(tracker, tag)
    if result.returncode == 0 and result.stdout.strip():
        return result.stdout.strip()
    return _github_tag_commit(tracker, tag)


def _github_tag_commit(tracker: Any, tag: str) -> str:
    read = getattr(tracker, "_read", None)
    if not callable(read):
        return ""
    ref = read(f"{REPO_URL}/git/ref/tags/{tag}")
    obj = ref.get("object") or {}
    sha = str(obj.get("sha") or "")
    if obj.get("type") == "tag" and sha:
        peeled = read(f"{REPO_URL}/git/tags/{sha}")
        return str((peeled.get("object") or {}).get("sha") or "")
    return sha


def _github_contains(tracker: Any, required: str, serving: str) -> bool:
    read = getattr(tracker, "_read", None)
    if not callable(read):
        return False
    try:
        comparison = read(f"{REPO_URL}/compare/{required}...{serving}")
    except (HTTPError, URLError, TimeoutError, ValueError):
        return False
    return comparison.get("status") in {"ahead", "identical"}


def _journey_matches(issue: str, journey: dict[str, Any]) -> bool:
    if issue == "203":
        return (
            journey.get("duplicate_status") == 400
            and journey.get("draft_preserved") is True
            and journey.get("corrected_status") == 200
        )
    if issue == "302":
        marks = journey.get("highlighted") or []
        return "R&D" in marks and "O'Brien" in marks
    if issue == "306":
        links = journey.get("clipboard_links") or []
        ids = journey.get("mcp_input_ids")
        return bool(links) and isinstance(ids, list) and bool(ids)
    return False


def _record_waiting(table: Any, row: dict[str, Any], receipt: dict[str, Any]) -> None:
    table.update_item(
        Key={"id": row["id"]},
        ConditionExpression="tracker_node=:n AND attribute_exists(bpe09_handoff)",
        UpdateExpression="SET bpe09_handoff.serving=:r, bpe09_handoff.updated_at=:t",
        ExpressionAttributeValues={
            ":n": row["tracker_node"],
            ":r": receipt,
            ":t": datetime.now(UTC).isoformat(),
        },
    )
