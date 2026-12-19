"""Verify the provider's live pool restrictions and private delivery worker."""
from __future__ import annotations

import json
import os
import subprocess
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode
from urllib.request import Request, urlopen

REPOSITORY = "FeatureFactory-io/mimir"
POOL = "mimir-cutover"
API = "https://api.github.com"
GROUP_PATH = "/orgs/FeatureFactory-io/actions/runner-groups/3"
WORKFLOWS = frozenset({
    REPOSITORY + "/.github/workflows/build-and-deploy.yml@refs/tags/mimir-cutover-5669da69",
    REPOSITORY + "/.github/workflows/promote.yml@refs/tags/mimir-cutover-5669da69",
    REPOSITORY + "/.github/workflows/qualify-staging.yml@refs/tags/mimir-cutover-qual-2",
})
BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"
KEY = "provider/runner-groups/3/current.json"
Record = dict[str, Any]


def read_pool(group: Record, repositories: Record, workers: Record) -> Record | None:
    """Validate the isolation boundary before returning actual member state.

    :param group: GitHub organization runner group 3.
    :param repositories: Repository page including the provider's total count.
    :param workers: Group member page including the provider's total count.
    :return: The approved worker's provider ID, status and busy flag, or None when absent.
    :raises ValueError: If the provider reports drift or incomplete membership.

    Example: read_pool(group, repositories, workers)
    """
    expected = {"id": 3, "name": POOL, "visibility": "selected", "default": False,
                "inherited": False, "restricted_to_workflows": True, "allows_public_repositories": True}
    if any(group.get(key) != value for key, value in expected.items()) or set(group["selected_workflows"]) != WORKFLOWS:
        raise ValueError("GitHub pool or protected workflow restrictions changed")
    repos = repositories.get("repositories", [])
    if (repositories.get("total_count") != 1 or len(repos) != 1 or
            (repos[0].get("id"), repos[0].get("full_name")) != (1067951860, REPOSITORY)):
        raise ValueError("Pool access differs from the single approved repository")
    members = workers["runners"]
    if workers.get("total_count") != len(members) or len(members) > 1:
        raise ValueError("Private pool has unexpected membership")
    if not members:
        return None
    runner, = members
    if (runner.get("os", "").lower() != "linux" or runner.get("name") != "mimir-cutover-private" or
            POOL not in {label["name"] for label in runner["labels"]} or runner.get("status") not in {"online", "offline"}
            or type(runner.get("busy")) is not bool or type(runner.get("id")) is not int or runner["id"] <= 0):
        raise ValueError("Unexpected private worker identity or state")
    return {key: runner[key] for key in ("id", "status", "busy")}


def _fetch(url: str, token: str, body: Record | None = None) -> Record:
    """Fetch provider JSON within this job without emitting authorization data."""
    headers = {"Authorization": "Bearer " + token, "Accept": "application/json", "Content-Type": "application/json"}
    payload = None if body is None else json.dumps(body).encode()
    with urlopen(Request(url, headers=headers, data=payload), timeout=20) as response:
        return json.load(response)


def _read_grant() -> str:
    """Exchange the pinned job's OIDC identity for a read-only installation grant."""
    audience = urlencode({"audience": "https://github.com/login/oauth"})
    request_url = os.environ["ACTIONS_ID_TOKEN_REQUEST_URL"]
    separator = "&" if "?" in request_url else "?"
    identity = _fetch(request_url + separator + audience, os.environ["ACTIONS_ID_TOKEN_REQUEST_TOKEN"])["value"]
    endpoint = API + "/app/installations/194952686/access_tokens?client_id=Iv23li53OB6i3EREQ9Sd"
    receipt = _fetch(endpoint, identity, {"repository_ids": [1067951860],
                      "permissions": {"organization_self_hosted_runners": "read"}})
    permissions = receipt["permissions"]
    if (permissions.get("organization_self_hosted_runners") != "read" or
            any(value != "read" for value in permissions.values())):
        raise ValueError("Unexpected permissions for pool inventory")
    return receipt["token"]


def publish_inventory() -> None:
    """Write one validated live inventory receipt from the protected workflow.

    :return: None after S3 accepts the versioned receipt.
    :raises ValueError: If GitHub reports a different isolation boundary or grant.
    :raises subprocess.CalledProcessError: If the receipt cannot be persisted.

    Example: python3 -m scripts.operations.private_pool
    """
    token = _read_grant()
    root = API + GROUP_PATH
    group = _fetch(root, token)
    repositories = _fetch(root + "/repositories?per_page=100", token)
    members = _fetch(root + "/runners?per_page=100", token)
    runner = read_pool(group, repositories, members)
    receipt = {"group": 3, "repository": 1067951860, "workflows": sorted(WORKFLOWS), "runner": runner,
               "observed": datetime.now(UTC).isoformat(), "issuer_run": int(os.environ["GITHUB_RUN_ID"])}
    subprocess.run(["aws", "s3", "cp", "-", f"s3://{BUCKET}/{KEY}", "--only-show-errors"],
                   check=True, input=json.dumps(receipt).encode(), timeout=30)
    print(json.dumps(receipt), flush=True)


if __name__ == "__main__":
    publish_inventory()
