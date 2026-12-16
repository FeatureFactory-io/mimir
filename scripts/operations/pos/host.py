"""Read-only POS host sampler. Executed by SSM using Amazon Linux system Python."""

from __future__ import annotations

import argparse
import base64
import collections
import datetime as dt
import gzip
import json
import os
import re
import subprocess
from pathlib import Path

WINDOW = 300
START = re.compile(r"^\[REQUEST_START\] \S+ (\S+)")
END = re.compile(r"^\[REQUEST_END\] \S+ (\S+) - Status: (\d{3})$")
PROBES = ("heimdall-", "oan-stage-", "pos-probe-")


API_RESOURCES = frozenset(
    [
        "playbooks",
        "workflows",
        "activities",
        "skills",
        "agents",
        "artifacts",
        "artifact-inputs",
        "phases",
        "rules",
        "pips",
        "teams",
        "experts",
    ]
)
AUTH_ROUTES = frozenset(
    [
        "login",
        "logout",
        "register",
        "profile",
        "onboarding",
        "password-reset",
        "password-reset-confirm",
        "verify-email",
    ]
)
TOP_ROUTES = frozenset(
    [
        "api",
        "auth",
        "playbooks",
        "pips",
        "methodology",
        "static",
        "mcp",
        "admin",
        "notifications",
        "browser",
        "dashboard",
        "search",
        "teams",
        "legal",
    ]
)


def run(args, **kwargs) -> str:
    """Keep process diagnostics on the host; never return credentials or log messages."""
    return subprocess.check_output(
        args, timeout=25, stderr=subprocess.DEVNULL, **kwargs
    ).decode()


def family(path: str) -> str:
    """Map arbitrary URLs into a bounded set without exporting identifiers or query strings."""
    parts = path.partition("?")[0].strip("/").split("/")
    if not parts[0]:
        return "home"
    if parts[0] == "api" and len(parts) > 1 and parts[1] in API_RESOURCES:
        base = "api/" + parts[1]
        if len(parts) == 2:
            return base
        if parts[2].isdigit():
            return base + "/:id" if len(parts) == 3 else base + "/:id/action"
        return base + "/action"
    if parts[:2] == ["auth", "user"] and len(parts) >= 3 and parts[2] in AUTH_ROUTES:
        return "auth/user/" + parts[2]
    if parts[0] in {"playbooks", "pips"} and len(parts) > 1 and parts[1].isdigit():
        return parts[0] + "/:id" if len(parts) == 2 else parts[0] + "/:id/action"
    return parts[0] if parts[0] in TOP_ROUTES else "other"


def requests(lines, start: int, until: int | None = None) -> dict:
    """Count one end event per Django request and correlate latency with its start."""
    begins = {}
    counts = collections.Counter()
    durations = collections.Counter()
    route_times = collections.defaultdict(collections.Counter)
    total = errors = unpaired = timeouts = exits = boots = 0
    for line in lines:
        pos = line.find("{")
        if pos < 0:
            try:
                event_time = dt.datetime.fromisoformat(line[:26] + "+00:00").timestamp()
            except ValueError:
                continue
            if event_time < start or until is not None and event_time >= until:
                continue
            if "Booting worker with pid:" in line:
                boots += 1
            if "WORKER TIMEOUT" in line:
                timeouts += 1
            if re.search(r"Worker \(pid:\d+\) (was sent|exited with code [1-9])", line):
                exits += 1
            continue
        try:
            row = json.loads(line[pos:])
            if row.get("name") != "mimir.middleware":
                continue
            msg = row["message"]
            begin = START.match(msg)
            end = END.match(msg)
            if not begin and not end:
                continue
            path = (begin or end).group(1)
            ref = row.get("request_id", "") or ""
            if path.split("?", 1)[0].rstrip("/") == "/health" or ref.startswith(PROBES):
                continue
            stamp = (
                dt.datetime.fromisoformat(row["asctime"].replace(",", "."))
                .replace(tzinfo=dt.timezone.utc)
                .timestamp()
            )
        except (ValueError, KeyError, TypeError, AttributeError):
            continue
        if begin:
            begins.setdefault((ref, path), collections.deque()).append(stamp)
            continue
        opened = begins.get((ref, path))
        elapsed = stamp - opened.popleft() if opened else None
        if stamp < start or until is not None and stamp >= until:
            continue
        status = int(end.group(2))
        total += 1
        errors += int(status >= 500)
        counts[family(path) + "/" + str(status // 100) + "xx"] += 1
        if elapsed is None or elapsed < 0:
            unpaired += 1
        else:
            ms = round(elapsed * 1000)
            step = 1 if ms < 100 else 10 if ms < 1000 else 100 if ms < 10000 else 1000
            bucket = min(120000, ((ms + step - 1) // step) * step)
            durations[bucket] += 1
            route_times[family(path)][bucket] += 1
    return {
        "requests": total,
        "errors": errors,
        "unpaired": unpaired,
        "routes": dict(counts),
        "latencies": dict(durations),
        "route_times": dict(route_times),
        "timeouts": timeouts,
        "exits": exits,
        "boots": boots,
    }


def traffic(web: str, end: int) -> dict:
    """Host-side aggregation over a fixed window. Cap response size with weighted bins."""
    with subprocess.Popen(
        [
            "docker",
            "logs",
            "--timestamps",
            "--since",
            str(end - WINDOW - 125),
            "--until",
            str(end),
            web,
        ],
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
        errors="replace",
    ) as process:
        result = requests(process.stdout, end - WINDOW, end)
        if process.wait() != 0:
            raise RuntimeError("Docker log read failed")
    return result


def filesystems() -> dict:
    """Inspect real writable data filesystems; container overlays share the root volume."""
    result = {}
    for line in Path("/proc/self/mountinfo").read_text().splitlines():
        left, right = line.split(" - ", 1)
        mount = left.split()[4]
        if right.split()[0] not in {"xfs", "ext4", "btrfs"} or "rw" not in left.split()[
            5
        ].split(","):
            continue
        stat = os.statvfs(mount)
        result[mount] = {
            "free": stat.f_bavail * stat.f_frsize,
            "total": stat.f_blocks * stat.f_frsize,
            "inodes": stat.f_favail,
            "inode_total": stat.f_files,
        }
    return result


def container_info(identifier: str, memtotal: int) -> dict:
    """Measure live cgroup working set, applicable memory ceiling and process restarts."""
    fmt = '{{.State.Pid}} {{.RestartCount}} {{.State.StartedAt}} {{index .Config.Labels "com.docker.compose.service"}}'
    pid, restarts, started, service = run(
        ["docker", "inspect", "--format", fmt, identifier]
    ).split()
    scope = next(
        s.split("::", 1)[1]
        for s in Path("/proc", pid, "cgroup").read_text().splitlines()
        if "::" in s
    )
    cg = Path("/sys/fs/cgroup") / scope.lstrip("/")
    stats = dict(line.split() for line in (cg / "memory.stat").read_text().splitlines())
    ceilings = [memtotal]
    for parent in [cg, *cg.parents]:
        if parent == Path("/sys/fs"):
            break
        limit = parent / "memory.max"
        if limit.exists() and limit.read_text().strip() != "max":
            ceilings.append(int(limit.read_text()))
    events = dict(
        line.split() for line in (cg / "memory.events").read_text().splitlines()
    )
    cpu = dict(line.split() for line in (cg / "cpu.stat").read_text().splitlines())
    return {
        "cpu_usec": int(cpu["usage_usec"]),
        "throttle_usec": int(cpu.get("throttled_usec", 0)),
        "service": service,
        "id": identifier[:12],
        "working": max(
            0, int((cg / "memory.current").read_text()) - int(stats["inactive_file"])
        ),
        "limit": min(ceilings),
        "oom": int(events["oom_kill"]),
        "restarts": int(restarts),
        "started": started,
    }


def workers(web: str) -> dict:
    """Compare Gunicorn child processes with the configured worker count; inspect live Galdr threads."""
    rows = [
        x.split()
        for x in run(["docker", "top", web, "-eo", "pid,ppid,comm"]).splitlines()[1:]
    ]
    gun = {pid: ppid for pid, ppid, name in rows if name == "gunicorn"}
    masters = [pid for pid, ppid in gun.items() if ppid not in gun]
    cfg = run(["docker", "exec", web, "cat", "/etc/supervisor/conf.d/supervisord.conf"])
    expected = int(re.search(r"--workers\s+(\d+)", cfg).group(1))
    threads = 0
    for pid in gun:
        for path in Path("/proc", pid, "task").glob("*/comm"):
            try:
                threads += int(path.read_text().startswith("galdr-pip-"))
            except FileNotFoundError:
                pass
    mcp = 0
    for pid, _, _ in rows:
        try:
            args = Path("/proc", pid, "cmdline").read_bytes().split(b"\x00")
        except FileNotFoundError:
            continue
        mcp += int(
            b"mcp_server" in args and any(a.endswith(b"manage.py") for a in args)
        )
    return {
        "mcp_processes": mcp,
        "expected": expected,
        "running": sum(p in masters for p in gun.values()),
        "galdr_threads": threads,
    }


DB_CODE = """
import os,json,psycopg
with psycopg.connect(os.environ['DATABASE_URL'],connect_timeout=5,options='-c default_transaction_read_only=on -c statement_timeout=5000') as db:
 with db.cursor() as c:
    c.execute(\"\"\"select count(*) filter(where status in ('submitted','processing_galdr')),
      coalesce(extract(epoch from now()-min(submitted_at) filter(where status in ('submitted','processing_galdr'))),0),
      extract(epoch from max(reviewed_at)), count(*) filter(where status='processing_galdr')
      from methodology_processimprovementproposal\"\"\")
    depth,age,last,active=c.fetchone()
    c.execute(\"\"\"select current_setting('max_connections')::int-current_setting('superuser_reserved_connections')::int
      -coalesce(current_setting('reserved_connections',true),'0')::int
      -coalesce(current_setting('rds.rds_superuser_reserved_connections',true),'0')::int,
      count(*) filter(where backend_type='client backend' and pid<>pg_backend_pid()) from pg_stat_activity\"\"\")
    limit,used=c.fetchone()
    print(json.dumps(dict(depth=depth,age=float(age),last=float(last) if last else None,active=active,limit=limit,used=used)))
"""


def sample(end: int, shared: bool) -> dict:
    """Collect only bounded aggregate evidence from this host and its current compose application."""
    mem = {
        l.split(":")[0]: int(l.split()[1]) * 1024
        for l in Path("/proc/meminfo").read_text().splitlines()
        if ":" in l
    }
    compose = [
        "docker",
        "compose",
        "--project-directory",
        "/var/app/current",
        "ps",
        "-q",
    ]
    web = run(compose + ["web"]).strip()
    if not web:
        raise ValueError("No current web container")
    result = {
        "free_mem": mem["MemAvailable"],
        "total_mem": mem["MemTotal"],
        "mounts": filesystems(),
        "containers": [
            container_info(c, mem["MemTotal"]) for c in run(compose).split()
        ],
        "workers": workers(web),
        "traffic": traffic(web, end),
        "log_bytes": int(run(["du", "-sb", "/var/log"]).split()[0]),
        "deployment_label": run(
            ["docker", "exec", web, "sh", "-c", 'printf %s "${MIMIR_DEPLOYMENT_ENV:-}"']
        ).strip(),
        "revision": run(
            ["docker", "exec", web, "printenv", "MIMIR_GIT_REVISION"]
        ).strip(),
    }
    if shared:
        try:
            result["db"] = json.loads(
                run(["docker", "exec", web, "python", "-c", DB_CODE])
            )
        except (subprocess.SubprocessError, ValueError, OSError):
            result["db_error"] = True
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--end", type=int, required=True)
    parser.add_argument("--shared", action="store_true")
    parser.add_argument("--compressed", action="store_true")
    args = parser.parse_args()
    encoded = json.dumps(sample(args.end, args.shared), separators=(",", ":"))
    print(
        base64.b64encode(gzip.compress(encoded.encode())).decode()
        if args.compressed
        else encoded
    )
