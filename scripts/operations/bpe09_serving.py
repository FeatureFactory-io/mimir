"""Verify original bug journeys on the serving revision before issue closure."""

from __future__ import annotations

import json
import subprocess
from datetime import UTC, datetime
from typing import Any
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
    receipt = verify_serving_journey(str(row.get("subject", "")), health, {})
    receipt["serving_contains_fix"] = contains
    receipt["required_commit"] = required
    receipt["close_allowed"] = close_allowed(receipt)
    _record_waiting(table, row, receipt)
    return receipt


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
    comparison = read(f"{REPO_URL}/compare/{required}...{serving}")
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
