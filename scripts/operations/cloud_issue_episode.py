"""Resolve original tracker wakes into one cloud investigation per actual reopen episode."""
from datetime import UTC, datetime
import re

from .github_bugs import ACTOR, CLOUD_ACTOR, REPO_ID, episode, is_bug

REPO_URL="https://api.github.com/repos/FeatureFactory-io/mimir"


def snapshot(number: int, issue: dict, events: list[dict], comments: list[dict], received: datetime) -> dict:
    """Recover episode identity and trusted progress receipts without copying user comment bodies.

    :param number: Original tracker wake issue number.
    :param issue: Independently fetched GitHub issue.
    :param events: Fully paginated timeline in provider order.
    :param comments: Fully paginated issue comments.
    :param received: Original transport receipt time.
    :return: Canonical case and provider-confirmed owner progress.
    :raises ValueError: For a cross-project issue, pull request or ambiguous receipts.
    """
    if (type(number) is not int or number<1 or issue["number"]!=number or "pull_request" in issue
            or issue["repository_url"].casefold()!=REPO_URL.casefold() or received.tzinfo is None):
        raise ValueError("Unexpected tracker wake or issue identity")
    reopens = [e for e in events if e["event"]=="reopened"]
    cycle = episode([e for e in reopens if datetime.fromisoformat(e["created_at"])<=received])
    disposition = "investigate" if is_bug(issue) else "classify"
    if cycle!=episode(reopens) or issue["state"]=="closed":
        disposition = "superseded" if cycle!=episode(reopens) else "closed"
    prefix = re.escape(f"<!-- heimdall:{REPO_ID}:{issue['node_id']}:{cycle}:")
    actions={}
    for comment in comments:
        match=re.search(prefix+r"([a-zA-Z0-9_-]+) -->$",comment["body"].rstrip())
        if match and comment["user"]["login"] in {ACTOR,CLOUD_ACTOR}:
            if match[1] in actions and actions[match[1]] != comment["id"]:
                raise ValueError("Multiple original receipts for the same owner action")
            actions[match[1]] = comment["id"]
    return dict(id=f"issue-episode:{number}:{cycle}",subject=str(number),cycle=cycle,tracker_node=issue["node_id"],
                disposition=disposition,owner_actions=actions,provider_updated=issue["updated_at"])
