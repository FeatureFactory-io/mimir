"""Bind the OAN handoff to one durable engineering execution and return its provider status."""

from datetime import UTC, datetime
from hashlib import sha256
import re
import os
import json
from typing import Any

from .github_bugs import CLOUD_ACTOR

MACHINE = "arn:aws:states:us-east-1:411113550285:stateMachine:MimirBpe09Dispatch"
BUCKET = "mimir-heimdall-operations-411113550285-us-east-1"


def note(tracker: Any, row: dict, phase: str, message: str) -> int:
    """Publish one authentic receipt on the original thread across retries."""
    number = int(row["subject"])
    marker = f"<!-- {row['id']}:bpe09-{phase} -->"
    receipts = [
        c["id"]
        for c in tracker.pages(f"issues/{number}/comments")
        if c["user"]["login"] == CLOUD_ACTOR and c["body"].rstrip().endswith(marker)
    ]
    (receipt,) = receipts or [tracker.comment(number, message + "\n\n" + marker)]
    return receipt


def reconcile(aws: Any, table: Any, tracker: Any, row: dict) -> None:
    """Dispatch once and recover the authoritative child build identity on later ticks."""
    handoff = row.get("bpe09_handoff", {})
    if handoff.get("state") == "blocked":
        reconcile_discovery(aws, table, row, handoff)
        return
    if handoff.get("state") == "awaiting-integration-review":
        reconcile_review(aws, table, tracker, row, handoff)
        return
    if handoff.get("state") == "deferred-proof-case-replaced":
        resume_deferred(table, tracker, row)
        return
    if handoff.get("state") in {
        "prior-evidence-review",
        "awaiting-serving-verification",
    }:
        reconcile_serving(aws, table, tracker, row)
        return
    if not row.get("bpe09_comment") or handoff.get("state") not in {
        "awaiting-receiver",
        "engineering",
    }:
        return
    if row.get("integration_receipt") or row.get("engineering_qualification"):
        msg = "Prior engineering evidence exists. Heimdall is reconciling the integrated revision and serving journey."
        set_state(table, row, "prior-evidence-review", note(tracker, row, "prior", msg))
        return
    generation = handoff.get("retry_revision", "")
    if generation and not re.fullmatch(r"[0-9a-f]{40}", generation):
        raise ValueError("Invalid commissioned retry revision")
    identity = row["id"] + ("/" + generation if generation else "")
    token = sha256(identity.encode()).hexdigest()
    states = aws.client("stepfunctions")
    data = json.dumps(dict(episode=row["id"], token=token), sort_keys=True)
    try:
        states.start_execution(stateMachineArn=MACHINE, name=token, input=data)
    except states.exceptions.ExecutionAlreadyExists:
        pass
    job = states.describe_execution(
        executionArn=MACHINE.replace(":stateMachine:", ":execution:") + ":" + token
    )
    if job["input"] != data:
        raise ValueError("BPE-09 assignment identity changed")
    if job["status"] == "RUNNING":
        return
    if job["status"] != "SUCCEEDED":
        set_state(
            table,
            row,
            "blocked",
            note(
                tracker,
                row,
                "blocked",
                "Engineering dispatch failed. Heimdall retains custody.",
            ),
        )
        return
    build = json.loads(job["output"])["build"]
    (b,) = aws.client("codebuild").batch_get_builds(ids=[build])["builds"]
    if b["projectName"] != "mimir-bpe09-receiver" or not any(
        e["name"] == "HEIMDALL_CASE" and e["value"] == row["id"]
        for e in b["environment"]["environmentVariables"]
    ):
        raise ValueError("Receiver does not match this issue episode")
    if handoff["state"] == "awaiting-receiver":
        msg = f"Dr. Dobbs v2 accepted BPE-09 in CodeBuild task `{build}` at {b['startTime'].isoformat()}."
        set_state(
            table,
            row,
            "engineering",
            note(tracker, row, "accepted-" + build.split(":")[-1], msg),
            build,
        )
    if b["buildComplete"]:
        returned(aws, table, tracker, row, b)


def set_state(table: Any, row: dict, state: str, receipt: int, build: str = "") -> None:
    """Record the receiver and actual tracker receipt while the original case retains custody."""
    values = {
        ":s": state,
        ":r": receipt,
        ":t": datetime.now(UTC).isoformat(),
        ":n": row["tracker_node"],
    }
    expr = (
        "SET bpe09_handoff.#s=:s,bpe09_handoff.receipt=:r,bpe09_handoff.updated_at=:t"
    )
    if build:
        expr += ", bpe09_handoff.build_id=:b"
        values[":b"] = build
    table.update_item(
        Key={"id": row["id"]},
        ConditionExpression="tracker_node=:n AND attribute_exists(bpe09_handoff)",
        UpdateExpression=expr,
        ExpressionAttributeNames={"#s": "state"},
        ExpressionAttributeValues=values,
    )


def returned(aws: Any, table: Any, tracker: Any, row: dict, build: dict) -> None:
    """Report failed gates or return the successful build for integration and serving verification."""
    state = "blocked"
    msg = f"CodeBuild `{build['id']}` ended **{build['buildStatus']}**."
    key = f"engineering/bpe09/{row['id']}/{build['id'].split(':')[-1]}/result.json"
    s3 = aws.client("s3")
    try:
        obj = s3.get_object(Bucket=BUCKET, Key=key)
    except s3.exceptions.NoSuchKey:
        msg += " No engineering evidence was returned. Heimdall retains this issue."
    else:
        record = json.loads(obj["Body"].read())
        if record["case"] != row["id"] or record["build"] != build["id"]:
            raise ValueError("Received a different engineering case")
        state = record["state"] if build["buildStatus"] == "SUCCEEDED" else "blocked"
        msg += f" Red: {record.get('red','unverified')}. Green: {record.get('green','unverified')}. "
        msg += f"Full regression exit: {record.get('full_exit','unverified')}. E2E exit: {record.get('e2e_exit','unverified')}. "
        if record.get("preexisting_failures"):
            msg += "Independent clean-base and candidate checks both failed: " + ", ".join(record["preexisting_failures"]) + ". Release remains blocked. "
        msg += f"Disposition: {state}. Evidence version `{obj['VersionId']}`."
    set_state(
        table,
        row,
        state,
        note(tracker, row, "result-" + build["id"].split(":")[-1], msg),
        build["id"],
    )

def resume_deferred(table: Any, tracker: Any, row: dict) -> None:
    """Return a parked drill-replaced assignment to the original BPE-09 receiver."""
    if not row.get("bpe09_comment"):
        return
    msg = (
        "Heimdall restored ordinary custody for this original episode. "
        "The BPE-09 assignment remains on this issue."
    )
    set_state(table, row, "awaiting-receiver", note(tracker, row, "resume-deferred", msg))


def reconcile_serving(aws: Any, table: Any, tracker: Any, row: dict) -> None:
    """Reconcile a merged or previously qualified fix against the serving journey."""
    from .bpe09_serving import observe_serving, reconcile_row

    reconcile_row(table, tracker, row, observe_serving())


def reconcile_discovery(aws: Any, table: Any, row: dict, handoff: dict) -> None:
    """Retry a qualified discovery failure once per newly commissioned controller revision."""
    revision = os.environ.get("RECEIVER_REVISION", "")
    build = handoff.get("build_id", "")
    if not re.fullmatch(r"[0-9a-f]{40}", revision) or handoff.get("retry_revision") == revision:
        return
    if not re.fullmatch(r"mimir-bpe09-receiver:[a-f0-9-]{36}", build):
        return
    key = f"engineering/bpe09/{row['id']}/{build.split(':')[-1]}/result.json"
    record = json.loads(aws.client("s3").get_object(Bucket=BUCKET, Key=key)["Body"].read())
    if (record.get("case"), record.get("build")) != (row["id"], build):
        return
    qualification = record.get("failure") == "Regression or E2E gate is open" and bool(record.get("green"))
    repaired_baseline = bool(record.get("preexisting_failures")) and record.get("qualified_from") == handoff.get("qualification_build")
    if not qualification and not repaired_baseline and record.get("failure") not in {"Invalid source requests", "Implementation did not satisfy the frozen regressions: Edit did not match the selected source and activity phase"}:
        return
    table.update_item(Key={"id": row["id"]},
        ConditionExpression="bpe09_handoff.#s=:blocked AND bpe09_handoff.build_id=:b",
        UpdateExpression="SET bpe09_handoff.#s=:pending,bpe09_handoff.retry_revision=:r" + (",bpe09_handoff.qualification_build=:b" if qualification else ""),
        ExpressionAttributeNames={"#s":"state"},
        ExpressionAttributeValues={":blocked":"blocked",":pending":"awaiting-receiver",":b":build,":r":revision})


def reconcile_review(aws: Any, table: Any, tracker: Any, row: dict, handoff: dict) -> None:
    """Start one trusted review for a completed engineering build and retain failed reviews."""
    machine=MACHINE.replace("MimirBpe09Dispatch","MimirBpe09Integration")
    token=sha256((row["id"]+"/"+handoff["build_id"]).encode()).hexdigest()
    service=aws.client("stepfunctions")
    data=json.dumps(dict(episode=row["id"],token=token),sort_keys=True)
    try:
        service.start_execution(stateMachineArn=machine,name=token,input=data)
    except service.exceptions.ExecutionAlreadyExists:
        pass
    run=service.describe_execution(executionArn=machine.replace(":stateMachine:",":execution:")+":"+token)
    if run["status"]=="RUNNING":
        return
    status=run["status"]
    if status=="SUCCEEDED":
        job=json.loads(run["output"])["build"]
        build,=aws.client("codebuild").batch_get_builds(ids=[job])["builds"]
        if not build["buildComplete"] or build["buildStatus"]=="SUCCEEDED":
            return
        status=job+" "+build["buildStatus"]
    receipt=note(tracker,row,"review-blocked-"+token,"Independent integration review blocked: "+status)
    set_state(table,row,"integration-blocked",receipt)
