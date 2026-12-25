"""Poll the public Mimir service and retain production alarm episodes across restarts."""

import argparse
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from urllib.request import Request, urlopen
from uuid import uuid4

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from .monitoring_group import GROUP
from .pos.catalog import accepted

from .staging_watch import ACCOUNT, REGION, AlarmLedger, drain_queue

HOST = "mimir.featurefactory.io"
DISTRIBUTION = "E327XORZJUU2N2"
QUEUE = "mimir-production-operations"
TOPIC = f"arn:aws:sns:{REGION}:{ACCOUNT}:{QUEUE}"
STATE = Path.home() / ".local/state/mimir-production-operations"
# The December 2026 database cutover deployed from a mimir-cutover-* tag, so its EB label
# names that tag while the runtime was bound to the release tag on the same commit.
# Each entry is one reviewed exception; ordinary releases must use the v-<revision>- form.
CUTOVER_RELEASES = {"v-mimir-cutover-7bec9e93-7bec9e9-r353": "v0.0.91"}
ALARMS = (
    accepted("Production")
    | {GROUP}
    | {
        f"mimir-production-{name}"
        for name in (
            "edge-5xx",
            "watcher",
            "database-cpu",
            "service-health",
            "event-runner",
            "event-deadletter",
            "identity-expiry",
        )
    }
)


def release_matches(label: str, revision: str | None) -> bool:
    """Decide whether a deployed EB version label carries the revision the app reports.

    :param label: Elastic Beanstalk version label of the environment.
    :param revision: Revision reported by the running application.
    :return: Whether the two identify the same release.

    Example: release_matches("v-v0.0.90-1bc32ef-r340", "v0.0.90") returns True.
    """
    if not revision:
        return False
    return (
        label == revision
        or label.startswith(f"v-{revision}-")
        or CUTOVER_RELEASES.get(label) == revision
    )


def serving_slot(distribution: dict, environments: list[dict]) -> dict:
    """Resolve the public alias's default CloudFront origin to exactly one active EB slot."""
    if not distribution["Enabled"] or HOST not in distribution["Aliases"]["Items"]:
        raise ValueError("Production alias is not served by the qualified distribution")
    origin_id = distribution["DefaultCacheBehavior"]["TargetOriginId"]
    origins = {
        o["DomainName"]
        for o in distribution["Origins"]["Items"]
        if o["Id"] == origin_id
    }
    matches = [e for e in environments if e["CNAME"] in origins]
    if len(matches) != 1:
        raise ValueError("Cannot resolve production origin to one Mimir environment")
    return matches[0]


def notice(body: str) -> dict:
    """Accept only service alarm transitions from the dedicated production SNS topic."""
    env = json.loads(body)
    if env["Type"] != "Notification" or env["TopicArn"] != TOPIC:
        raise ValueError("Unexpected SNS source")
    alarm = json.loads(env["Message"])
    name, state, at = (
        alarm[k] for k in ("AlarmName", "NewStateValue", "StateChangeTime")
    )
    if name not in ALARMS or state not in {"OK", "ALARM", "INSUFFICIENT_DATA"}:
        raise ValueError("Unexpected production alarm or state")
    datetime.fromisoformat(at)
    return {
        "key": f"{name}/{at}/{state}",
        "alarm": name,
        "state": state,
        "observed_at": at,
        "previous_state": alarm.get("OldStateValue", ""),
        "sns_id": env["MessageId"],
        "reason": alarm["NewStateReason"],
    }


def fetch(path: str, reference: str) -> bytes:
    """Read a bounded public journey response and verify the final production hostname."""
    from urllib.parse import urlsplit

    req = Request(
        f"https://{HOST}{path}",
        headers={"X-Request-ID": reference, "Cache-Control": "no-cache"},
    )
    with urlopen(req, timeout=12) as response:
        if response.status != 200 or urlsplit(response.url).hostname != HOST:
            raise ValueError("Unexpected public journey response")
        return response.read(2_000_000)


def observe(session: boto3.Session) -> dict:
    """Compare public health and sign-in to the independently resolved production deployment."""
    cdn = session.client("cloudfront").get_distribution(Id=DISTRIBUTION)["Distribution"]
    envs = session.client("elasticbeanstalk").describe_environments(
        ApplicationName="mimir"
    )["Environments"]
    target = serving_slot(cdn["DistributionConfig"], envs)
    if target["Health"] in {"Yellow", "Red"}:
        raise ValueError(
            f"Serving EB environment {target['EnvironmentName']} reports {target['Health']}"
        )
    ref = f"heimdall-prod-{uuid4().hex[:12]}"
    health = json.loads(fetch("/health/?check=" + ref, ref))
    revision = health["revision"]
    if not release_matches(target["VersionLabel"], revision):
        raise ValueError("Public release and EB version label disagree")
    if health["status"] != "healthy" or health["checks"]["database"] != "ok":
        raise ValueError("Production health or database check failed")
    if b"password" not in fetch("/auth/user/login/", ref) or not fetch("/", ref):
        raise ValueError("Public home or sign-in journey failed")
    return {
        "slot": target["EnvironmentName"],
        "origin": target["CNAME"],
        "version": target["VersionLabel"],
        "revision": revision,
        "eb_health": target["Health"],
        "reference": ref,
        "database": "ok",
        "home": 200,
        "login": 200,
    }


def poll(ledger: AlarmLedger) -> dict:
    """Read the incident queue even during an application outage; publish probe and runner health."""
    session = boto3.Session(region_name=REGION)
    if session.client("sts").get_caller_identity()["Account"] != ACCOUNT:
        raise ValueError("Unexpected AWS account")
    drain_queue(session.client("sqs"), ledger, QUEUE, notice)
    report = {"checked_at": datetime.now(UTC).isoformat(), "pending": ledger.pending()}
    try:
        report.update(observe(session))
    except BotoCoreError, ClientError:
        raise  # A provider-observation error cannot establish application impact.
    except Exception as exc:
        report["failure"] = f"{type(exc).__name__}: {exc}"
    healthy = "failure" not in report
    session.client("cloudwatch").put_metric_data(
        Namespace="Mimir/Production",
        MetricData=[
            {"MetricName": "ServiceHealthy", "Value": int(healthy), "Unit": "Count"},
            {"MetricName": "WatcherHeartbeat", "Value": 1, "Unit": "Count"},
        ],
    )
    if healthy:
        ledger.beat(report["slot"], report["revision"])
    return report


def main() -> None:
    """Poll production or acknowledge a previously reported durable episode."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--ack")
    args = parser.parse_args()
    if not args.ack:
        from .install_event_watcher import use_workload_identity

        use_workload_identity()
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with sqlite3.connect(STATE / "watch.sqlite3", timeout=15) as db:
        ledger = AlarmLedger(db)
        if args.ack:
            ledger.acknowledge(args.ack)
        else:
            report = poll(ledger)
            print(json.dumps(report))
            if "failure" in report:
                raise SystemExit(1)


if __name__ == "__main__":
    main()
