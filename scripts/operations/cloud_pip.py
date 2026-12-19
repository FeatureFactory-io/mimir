"""Submit a reviewed, content-addressed Junior Edda proposal from the Mimir service identity."""
import hashlib
import json
import os
import re
from typing import Any
from urllib.request import HTTPRedirectHandler, Request, build_opener

import boto3

API = "https://mimir.featurefactory.io/api/"
ACTOR = "heimdall-cloud-operations"
BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"
Record = dict[str, Any]


class FixedOrigin(HTTPRedirectHandler):
    """Keep service credentials on the fixed application origin."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise ValueError("Mimir service API returned an unexpected redirect")


def request(path: str, token: str = "", body: Record | None = None) -> Any:
    """Call an internal fixed API route without logging credentials or request contents."""
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = "Token " + token
    data = json.dumps(body).encode() if body is not None else None
    with build_opener(FixedOrigin).open(Request(API + path, headers=headers, data=data), timeout=25) as reply:
        return json.load(reply)


def ensure_release(release: Record, version: str) -> None:
    """Reject a proposal prepared against a different released playbook.

    :param release: Current provider release.
    :param version: Reviewed source version.
    :raises ValueError: If the release changed.
    """
    if release.get("id") != 3 or release.get("status") != "released" or str(release.get("version")) != version:
        raise ValueError("Release differs from the proposal's reviewed base")


def pending_changes(existing: list[Record], wanted: list[Record]) -> list[Record]:
    """Reconcile the provider's ordered rows before extending a draft.

    :param existing: Actual persisted change rows.
    :param wanted: Exact reviewed proposal.
    :return: Unapplied suffix.
    :raises ValueError: If any recorded change is absent from or differs from the proposal.
    """
    if len(existing) > len(wanted) or any(any(row.get(k) != v for k, v in change.items())
                                         for row, change in zip(existing, wanted)):
        raise ValueError("Persisted PIP changes differ from the reviewed proposal")
    return wanted[len(existing):]


def _proposal(digest: str) -> Record:
    if not re.fullmatch("[a-f0-9]{64}", digest):
        raise ValueError("Expected the proposal SHA-256")
    raw = boto3.client("s3").get_object(Bucket=BUCKET, Key=f"improvements/requests/{digest}.json")["Body"].read()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("Proposal object digest differs")
    proposal = json.loads(raw)
    if not proposal.get("title") or not proposal.get("summary") or not proposal.get("changes"):
        raise ValueError("Expected title, evidence summary and typed changes")
    return proposal


def _submit(token: str, doc: Record) -> Record:
    release = request("playbooks/3/", token)
    ensure_release(release, doc["version"])
    for base in doc["activity_sources"]:
        activity = request(f"activities/{int(base['id'])}/", token)
        if hashlib.sha256(activity["guidance"].encode()).hexdigest() != base["sha256"]:
            raise ValueError("Released activity differs from its source receipt")
    matches = [p for p in request("pips/?scope=mine&playbook_id=3", token) if p["title"] == doc["title"]]
    if len(matches) > 1:
        raise ValueError("Multiple existing proposals require reconciliation")
    if matches:
        pip = request(f"pips/{int(matches[0]['id'])}/", token)
    else:
        pip = request("pips/", token, {"playbook_id": 3, "title": doc["title"], "summary": doc["summary"]})
    if pip["submitted_by_username"] != ACTOR or pip["summary"] != doc["summary"]:
        raise ValueError("Original proposal has a different author or evidence")
    base_path = f"pips/{int(pip['id'])}/"
    missing = pending_changes(pip["changes"], doc["changes"])
    if pip["status"] != "draft":
        if missing:
            raise ValueError("Existing submitted proposal is incomplete")
        return pip
    for change in missing:
        request(base_path + "changes/", token, change)
    if pending_changes(request(base_path, token)["changes"], doc["changes"]):
        raise ValueError("Incomplete proposal before review")
    return request(base_path + "submit/", token, {})


def handler(event: Record, context: Any) -> Record:
    """Use the managed nonstaff login for release inventory or a verified PIP submission.

    :param event: Operation and, for submission, immutable request digest.
    :param context: Lambda context.
    :return: Nonsecret release or review receipt.
    :raises ValueError: If authority, proposal inputs or release differ.
    """
    mode = event.get("operation")
    if mode not in {"inventory", "submit"}:
        raise ValueError("Unknown Mimir service operation")
    login = json.loads(boto3.client("secretsmanager").get_secret_value(SecretId=os.environ["LOGIN"])["SecretString"])
    if login["username"] != ACTOR:
        raise ValueError("Unexpected Mimir service login")
    token = request("auth/token/", body=login)["token"]
    if mode == "inventory":
        release = request("playbooks/3/", token)
        result = {"actor": ACTOR, "playbook": release["id"], "version": release["version"],
                  "owned_proposals": len(request("pips/?scope=mine&playbook_id=3", token))}
    else:
        pip = _submit(token, _proposal(event["digest"]))
        result = {key: pip[key] for key in ("id", "submitted_by_username", "status", "changes_count")}
    print(json.dumps(result), flush=True)
    return result
