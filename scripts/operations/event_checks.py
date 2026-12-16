"""Ordinary-code probes and replay of changes missed between event deliveries."""

import hashlib
import json
import sqlite3
import time
import os
import subprocess
from datetime import UTC, datetime, timedelta
from email.utils import parsedate_to_datetime
from urllib.request import urlopen
from xml.etree import ElementTree

import boto3
from botocore.exceptions import BotoCoreError, ClientError, LoginRefreshRequired

from . import events, monitoring_group
from . import github_bugs as github
from . import production_watch as prod
from . import staging_watch as stage


def changed(db: sqlite3.Connection, name: str, value: str) -> str | None:
    """Save an observation; use its previous value to detect transitions."""
    db.execute(
        "CREATE TABLE IF NOT EXISTS observations(name TEXT PRIMARY KEY,value TEXT)"
    )
    row = db.execute("SELECT value FROM observations WHERE name=?", (name,)).fetchone()
    db.execute("INSERT OR REPLACE INTO observations VALUES(?,?)", (name, value))
    return row[0] if row else None


def alarm_check(db: sqlite3.Connection, production: bool) -> None:
    """Probe one environment and recover receipts if the immediate delivery was missed."""
    kind = "production" if production else "staging"
    state = prod.STATE if production else stage.STATE_DIR
    with sqlite3.connect(state / "watch.sqlite3", timeout=30) as local:
        ledger = stage.AlarmLedger(local)
        report = (
            prod.poll(ledger)
            if production
            else stage.poll(ledger, events.SLOT, events.REVISION)
        )
        for alarm in report["pending"]:
            events.record(db, alarm["key"], kind, alarm["key"])
        if "failure" in report:
            raise RuntimeError(report["failure"])
        identity = report["slot"] + "/" + report["revision"]
        old = changed(db, kind + "-binding", identity)
        if old and old != identity:
            events.record(
                db,
                f"binding:{kind}:{int(time.time())}",
                "failure",
                kind + " serving binding changed",
            )


def issues(db: sqlite3.Connection) -> None:
    """Scan open issues with overlap provided by a full paginated inventory."""
    for issue in github.pages(github.REPO + "/issues?state=open&per_page=100"):
        if "pull_request" in issue:
            continue
        number, updated = issue["number"], issue["updated_at"]
        newest = db.execute(
            "SELECT max(received) FROM events WHERE kind='issue' AND subject=?",
            (str(number),),
        ).fetchone()[0]
        # Give the native trigger time to arrive before claiming missed delivery.
        stamp = datetime.fromisoformat(updated).timestamp()
        if time.time() - stamp < 120:
            continue
        if not newest or newest < stamp - 2:
            events.record(db, f"issue:{number}:catchup:{int(stamp)}", "issue", number)
        elif github.is_bug(issue) and time.time() - newest >= 1800:
            events.record(
                db,
                f"issue:{number}:followup:{int(time.time() // 1800)}",
                "issue",
                number,
            )


def deployments(db: sqlite3.Connection) -> None:
    """Replay all completed delivery runs since the last successful reconciliation."""
    now = datetime.now(UTC)
    for workflow, folder in (
        ("promote.yml", prod.STATE),
        ("build-and-deploy.yml", stage.STATE_DIR),
    ):
        baseline = json.loads((folder / "deployment.json").read_text())
        baseline_id = baseline.get("databaseId") or baseline["run_id"]
        name = "workflow:" + workflow
        row = db.execute(
            "SELECT value FROM observations WHERE name=?", (name,)
        ).fetchone()
        since = (
            row[0] if row else (baseline.get("updatedAt") or baseline["completed_at"])
        )
        cutoff = (datetime.fromisoformat(since) - timedelta(days=36)).strftime(
            "%Y-%m-%d"
        )
        pages = github.api(
            f"{github.REPO}/actions/workflows/{workflow}/runs?status=completed&per_page=100&created=%3E%3D{cutoff}",
            "--paginate",
            "--slurp",
        )
        for page in pages:
            for run in page["workflow_runs"]:
                if (
                    run["id"] != baseline_id
                    or run["run_attempt"] > baseline.get("attempt", 1)
                ) and datetime.fromisoformat(
                    run["updated_at"]
                ) >= datetime.fromisoformat(since) - timedelta(seconds=60):
                    events.record(
                        db,
                        f"deployment:{run['id']}"
                        + (
                            f":attempt:{run['run_attempt']}"
                            if run["run_attempt"] > 1
                            else ""
                        ),
                        "deployment",
                        run["id"],
                    )
        changed(db, name, now.isoformat())


def advisories(db: sqlite3.Connection) -> None:
    """Wake on recent public provider notices; transport and markup failures are observable."""
    for feed in ("cloudfront", "ec2-us-east-1", "rds-us-east-1"):
        with urlopen(
            f"https://status.aws.amazon.com/rss/{feed}.rss", timeout=10
        ) as response:
            root = ElementTree.fromstring(response.read(2000000))
        for item in root.findall(".//item"):
            if parsedate_to_datetime(item.findtext("pubDate")) >= datetime.now(
                UTC
            ) - timedelta(days=2):
                digest = hashlib.sha256(ElementTree.tostring(item)).hexdigest()[:20]
                events.record(db, "provider:" + digest, "provider", feed)


def overdue_receipt(db: sqlite3.Connection, now: float) -> bool:
    """Find a significant relay still unacknowledged after ten minutes."""
    db.execute(
        "CREATE TABLE IF NOT EXISTS owner_receipts(id TEXT PRIMARY KEY,seen REAL)"
    )
    return (
        db.execute(
            "SELECT 1 FROM events e LEFT JOIN owner_receipts r ON e.id=r.id "
            "WHERE e.notified<? AND r.id IS NULL AND "
            "json_extract(e.report,'$.owner_update')!='' LIMIT 1",
            (now - 600,),
        ).fetchone()
        is not None
    )


def supervisor(db: sqlite3.Connection) -> None:
    """Publish an externally observed check of the listener, responders and queue backlog."""
    now = time.time()
    listener = db.execute("SELECT seen FROM listener_progress WHERE id=1").fetchone()
    oldest = db.execute(
        "SELECT min(received) FROM events WHERE completed IS NULL"
    ).fetchone()[0]
    healthy = bool(
        listener
        and now - listener[0] < 120
        and (oldest is None or now - oldest < 1800)
        and not overdue_receipt(db, now)
    )
    for lane in ("work", "urgent"):
        label = f"gui/{os.getuid()}/io.featurefactory.mimir.heimdall.{lane}"
        job = subprocess.run(
            ["launchctl", "print", label], capture_output=True, text=True, timeout=5
        )
        healthy = healthy and "state = running" in job.stdout
    boto3.client("cloudwatch", region_name=prod.REGION).put_metric_data(
        Namespace="Mimir/Production",
        MetricData=[
            {"MetricName": "EventRunnerHealthy", "Value": int(healthy), "Unit": "Count"}
        ],
    )
    if not healthy:
        raise RuntimeError(
            "Event listener, worker or backlog requires operator attention"
        )


def check_identity() -> None:
    """Use the same credential chain as the scheduled probes."""
    account = boto3.client("sts", region_name=prod.REGION).get_caller_identity()[
        "Account"
    ]
    if account != prod.ACCOUNT:
        raise ValueError("Unexpected watcher account")


def aws_available(db: sqlite3.Connection) -> bool:
    """Coalesce confirmed credential expiry without suppressing independent service failures."""
    try:
        check_identity()
    except LoginRefreshRequired:
        expired = True
    except ClientError as exc:
        expired = exc.response["Error"]["Code"] in {
            "ExpiredToken",
            "ExpiredTokenException",
        }
        if not expired:
            return True  # Let each check obtain its own evidence.
    except BotoCoreError, ValueError:
        return True
    else:
        expired = False
    with db:
        old = changed(db, "aws-credentials", "expired" if expired else "valid")
        if (expired and old != "expired") or (not expired and old == "expired"):
            kind = "failure" if expired else "recovery"
            update = (
                "The watcher's AWS credential expired. Verify the scheduled workload identity and credential refresh on the watcher Mac. "
                "Production and staging AWS checks share this credential."
                if expired
                else "The watcher authenticated to the Mimir AWS account again. "
                "The scheduled checks are resuming."
            )
            monitoring_group.local_receipt(db, "aws-credentials", kind, update)
    return not expired


def record_check(db: sqlite3.Connection, name: str, state: str) -> None:
    """Keep public service impact independent of missing observer credentials or connectivity."""
    if name in {"production", "staging", "supervisor"}:
        observer_failed = state == "observer-failed" or (
            name == "supervisor" and state == "failed"
        )
        monitor_state = "failed" if observer_failed else "ok"
        prior = changed(db, "monitor:" + name, monitor_state)
        if prior != monitor_state and (observer_failed or prior == "failed"):
            monitoring_group.local_receipt(
                db,
                name,
                "failure" if observer_failed else "recovery",
                f"{name} observation is {monitor_state}",
            )
        if observer_failed or name == "supervisor":
            return
    old = changed(db, "check:" + name, state)
    if old != state and (state == "failed" or old == "failed"):
        kind = "failure" if state == "failed" else "recovery"
        events.record(db, f"{kind}:{name}:{time.time_ns()}", kind, name)


def tick(db: sqlite3.Connection) -> None:
    """Independently reconcile sources and emit one signal for a failed or recovered check."""
    checks = {
        "production": lambda: alarm_check(db, True),
        "staging": lambda: alarm_check(db, False),
        "github": lambda: issues(db),
        "deployments": lambda: deployments(db),
        "provider": lambda: advisories(db),
        "supervisor": lambda: supervisor(db),
    }
    authenticated = aws_available(db)
    for name, check in checks.items():
        if not authenticated and name in {"production", "staging", "supervisor"}:
            continue
        try:
            check()
            state = "ok"
        except (BotoCoreError, ClientError) as exc:
            state = (
                "observer-failed"
                if name in {"production", "staging", "supervisor"}
                else "failed"
            )
            events.logging.error(
                "%s AWS observation failed: %s", name, type(exc).__name__
            )
        except Exception as exc:
            state = "failed"
            events.logging.error("%s check failed: %s", name, type(exc).__name__)
        with db:
            record_check(db, name, state)
    day = datetime.now(UTC).date().isoformat()
    events.record(db, "maintenance:" + day, "maintenance", day)
