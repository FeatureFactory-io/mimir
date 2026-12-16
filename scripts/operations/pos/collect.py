"""Collect bounded operational measurements from the public route and current EB hosts."""

from __future__ import annotations

import base64
import collections
import fcntl
import gzip
import json
import logging
import math
import sqlite3
import time
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import Request, urlopen
from uuid import uuid4

import boto3

from .. import production_watch as prod
from ..staging_watch import ACCOUNT, REGION, SLOTS
from .provider import native, verified_instance

STATE = Path.home() / ".local/state/mimir-heimdall-events"
NAMESPACE = "Mimir/POS"
WINDOW = 300
LOG = logging.getLogger(__name__)


def hours_left(history: list[tuple[int, float]], available: float) -> float | None:
    """Estimate remaining hours from observed net depletion over at least five minutes."""
    if len(history) < 2:
        return None
    first, last = history[0], history[-1]
    seconds, depleted = last[0] - first[0], first[1] - last[1]
    if seconds < WINDOW or depleted <= 0:
        return None
    return available * seconds / depleted / 3600


def remote(ssm, instance: str, end: int, shared: bool) -> dict:
    """Sample the selected physical host via SSM without transmitting individual requests."""
    from ..workload_identity import DOCUMENT

    cid = ssm.send_command(
        DocumentName=DOCUMENT,
        InstanceIds=[instance],
        Parameters={
            "WindowEnd": [str(end)],
            "IncludeDatabase": ["yes" if shared else "no"],
        },
    )["Command"]["CommandId"]
    ssm.get_waiter("command_executed").wait(
        CommandId=cid, InstanceId=instance, WaiterConfig={"Delay": 2, "MaxAttempts": 50}
    )
    result = ssm.get_command_invocation(CommandId=cid, InstanceId=instance)
    return json.loads(
        gzip.decompress(base64.b64decode(result["StandardOutputContent"]))
    )


def probe(base: str, version: str) -> dict:
    """Measure public readiness and an independent home-to-sign-in journey."""
    ref = "pos-probe-" + uuid4().hex

    def get(path: str):
        req = Request(
            base + path + "?check=" + ref,
            headers={"X-Request-ID": ref, "Cache-Control": "no-cache"},
        )
        with urlopen(req, timeout=8) as r:
            if urlsplit(r.url).hostname != urlsplit(base).hostname:
                raise ValueError("unexpected redirect")
            return r.status, r.read(2_000_000)

    values = {
        "ProbeReachable": 0,
        "ProbeStatus": 0,
        "ProbeExpectedStatus": 0,
        "DatabaseReady": 0,
        "ReleaseMatches": 0,
        "EnvironmentMatches": 0,
        "ReadinessHealthy": 0,
        "JourneyHealthy": 0,
    }
    start = time.monotonic()
    try:
        status, body = get("/health/")
        values.update(
            ProbeReachable=1, ProbeStatus=status, ProbeExpectedStatus=int(status == 200)
        )
        health = json.loads(body)
        revision = health.get("revision")
        values.update(
            DatabaseReady=int(health.get("checks", {}).get("database") == "ok"),
            ReleaseMatches=int(
                bool(revision)
                and (version == revision or version.startswith("v-" + revision + "-"))
            ),
            EnvironmentMatches=int(health.get("environment") == "prod"),
        )
        values["ReadinessHealthy"] = int(
            health.get("status") == "healthy"
            and all(
                values[k]
                for k in (
                    "ProbeExpectedStatus",
                    "DatabaseReady",
                    "ReleaseMatches",
                    "EnvironmentMatches",
                )
            )
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        if hasattr(exc, "code"):
            values.update(ProbeReachable=1, ProbeStatus=exc.code)
        LOG.warning("Readiness failed on %s: %s", base, type(exc).__name__)
    values["ProbeLatencyMs"] = (time.monotonic() - start) * 1000
    start = time.monotonic()
    try:
        home, landing = get("/")
        login, form = get("/auth/user/login/")
        values["JourneyHealthy"] = int(
            home == login == 200 and bool(landing) and b"password" in form
        )
    except (OSError, ValueError, KeyError, TypeError) as exc:
        LOG.warning("Journey failed on %s: %s", base, type(exc).__name__)
    values["JourneyLatencyMs"] = (time.monotonic() - start) * 1000
    return values


def unit(metric: str) -> str:
    for suffix, u in (
        ("BytesPerSecond", "Bytes/Second"),
        ("BytesDepletionPerSecond", "Bytes/Second"),
        ("InodesDepletionPerSecond", "Count/Second"),
        ("Pct", "Percent"),
        ("Rate", "Percent"),
        ("Ms", "Milliseconds"),
        ("Seconds", "Seconds"),
        ("Bytes", "Bytes"),
    ):
        if metric.endswith(suffix):
            return u
    return "None" if metric.endswith(("Hours", "HoursLeft")) else "Count"


class Window:
    """Build role-scoped CloudWatch measurements and retain stable physical resource history."""

    def __init__(self, db: sqlite3.Connection, end: int, role: str):
        self.db, self.end, self.role = db, end, role
        self.data = []
        self.floors = collections.defaultdict(list)
        self.routes = collections.Counter()
        self.times = collections.Counter()
        self.route_times = collections.defaultdict(collections.Counter)
        self.totals = collections.Counter()

    def emit(self, values: dict, **dims: str) -> None:
        dimensions = {"Environment": self.role, **dims}
        for metric, value in values.items():
            if value is None:
                continue
            self.data.append(
                {
                    "MetricName": metric,
                    "Dimensions": [
                        {"Name": k, "Value": v} for k, v in dimensions.items()
                    ],
                    "Timestamp": datetime.fromtimestamp(self.end, UTC),
                    "Value": float(value),
                    "Unit": unit(metric),
                }
            )

    def history(self, key: str, value: float) -> list:
        self.db.execute(
            "insert or replace into samples values(?,?,?)", (key, self.end, value)
        )
        return self.db.execute(
            "select at,value from samples where key=? and at>=? order by at",
            (key, self.end - 3600),
        ).fetchall()

    def filesystem(self, instance: str, mount: str, fs: dict) -> None:
        values = {
            "FilesystemFreeBytes": fs["free"],
            "FilesystemFreeInodes": fs["inodes"],
        }
        for ident, current, total, pct, forecast in (
            (
                "bytes",
                fs["free"],
                fs["total"],
                "FilesystemFreePct",
                "FilesystemHoursLeft",
            ),
            (
                "inodes",
                fs["inodes"],
                fs["inode_total"],
                "FilesystemInodesFreePct",
                "InodeHoursLeft",
            ),
        ):
            if not total:
                continue
            values[pct] = 100 * current / total
            self.floors[pct].append(values[pct])
            history = self.history(f"{instance}/{mount}/{ident}", current)
            values[forecast] = hours_left(history, current)
            if len(history) > 1:
                values["Filesystem" + ident.title() + "DepletionPerSecond"] = (
                    history[0][1] - current
                ) / (self.end - history[0][0])
            if values[pct] < 20 and values[forecast] is not None:
                self.floors["LowCapacityHoursLeft"].append(values[forecast])
        self.emit(values, InstanceId=instance, Mount=mount)

    def container(self, instance: str, c: dict) -> None:
        headroom = max(0, 100 * (1 - c["working"] / c["limit"]))
        values = {
            "ContainerWorkingSetBytes": c["working"],
            "ContainerLimitBytes": c["limit"],
            "ContainerHeadroomPct": headroom,
            "ContainerOOMKills": c["oom"],
            "ContainerRestarts": c["restarts"],
        }
        for source, metric in (("oom", "OOMDelta"), ("restarts", "RestartDelta")):
            history = self.history(f"{instance}/{c['id']}/{source}", c[source])
            delta = max(
                0, c[source] - (history[-2][1] if len(history) > 1 else c[source])
            )
            values[metric] = delta
            self.totals[metric] += delta
        for key, metric in (
            ("cpu_usec", "ContainerCPUCorePct"),
            ("throttle_usec", "ContainerThrottlePct"),
        ):
            history = self.history(f"{instance}/{c['id']}/{key}", c[key])
            if len(history) > 1:
                previous, at = history[-2], history[-1]
                values[metric] = max(
                    0, (at[1] - previous[1]) / (at[0] - previous[0]) / 10000
                )
        self.emit(values, InstanceId=instance, Container=c["service"])
        self.floors["ContainerHeadroomPct"].append(headroom)

    def host(self, instance: str, h: dict) -> None:
        headroom = 100 * h["free_mem"] / h["total_mem"]
        w = h["workers"]
        self.emit(
            {
                "HostAvailableBytes": h["free_mem"],
                "HostHeadroomPct": headroom,
                "HostTotalBytes": h["total_mem"],
                "GunicornExpected": w["expected"],
                "GunicornLive": w["running"],
                "LogBytes": h["log_bytes"],
            },
            InstanceId=instance,
        )
        logs = self.history(instance + "/logs", h["log_bytes"])
        if len(logs) > 1:
            self.emit(
                {
                    "LogGrowthBytesPerSecond": (h["log_bytes"] - logs[0][1])
                    / (self.end - logs[0][0])
                },
                InstanceId=instance,
            )
        self.floors["HostHeadroomPct"].append(headroom)
        self.floors["WorkerAvailabilityPct"].append(100 * w["running"] / w["expected"])
        self.totals["MCPProcesses"] += w["mcp_processes"]
        self.totals["GaldrLiveThreads"] += w["galdr_threads"]
        for mount, fs in h["mounts"].items():
            self.filesystem(instance, mount, fs)
        for c in h["containers"]:
            self.container(instance, c)
        t = h["traffic"]
        self.routes.update(t["routes"])
        self.times.update({int(k): v for k, v in t["latencies"].items()})
        for route, times in t["route_times"].items():
            self.route_times[route].update({int(k): v for k, v in times.items()})
        for metric, key in (
            ("UserRequests", "requests"),
            ("User5xx", "errors"),
            ("UnpairedCompletions", "unpaired"),
            ("GunicornBoots", "boots"),
            ("GunicornTimeouts", "timeouts"),
            ("GunicornUnexpectedExits", "exits"),
        ):
            self.totals[metric] += t[key]

    def finish(self) -> None:
        values = {k: min(v) for k, v in self.floors.items() if v}
        count = self.totals["UserRequests"]
        values.update(self.totals)
        values["WorkerFailures"] = (
            self.totals["GunicornTimeouts"] + self.totals["GunicornUnexpectedExits"]
        )
        rate = 100 * self.totals["User5xx"] / count if count else 0
        values.update(UserErrorRate=rate, ImpactingErrorRate=rate if count >= 10 else 0)
        if self.times:
            values["UserP95Ms"] = percentile(self.times)
        for route, times in self.route_times.items():
            self.emit({"RouteP95Ms": percentile(times)}, RouteFamily=route)
        self.emit(values)
        for key, n in self.routes.items():
            route, status = key.rsplit("/", 1)
            self.emit({"RouteRequests": n}, RouteFamily=route, StatusClass=status)


def percentile(times: dict[int, int]) -> int:
    """Nearest-rank p95 across all completions, weighted by bucket population."""
    target = math.ceil(sum(times.values()) * 0.95)
    for ms, n in sorted(times.items()):
        target -= n
        if target <= 0:
            return ms
    raise ValueError("Empty duration distribution")


def database_metrics(db: dict, end: int) -> dict:
    return {
        "DBUsableConnections": db["limit"],
        "DBUsedConnections": db["used"],
        "DBConnectionsUsedPct": 100 * db["used"] / db["limit"],
        "GaldrPending": db["depth"],
        "GaldrOldestPendingSeconds": db["age"],
        "GaldrProcessing": db["active"],
        "GaldrLastReviewAgeSeconds": (
            end - db["last"] if db["last"] and db["last"] <= end else None
        ),
    }


def inventory(session, target: dict) -> tuple[list[str], int]:
    """Resolve hosts and desired capacity. An unknown scaling group is an observation failure."""
    resources = session.client("elasticbeanstalk").describe_environment_resources(
        EnvironmentId=target["EnvironmentId"]
    )["EnvironmentResources"]
    ids = sorted(i["Id"] for i in resources["Instances"])
    names = [g["Name"] for g in resources["AutoScalingGroups"]]
    if not names:
        raise ValueError("Cannot verify desired capacity")
    groups = session.client("autoscaling").describe_auto_scaling_groups(
        AutoScalingGroupNames=names
    )["AutoScalingGroups"]
    if {g["AutoScalingGroupName"] for g in groups} != set(names):
        raise ValueError("Incomplete scaling group inventory")
    return ids, sum(g["DesiredCapacity"] for g in groups)


def publish(cw, window: Window) -> None:
    """Publish bounded batches. Each point is a window gauge with a stable timestamp."""
    for offset in range(0, len(window.data), 500):
        cw.put_metric_data(
            Namespace=NAMESPACE, MetricData=window.data[offset : offset + 500]
        )
    LOG.info("%s: published %d measurements", window.role, len(window.data))


def target_samples(session, w: Window, target: dict) -> tuple[bool, int, dict | None]:
    """Sample a role resolved from CloudFront. Return coverage, worker observations and shared DB data."""
    ids, desired = inventory(session, target)
    production = w.role == "Production"
    active = production or desired > 0 or bool(ids)
    healthy = not active or bool(ids) and len(ids) >= max(1, desired)
    w.emit({"ExpectedActive": int(active), "ObservedHosts": len(ids)})
    if active:
        base = "https://" + prod.HOST if production else "http://" + target["CNAME"]
        w.emit(probe(base, target["VersionLabel"]))
        enhanced = session.client("elasticbeanstalk").describe_environment_health(
            EnvironmentId=target["EnvironmentId"], AttributeNames=["HealthStatus"]
        )["HealthStatus"]
        w.emit({"EBHealthOK": int(enhanced == "Ok")})
    threads = 0
    shared_db = None
    supplemental_coverage = True
    for index, instance in enumerate(ids):
        try:
            ec2_host = verified_instance(session.client("ec2"), instance, target)
            h = remote(
                session.client("ssm"), instance, w.end, production and index == 0
            )
            w.host(instance, h)
            revision = h["revision"]
            matches = bool(revision) and (
                target["VersionLabel"] == revision
                or target["VersionLabel"].startswith(f"v-{revision}-")
            )
            w.emit(
                {"HostRevisionMatches": int(matches), "HostBindingMatches": 1},
                InstanceId=instance,
            )
            if h.get("deployment_label"):
                w.emit(
                    {
                        "HostDeploymentLabelMatches": int(
                            h["deployment_label"] == target["EnvironmentName"]
                        )
                    },
                    InstanceId=instance,
                )
            try:
                native(w, ec2_host, session.client("cloudwatch"), instance)
            except Exception:
                LOG.exception("Provider metrics unavailable for %s", instance)
                supplemental_coverage = False
            if h.get("db_error"):
                LOG.warning("Shared database measurements unavailable on %s", instance)
                supplemental_coverage = False
            threads += h["workers"]["galdr_threads"]
            shared_db = h.get("db", shared_db)
        except Exception:
            LOG.exception("POS host measurement failed: %s %s", w.role, instance)
            healthy = False
    if ids and healthy:
        w.finish()
    return healthy and supplemental_coverage, threads, shared_db


def collect(session, db: sqlite3.Connection, end: int) -> None:
    """Discover serving identity, publish per-role windows and observe the shared worker queue once."""
    cw = session.client("cloudwatch")
    envs = session.client("elasticbeanstalk").describe_environments(
        ApplicationName="mimir"
    )["Environments"]
    cdn = session.client("cloudfront").get_distribution_config(Id=prod.DISTRIBUTION)[
        "DistributionConfig"
    ]
    serving = prod.serving_slot(cdn, envs)
    if {e["EnvironmentName"] for e in envs} != SLOTS:
        raise ValueError("Unexpected EB inventory")
    shared_db = None
    healthy_roles = threads = 0
    for target in envs:
        w = Window(db, end, "Production" if target == serving else "Staging")
        try:
            healthy, observed, data = target_samples(session, w, target)
            threads += observed
            healthy_roles += int(healthy)
            if data is not None:
                shared_db = data
        except Exception:
            LOG.exception("POS role measurement failed: %s", w.role)
            healthy = False
        w.emit({"TelemetryHealthy": int(healthy)})
        publish(cw, w)
    if shared_db:
        shared = Window(db, end, "SharedDatabase")
        values = database_metrics(shared_db, int(time.time()))
        if healthy_roles == len(envs):
            values["GaldrWorkerThreads"] = threads
            if shared_db["depth"] and shared_db["age"] >= WINDOW:
                values["GaldrPendingWorkerObserved"] = int(threads > 0)
        shared.emit(values)
        publish(cw, shared)


def main() -> None:
    from ..install_event_watcher import use_workload_identity

    use_workload_identity()
    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s"
    )
    STATE.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (STATE / "metrics.lock").open("w") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return
        session = boto3.Session(region_name=REGION)
        from ..workload_identity import publish_expiry

        caller = session.client("sts").get_caller_identity()
        if caller["Account"] != ACCOUNT:
            raise ValueError("Unexpected AWS account")
        publish_expiry(session, caller["Arn"])
        end = int(time.time() // WINDOW) * WINDOW
        with sqlite3.connect(STATE / "metrics.sqlite3") as db:
            db.execute(
                "create table if not exists samples(key text, at integer, value real, primary key(key,at))"
            )
            collect(session, db, end)
            db.execute("delete from samples where at<?", (end - 86400,))


if __name__ == "__main__":
    main()
