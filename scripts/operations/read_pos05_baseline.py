"""Read the original normal worker's provider records without reading either credential."""

import json
import re
import sys
from datetime import datetime
from uuid import UUID

import boto3


def read_baseline(s: boto3.Session, uid: str) -> dict:
    """Verify actual CodeBuild configuration, cloud identities, grant expiry and a healthy staging decision."""
    cb = s.client("codebuild")
    uid = str(UUID(uid))
    project = "mimir-heimdall-worker"
    (build,) = cb.batch_get_builds(ids=[project + ":" + uid])["builds"]
    (installed,) = cb.batch_get_projects(names=[project])["projects"]
    if (
        build["buildStatus"] != "SUCCEEDED"
        or build["serviceRole"] != installed["serviceRole"]
    ):
        raise ValueError("Expected successful run under the installed worker role")
    if build["source"] != installed["source"]:
        raise ValueError("The preflight did not use the current installed build source")
    env = {x["name"]: x["value"] for x in build["environment"]["environmentVariables"]}
    if env["HEIMDALL_TASK"] != "staging-preflight":
        raise ValueError("Expected normal worker preflight")
    group, stream = (build["logs"][k] for k in ("groupName", "streamName"))
    if group != "/mimir/operations/heimdall-worker" or stream != uid:
        raise ValueError("Unexpected CloudWatch stream")
    params = dict(logGroupName=group, logStreamName=stream, startFromHead=True)
    matches = []
    while True:
        page = s.client("logs").get_log_events(**params)
        for event in page["events"]:
            line = event["message"].strip()
            if line.startswith(
                (
                    "GitHub actor ",
                    "GitHub installation grant expires ",
                    "AWS recovery actor ",
                    '{"event":',
                )
            ):
                matches.append(line)
        if params.get("nextToken") == page["nextForwardToken"]:
            break
        params["nextToken"] = page["nextForwardToken"]

    def field(pattern):
        (match,) = [m for line in matches if (m := re.fullmatch(pattern, line))]
        return match[1]

    revision = field(
        r"GitHub actor featurefactory-mimir-heimdall\[bot\], Mimir revision ([0-9a-f]{40})"
    )
    aws = field(
        r"AWS recovery actor arn:aws:sts::411113550285:assumed-role/MimirHeimdallQualificationRecovery/heimdall-stage-"
        + str(build["buildNumber"])
        + r" expires (\S+)"
    )
    gh = field(r"GitHub installation grant expires (\S+)")
    (decision,) = [json.loads(line) for line in matches if line.startswith("{")]
    if (
        decision["event"] != env["HEIMDALL_EVENT_ID"]
        or (decision["alarm"], decision["decision"]) != ("OK", "OBSERVE")
        or revision != env["HEIMDALL_REVISION"]
    ):
        raise ValueError(
            "Healthy normal preflight did not match the requested event and revision"
        )
    if min(map(datetime.fromisoformat, (aws, gh))) <= build["endTime"]:
        raise ValueError("Preflight grants ended before the healthy decision")
    return dict(
        build=build["arn"],
        stream=stream,
        revision=revision,
        event=decision["event"],
        version=decision["version"],
        aws_expires=aws,
        github_expires=gh,
        end=build["endTime"].isoformat(),
    )


if __name__ == "__main__":
    print(
        json.dumps(
            read_baseline(boto3.Session(region_name="us-east-1"), sys.argv[1]), indent=2
        )
    )
