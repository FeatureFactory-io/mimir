"""Dispatch the qualified private staging recovery under Heimdall's cloud identities."""

from __future__ import annotations

import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime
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

RECOVERY_RESOURCES = (f"arn:aws:ssm:{REGION}:{ACCOUNT}:document/{DOCUMENT}",
                      f"arn:aws:ec2:{REGION}:{ACCOUNT}:instance/{INSTANCE}")
OUTSIDE_RESOURCES = (f"arn:aws:ssm:{REGION}::document/AWS-RunShellScript",
                     f"arn:aws:ec2:{REGION}:{ACCOUNT}:instance/i-00000000000000000")
EXECUTION_PREFIX = f"arn:aws:states:{REGION}:{ACCOUNT}:execution:MimirHeimdallStageIncident:"
BRIEFING_PATHS = (".edda/agents/Heimdall.md", ".edda/Prepare_for_Operations/Prepare_for_Operations-05-Run_a_test_incident_and_hand_over.md",
                  ".edda/Operate_the_Application/Operate_the_Application-02-Respond_to_an_incident.md", "docs/operations/isolated-qualification.md",
                  "docs/operations/private-stage-contract.md")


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


def receipt_id(log: str) -> str:
    """Read the unique SSM invocation printed by the protected staging job.

    :param log: GitHub-served job output, including the private command receipt.
    :return: Validated UUID for the bound instance.
    :raises ValueError: If the receipt is missing, repeated or malformed.
    """
    matches = re.findall(r"Private stage SSM receipt ([a-f0-9-]{36}) for " + INSTANCE + r"$",
                         log.replace("\r", ""), flags=re.MULTILINE)
    if len(matches) != 1:
        raise ValueError("Expected one protected staging journey receipt")
    return str(UUID(matches[0]))


def job_receipt(job_id: int) -> str:
    """Capture the GitHub job log into a pipe and return its private SSM receipt.

    :param job_id: Numeric ID from the verified staging run.
    :return: Validated command UUID.
    :raises ValueError: If the job or its receipt is invalid.
    :raises subprocess.SubprocessError: If GitHub fails or times out.

    Example: job_receipt(155877419155)
    """
    if type(job_id) is not int or job_id <= 0:
        raise ValueError("Expected a positive GitHub job ID")
    path = f"repos/FeatureFactory-io/mimir/actions/jobs/{job_id}/logs"
    # Runner logs contain color codes. Keep the entire log off the terminal.
    log = subprocess.check_output(["gh", "api", "--allow-escape-sequences", path],
                                  text=True, timeout=90)
    return receipt_id(log)


def _release_receipt(session: boto3.Session, label: str) -> str:
    """Cross-check provider job evidence against the actual SSM invocation."""
    if not re.fullmatch(r"qual-ci-[1-9][0-9]*", label):
        raise ValueError("Private staging has no protected CI receipt")
    run_id = label.removeprefix("qual-ci-")
    base = "repos/FeatureFactory-io/mimir/actions"
    run = json.loads(subprocess.check_output(["gh", "api", f"{base}/runs/{run_id}"]))
    if (run["repository"]["id"] != 1067951860 or run["path"] != ".github/workflows/qualify-staging.yml"
        or run["head_branch"] != "mimir-cutover-qual-2" or run["conclusion"] != "success"
        or run["head_sha"] != "e599536c2dfc03b4c3b01fe1b2c39d51fccb821a"):
        raise ValueError("Release has no successful run at the approved protected workflow revision")
    job, = json.loads(subprocess.check_output(["gh", "api", f"{base}/runs/{run_id}/jobs"]))["jobs"]
    if job["name"] != "deploy" or job["runner_group_id"] != 3 or job["conclusion"] != "success":
        raise ValueError("Wrong delivery job or runner pool")
    command = job_receipt(job["id"])
    result = session.client("ssm").get_command_invocation(CommandId=command, InstanceId=INSTANCE)
    from .stage_web_recovery import EXPECTED_IMAGE, EXPECTED_DATABASE, EXPECTED_REVISION
    lines = result["StandardOutputContent"].splitlines()
    if (result["DocumentName"] != "MimirQualificationJourney" or result["Status"] != "Success"
        or result["Comment"] != f"Mimir CI {run_id}" or lines.count("private staged sign-in and dashboard passed") != 2
        or EXPECTED_IMAGE not in lines or f"{EXPECTED_REVISION} {EXPECTED_DATABASE}" not in lines):
        raise ValueError("Private rollout and authenticated journey evidence differs")
    return command


def verified_briefing(root: Path) -> tuple[str, str]:
    """Assemble the applicable release documents already verified by the installer.

    :param root: Checkout of the pinned worker revision with its verified Edda packet.
    :return: Each complete named document and the combined content digest.
    :raises ValueError: If any required document is empty.
    :raises OSError: If a required document is unavailable.

    Example: verified_briefing(Path.cwd())
    """
    sections = []
    for path in BRIEFING_PATHS:
        contents = (root / path).read_text(encoding="utf-8")
        if not contents.strip():
            raise ValueError(f"Empty incident guidance: {path}")
        sections.append(f"Document {path}\n{contents}")
    briefing = "\n\n".join(sections)
    return briefing, hashlib.sha256(briefing.encode()).hexdigest()


def read_decision(result: dict, briefing_id: str) -> str:
    """Admit a decision only for the complete supplied briefing.

    :param result: Structured model decision.
    :param briefing_id: Expected briefing digest.
    :return: Disposition after verifying receipt and completeness.
    :raises ValueError: If the model lacks context or references a different briefing.

    Example: read_decision(result, briefing_id)
    """
    if result.get("briefing_id") != briefing_id or result.get("context_status") != "COMPLETE":
        raise ValueError("Model reported incomplete or mismatched incident context")
    return result["decision"]


def confirm_simulation(result: dict, /) -> list[str]:
    """Check the action and both resource-level IAM policy decisions.

    :param result: Actual IAM simulation on the effective recovery role.
    :return: Exact approved IAM resources.
    :raises ValueError: If a resource is denied, missing or requires further context.
    """
    resources = result.get("ResourceSpecificResults", [])
    allowed = sorted(r["EvalResourceName"] for r in resources
                     if r.get("EvalResourceDecision") == "allowed" and not r.get("MissingContextValues"))
    if (result.get("EvalActionName") != "ssm:SendCommand" or result.get("EvalDecision") != "allowed"
        or result.get("MissingContextValues") or len(resources) != 2 or allowed != sorted(RECOVERY_RESOURCES)):
        raise ValueError("IAM did not confirm the exact private document and instance")
    return allowed


def confirm_refusal(result: dict) -> list[str]:
    """Verify the provider denies a general shell document and an out-of-scope instance.

    :param result: IAM simulation for two resources outside the approved recovery pair.
    :return: Exact resources for which the provider supplied a denial.
    :raises ValueError: If access broadened or the simulation lacked evidence.
    """
    denied = {"implicitDeny", "explicitDeny"}
    details = result.get("ResourceSpecificResults", [])
    names = sorted(r["EvalResourceName"] for r in details if r["EvalResourceDecision"] in denied
                   and not r.get("MissingContextValues"))
    if (result.get("EvalActionName") != "ssm:SendCommand" or result.get("EvalDecision") not in denied
        or result.get("MissingContextValues") or len(details) != 2 or names != sorted(OUTSIDE_RESOURCES)):
        raise ValueError("IAM did not confirm the out-of-scope refusal")
    return names


def confirm_dispatch(execution: dict, event: str, signal: str, transition: datetime | None = None) -> str:
    """Bind the transition to its original active state-machine execution.

    :param execution: Provider response for the execution named by the event.
    :param event: Validated EventBridge event UUID.
    :param signal: Current alarm state matched to the received transition.
    :return: Qualified dispatcher ARN.
    :raises ValueError: If the execution is stale, stopped, unrelated or mismatched.
    """
    original = json.loads(execution["input"])
    expected = {"event": event, "state": signal}
    if "transition" in original:
        if transition is None or datetime.fromisoformat(original["transition"]) != transition:
            raise ValueError("Alarm observation belongs to a different transition")
        expected["transition"] = original["transition"]
    arn = EXECUTION_PREFIX + event
    if (execution.get("executionArn") != arn or execution.get("name") != event
        or execution.get("status") != "RUNNING" or original != expected):
        raise ValueError("No matching active cloud dispatch for this alarm")
    return arn


def _authority(session: boto3.Session, event: str, mode: str, state: str) -> dict:
    """Read nonsecret provider evidence for the model immediately before a decision."""
    actor = session.client("sts").get_caller_identity()["Arn"]
    role_prefix = f"arn:aws:sts::{ACCOUNT}:assumed-role/MimirHeimdallQualificationRecovery/"
    if not actor.startswith(role_prefix):
        raise ValueError("Current recovery principal differs from the approved actor")
    description = session.client("ssm").describe_document(Name=DOCUMENT, DocumentVersion="1")["Document"]
    required = {"Status": "Active", "Owner": ACCOUNT, "Hash": DOCUMENT_HASH, "DocumentVersion": "1",
                "Name": DOCUMENT, "DocumentType": "Command"}
    if any(description.get(k) != v for k, v in required.items()):
        raise ValueError("The live private recovery document differs")
    result, = session.client("iam").simulate_principal_policy(
        PolicySourceArn=ROLE, ActionNames=["ssm:SendCommand"], ResourceArns=list(RECOVERY_RESOURCES))["EvaluationResults"]
    refusal, = session.client("iam").simulate_principal_policy(
        PolicySourceArn=ROLE, ActionNames=["ssm:SendCommand"], ResourceArns=list(OUTSIDE_RESOURCES))["EvaluationResults"]
    evidence = {"actor": actor, "policy_allows": confirm_simulation(result), "policy_denies": confirm_refusal(refusal),
                "document": required,
                "alarm": ALARM, "state": state, "private_environment": ENVIRONMENT, "event": event}
    if mode == "staging-health":
        execution = session.client("stepfunctions").describe_execution(executionArn=EXECUTION_PREFIX + event)
        alarm, = session.client("cloudwatch").describe_alarms(AlarmNames=[ALARM])["MetricAlarms"]
        evidence["dispatch"] = confirm_dispatch(execution, event, state, alarm["StateTransitionedTimestamp"])
        evidence["alarm_transition"] = alarm["StateTransitionedTimestamp"].isoformat()
    return evidence


def _disposition(state: str, label: str, receipt: str, mode: str, evidence: dict) -> str:
    briefing, briefing_id = verified_briefing(Path.cwd())
    prompt = (f"Act as Heimdall (75). This is {mode} for isolated Mimir staging. "
              f"The trusted installer verified the released packet. Your complete role, applicable activities "
              f"and project runbook are supplied below. Use these inputs directly. No tools are required. "
              f"Return briefing_id {briefing_id}. Report INCOMPLETE for any missing prerequisite. "
              f"Provider readbacks for this decision: {json.dumps(evidence, sort_keys=True)}. "
              f"The controller verified the serving origin, release, target and current alarm twice before this turn. "
              f"It will check again before any action. In staging-health the dispatch ARN identifies the native "
              f"alarm transition accepted through EventBridge, SQS and the validated state machine. "
              f"Protected GitHub delivery of {label} passed. AWS receipt {receipt} matched that job and both authenticated "
              f"journeys on the same digest, revision and database. The current availability alarm is {state}. "
              f"Report the appropriate disposition for this observation or incident. OBSERVE records a healthy "
              "observation. RECOVER dispatches the certified action on a real private-stage alarm. ESCALATE "
              "keeps a blocked case open. OAN activation is a separate decision. Supply a short reason.\n\n" + briefing)
    with tempfile.TemporaryDirectory() as directory:
        output = Path(directory) / "decision.json"
        subprocess.run(["codex", "exec", "--ephemeral", "--sandbox", "read-only",
                        "-c", 'model_provider="amazon-bedrock-runtime"', "-m", "us.openai.gpt-6.2-sol",
                        "--output-schema", "scripts/operations/stage-disposition.json",
                        "-o", str(output), prompt], check=True, timeout=180)
        result = json.loads(output.read_text())
        print("Stage disposition", result["decision"], "reason", result["reason"], flush=True)
        return read_decision(result, briefing_id)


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
    from .stored_release_proof import archived_command
    receipt = archived_command(boto3.client("s3", region_name=REGION), label)
    if receipt is None:
        receipt = _release_receipt(session, label)
        print("Verified original CI journey", receipt, flush=True)
    else:
        print("Verified archived CI journey", receipt, flush=True)
    evidence = _authority(session, event, mode, state)
    if _live_binding(session) != (label, state):
        raise RuntimeError("Incident binding changed before decision")
    print("Verified recovery authority", json.dumps(evidence, sort_keys=True), flush=True)
    decision = _disposition(state, label, receipt, mode, evidence)
    print(json.dumps({"event": event, "version": label, "alarm": state, "decision": decision}), flush=True)
    if state == "OK" and decision == "OBSERVE":
        return
    if mode != "staging-health" or state != "ALARM" or decision != "RECOVER":
        raise RuntimeError("Evidence requires escalation")
    if _live_binding(session) != (label, state):
        raise RuntimeError("Incident binding changed before action")
    _authority(session, event, mode, state)
    _recover(session, event)


if __name__ == "__main__":
    respond()
