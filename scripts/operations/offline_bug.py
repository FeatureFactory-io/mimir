"""File an approved real defect after laptop silence and certify its independently integrated repair."""

from datetime import UTC, datetime
import hashlib
import json
import re

from .drill_admission import BUCKET, active_trial, claim, read_record
from .cloud_issue_episode import REPO_URL
from .github_bugs import CLOUD_ACTOR


def qualifies(result: dict, number: int, version: str) -> None:
    """Require the original candidate, failed baseline and successful post-merge checks."""
    if (
        result.get("case") != f"issue-episode:{number}:opened"
        or result.get("state") != "merged-and-tested"
        or not result.get("red", {}).get("mismatched")
        or result.get("candidate") != version
        or result["green"] != result["integrated"]
        or result["green"]["mismatched"]
        or min(result["green"]["examples"], result["green"]["existing_tests"]) < 1
        or result["review"]["approved"] is not True
        or not re.fullmatch("[0-9a-f]{40}", result["merged"])
    ):
        raise ValueError("Incomplete original defect verification")


def filed_issue(tracker, store, arm: dict, pulse: str, base: str) -> dict | None:
    """Publish the exact authorized report once, reconciling uncertain writes with native issue identity."""
    report, _ = read_record(store, base + "report.json")
    if (
        hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
        != arm["bug_report_digest"]
    ):
        raise ValueError("Approval digest differs from the bug report")
    marker = f"<!-- mimir-offline-bug:{arm['trial']} -->"
    found = [
        i
        for i in tracker.pages("issues", state="all", since=arm["armed"])
        if "pull_request" not in i
        and i["user"]["login"] == CLOUD_ACTOR
        and (i["body"] or "").endswith(marker)
    ]
    if len(found) > 1:
        raise ValueError("Duplicate reports in trial")
    if found:
        (issue,) = found
    elif claim(store, base + "filing.json", dict(trial=arm["trial"], pulse=pulse)):
        issue = tracker._read(
            REPO_URL + "/issues",
            json.dumps(
                dict(
                    title=report["title"],
                    body=report["body"] + "\n\n" + marker,
                    labels=["bug"],
                )
            ).encode(),
        )
    else:
        return None
    if (
        issue["user"]["login"] != CLOUD_ACTOR
        or issue["repository_url"].casefold() != REPO_URL.casefold()
    ):
        raise ValueError("Unexpected issue owner")
    claim(
        store,
        base + "original.json",
        dict(
            number=issue["number"], node=issue["node_id"], created=issue["created_at"]
        ),
    )
    return issue


def verify_builds(aws, row: dict, created: datetime, now: datetime) -> list[dict]:
    """Bind successful installed CodeBuild executions to the automatic issue collector."""
    records = []
    cb = aws.client("codebuild")
    for field in ("engineering_dispatch", "verification_dispatch"):
        (build,) = cb.batch_get_builds(ids=[row[field]["build"]])["builds"]
        if build["buildStatus"] == "IN_PROGRESS":
            return []
        (installed,) = cb.batch_get_projects(names=[build["projectName"]])["projects"]
        env = {
            v["name"]: v["value"] for v in build["environment"]["environmentVariables"]
        }
        if (
            build["buildStatus"] != "SUCCEEDED"
            or build["source"] != installed["source"]
            or build["serviceRole"] != installed["serviceRole"]
            or not build["initiator"].endswith("/mimir-heimdall-issue-custody")
            or env.get("HEIMDALL_CASE") != row["id"]
            or not created <= build["startTime"] < build["endTime"] <= now
        ):
            raise ValueError(
                "Original case was not completed by the automatic engineering route"
            )
        records.append(
            dict(
                build=build["id"],
                initiator=build["initiator"],
                start=build["startTime"].isoformat(),
                end=build["endTime"].isoformat(),
            )
        )
    return records


def check_trial(aws, tracker, table, now: datetime) -> str:
    """Preserve separate original filing, engineering, merge and provider evidence in the same offline trial."""
    store = aws.client("s3")
    arm, _ = read_record(store, "drills/active.json")
    if not arm.get("active") or not arm.get("bug_report_digest"):
        return "inactive"
    admitted = active_trial(store, now)
    if not admitted:
        return "waiting-for-disconnect-and-grants"
    arm, pulse = admitted
    base = f"drills/{arm['trial']}/bug/"
    issue = filed_issue(tracker, store, arm, pulse, base)
    if not issue:
        return "awaiting-native-issue"
    n = issue["number"]
    created = datetime.fromisoformat(issue["created_at"])
    if created <= max(
        datetime.fromisoformat(arm[k]) for k in ("aws_expires", "github_expires")
    ):
        raise ValueError("Original bug predates grant turnover")
    row = table.get_item(
        Key={"id": f"issue-episode:{n}:opened"}, ConsistentRead=True
    ).get("Item", {})
    ref = row.get("integration_receipt", {})
    if ref.get("state") != "merged-and-tested":
        return "awaiting-verified-merge"
    if row["tracker_node"] != issue["node_id"]:
        raise ValueError("Original tracker node changed")
    evidence = json.load(
        store.get_object(Bucket=BUCKET, Key=ref["key"], VersionId=ref["version"])[
            "Body"
        ]
    )
    if (
        evidence.get("build") != row["verification_dispatch"]["build"]
        or ref["build"] != evidence["build"]
        or row["cloud_investigation"]["build"] != row["engineering_dispatch"]["build"]
    ):
        raise ValueError(
            "Candidate or verification receipt belongs to a different build"
        )
    qualifies(evidence, n, row["cloud_investigation"]["version"])
    builds = verify_builds(aws, row, created, now)
    if not builds:
        return "awaiting-final-build-status"
    pr = tracker._read(f"{REPO_URL}/pulls/{int(evidence['pull'])}")
    if (
        not pr["merged"]
        or pr["merge_commit_sha"] != evidence["merged"]
        or pr["head"]["sha"] != evidence["head"]
        or pr["user"]["login"] != CLOUD_ACTOR
        or pr["merged_by"]["login"] != CLOUD_ACTOR
    ):
        raise ValueError("GitHub does not confirm the cloud-integrated repair")
    if active_trial(store, datetime.now(UTC)) != admitted:
        return "witness-changed"
    claim(
        store,
        base + "verified.json",
        dict(
            trial=arm["trial"],
            pulse=pulse,
            issue=n,
            created=issue["created_at"],
            case=row["id"],
            first_wake=row["first_wake"],
            builds=builds,
            pull=pr["number"],
            merged=pr["merge_commit_sha"],
            merged_at=pr["merged_at"],
            red=evidence["red"],
            green=evidence["green"],
            integrated=evidence["integrated"],
            verification_version=ref["version"],
            candidate_version=row["cloud_investigation"]["version"],
        ),
    )
    return "verified"
