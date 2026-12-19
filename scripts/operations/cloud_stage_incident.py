"""Dispatch the qualified private staging recovery under Heimdall's cloud identities."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
from pathlib import Path
from uuid import UUID

import boto3

ACCOUNT = "411113550285"
REGION = "us-east-1"
ENVIRONMENT = "e-nqpq6zmmpb"
INSTANCE = "i-06d1513b2028ffa48"
DISTRIBUTION = "E327XORZJUU2N2"
ROLE = f"arn:aws:iam::{ACCOUNT}:role/MimirHeimdallQualificationRecovery"
ALARM = "mimir-qualification-healthy-hosts"
DOCUMENT = "MimirRecoverQualificationWeb"
DOCUMENT_HASH = "07faa765e4f99ae590c87eaeb1f1e38804fad8a076d104c0298ca18fcaae817b"
SOURCE = {"S3Bucket": "elasticbeanstalk-us-east-1-411113550285",
          "S3Key": "qualification/qual-5669da69-58884eff.zip"}


def admit_target(stage: dict, distribution: dict, slots: list[dict], instances: list[dict]) -> str:
    """Resolve the serving route and admit the explicitly bound private instance.

    :param stage: Actual EB environment record.
    :param distribution: Current production CloudFront configuration.
    :param slots: Current application environments from the hosting control plane.
    :param instances: Current EB private environment instances.
    :return: Physical environment that serves the public route.
    :raises ValueError: If the release, serving route, instance or environment differs.

    Example: admit_target(stage, distribution, slots, instances) returns 'mimir-prod'.
    """
    required = {"EnvironmentId": ENVIRONMENT, "EnvironmentName": "mimir-stage-qual",
                "ApplicationName": "mimir-qualification", "Status": "Ready"}
    if any(stage.get(k) != v for k, v in required.items()) or instances != [{"Id": INSTANCE}]:
        raise ValueError("Private staging target or instance drifted")
    if not re.fullmatch(r"qual-(?:5669da69-58884eff|ci-[1-9][0-9]*)", stage["VersionLabel"]):
        raise ValueError("Unqualified stage version label")
    target = distribution["DefaultCacheBehavior"]["TargetOriginId"]
    origins = [o["DomainName"] for o in distribution["Origins"]["Items"] if o["Id"] == target]
    serving = [s["EnvironmentName"] for s in slots if s["CNAME"] in origins and
               s["ApplicationName"] == "mimir" and s["EnvironmentName"] in {"mimir-prod", "mimir-idle"}]
    if len(origins) != 1 or len(serving) != 1 or stage["CNAME"] in origins:
        raise ValueError("Serving and isolated staging roles could not be resolved")
    return serving[0]


def _session() -> boto3.Session:
    sts = boto3.client("sts", region_name=REGION)
    result = sts.assume_role(RoleArn=ROLE, RoleSessionName="heimdall-stage-" + os.environ["CODEBUILD_BUILD_NUMBER"],
                             DurationSeconds=900)
    credentials = result["Credentials"]
    session = boto3.Session(region_name=REGION, aws_access_key_id=credentials["AccessKeyId"],
                            aws_secret_access_key=credentials["SecretAccessKey"],
                            aws_session_token=credentials["SessionToken"])
    actor = session.client("sts").get_caller_identity()["Arn"]
    if not actor.startswith(f"arn:aws:sts::{ACCOUNT}:assumed-role/MimirHeimdallQualificationRecovery/"):
        raise RuntimeError("Unexpected effective staging recovery principal")
    print("AWS recovery actor", actor, "expires", credentials["Expiration"].isoformat(), flush=True)
    return session


def _live_binding(session: boto3.Session) -> tuple[str, str]:
    eb = session.client("elasticbeanstalk")
    stage, = eb.describe_environments(EnvironmentIds=[ENVIRONMENT])["Environments"]
    resources = eb.describe_environment_resources(EnvironmentId=ENVIRONMENT)["EnvironmentResources"]
    config = session.client("cloudfront").get_distribution_config(Id=DISTRIBUTION)["DistributionConfig"]
    slots = eb.describe_environments(ApplicationName="mimir")["Environments"]
    serving = admit_target(stage, config, slots, resources["Instances"])
    version, = eb.describe_application_versions(ApplicationName="mimir-qualification",
                                                VersionLabels=[stage["VersionLabel"]])["ApplicationVersions"]
    if version["SourceBundle"] != SOURCE:
        raise ValueError("Stage source bundle differs from the accepted release")
    alarm, = session.client("cloudwatch").describe_alarms(AlarmNames=[ALARM])["MetricAlarms"]
    dimensions = {d["Name"]: d["Value"] for d in alarm["Dimensions"]}
    if (alarm["Namespace"] != "AWS/ApplicationELB" or alarm["MetricName"] != "HealthyHostCount"
        or dimensions != {"LoadBalancer": "app/awseb--AWSEB-A6SGZVBUstsN/73cabc93b64af204",
                          "TargetGroup": "targetgroup/awseb-AWSEB-4UELCB9QSHT8/0a56c265b4f31f5e"}):
        raise ValueError("Stage alarm dimensions differ from the qualified target")
    print("Serving slot", serving, "isolated target", ENVIRONMENT, flush=True)
    return stage["VersionLabel"], alarm["StateValue"]


def _disposition(state: str, label: str) -> str:
    prompt = (f"Act as Heimdall for private Mimir staging. Read your roster entry in AGENTS.md and "
              f"the recovery binding in docs/operations/isolated-qualification.md. The control plane "
              f"verified the serving route, stage instance and release {label}. The stage health alarm "
              f"is {state}. Choose RECOVER if the bound service requires the fixed recovery document, "
              "OBSERVE if healthy, or ESCALATE for insufficient evidence. Output only your choice.")
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "decision.txt"
        subprocess.run(["codex", "exec", "--ephemeral", "--sandbox", "read-only",
                        "-c", 'model_provider="amazon-bedrock-runtime"', "-m", "us.openai.gpt-6.2-sol",
                        "-o", str(output), prompt], check=True, timeout=180)
        return output.read_text().strip()


def _recover(session: boto3.Session, event: str) -> None:
    ssm = session.client("ssm")
    command = ssm.send_command(InstanceIds=[INSTANCE], DocumentName=DOCUMENT, DocumentVersion="1",
                               DocumentHash=DOCUMENT_HASH, DocumentHashType="Sha256",
                               Comment=f"Heimdall cloud alarm {event}")["Command"]["CommandId"]
    print("Stage recovery receipt", command, flush=True)
    ssm.get_waiter("command_executed").wait(CommandId=command, InstanceId=INSTANCE,
                                            WaiterConfig={"Delay": 5, "MaxAttempts": 55})
    result = ssm.get_command_invocation(CommandId=command, InstanceId=INSTANCE)
    if "private staged sign-in and dashboard passed" not in result["StandardOutputContent"].splitlines():
        raise RuntimeError("Authenticated journey receipt is missing")
    print(result["StandardOutputContent"].strip(), flush=True)


def respond() -> None:
    """Reconcile the current binding and allow a fixed action only for a live alarm.

    :return: None after observation or verified recovery.
    :raises ValueError: If the event origin, target or provider identity differs.
    :raises RuntimeError: If the evidence or model decision cannot authorize the action.

    Example: dispatch with HEIMDALL_EVENT_ID set to the actual EventBridge event UUID.
    """
    event = str(UUID(os.environ["HEIMDALL_EVENT_ID"]))
    mode = os.environ["HEIMDALL_TASK"]
    if mode not in {"staging-preflight", "staging-health"}:
        raise ValueError("Unknown incident route")
    session = _session()
    label, state = _live_binding(session)
    if mode == "staging-health" and os.environ["HEIMDALL_SIGNAL"] != state:
        print("Superseded alarm transition", event, "current state", state, flush=True)
        return
    decision = _disposition(state, label)
    print(json.dumps({"event": event, "version": label, "alarm": state, "decision": decision}), flush=True)
    if state == "OK" and decision == "OBSERVE":
        return
    if mode != "staging-health" or state != "ALARM" or decision != "RECOVER":
        raise RuntimeError("Evidence requires escalation")
    if _live_binding(session) != (label, state):
        raise RuntimeError("Incident binding changed before action")
    _recover(session, event)


if __name__ == "__main__":
    respond()
