"""Reconcile Mimir GitHub bugs on each Heimdall poll using the authenticated gh CLI."""

import argparse
import fcntl
import json
import os
import re
import sqlite3
import subprocess
import time
from collections.abc import Callable
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

REPO = "repos/FeatureFactory-io/mimir"
REPO_ID = "R_kgDOP6em9A"
ACTOR = "petelind"
CLOUD_ACTOR = "featurefactory-mimir-heimdall[bot]"
STATE = Path.home() / ".local/state/mimir-staging-operations"
RETRY_DELAY = 600
Record = dict[str, Any]


def api(path: str, *args: str) -> Any:
    """Read provider JSON, failing before state advances on provider errors."""
    raw = subprocess.check_output(["gh", "api", path, *args], timeout=90)
    return json.loads(raw)


def validate_responder(*, cloud: bool) -> None:
    """Verify the repository and provider-reported actor before polling.

    :param cloud: Require the installation actor in the managed cloud worker.
    :return: None after both identities match.
    :raises RuntimeError: If the actor or repository differs from the assignment.

    Example: validate_responder(cloud=True)
    """
    login = api("graphql", "-f", "query={viewer{login}}")["data"]["viewer"]["login"]
    if api(REPO)["node_id"] != REPO_ID or login != (CLOUD_ACTOR if cloud else ACTOR):
        raise RuntimeError("Unexpected GitHub project or responder identity")


def pages(path: str) -> list[Record]:
    """Read all pages, including old acknowledgements on long-running reports."""
    return [item for page in api(path, "--paginate", "--slurp") for item in page]


def publish(path: str, body: str) -> Record:
    """Post the exact comment JSON and return GitHub's receipt."""
    raw = subprocess.check_output(
        ["gh", "api", path, "--method", "POST", "--input", "-"],
        input=json.dumps({"body": body}).encode(),
        timeout=30,
    )
    return json.loads(raw)


def is_bug(issue: Record) -> bool:
    """Recognize the native issue type or repository bug label."""
    return (issue.get("type") or {}).get("name", "").lower() == "bug" or any(
        label["name"].lower() == "bug" for label in issue["labels"]
    )


def episode(events: list[Record]) -> str:
    """Identify a new investigation only when GitHub actually reopened the issue."""
    return next(
        (f"reopen-{e['id']}" for e in reversed(events) if e["event"] == "reopened"),
        "opened",
    )


def marker(issue: Record, cycle: str, action: str) -> str:
    """Identify a responder action across process restarts and overlapping scans."""
    return f"<!-- heimdall:{REPO_ID}:{issue['node_id']}:{cycle}:{action} -->"


def respond(
    db: sqlite3.Connection,
    issue: Record,
    cycle: str,
    action: str,
    body: str,
    comments: list[Record],
    send: Callable[[str, str], Record],
) -> str:
    """Claim before sending. Reconcile a lost response with the authenticated thread."""
    key = marker(issue, cycle, action)
    db.execute(
        "CREATE TABLE IF NOT EXISTS actions (key TEXT PRIMARY KEY, attempted REAL, url TEXT)"
    )
    existing = next(
        (
            c["html_url"]
            for c in comments
            if c["user"]["login"] in {ACTOR, CLOUD_ACTOR} and c["body"].rstrip().endswith(key)
        ),
        None,
    )
    row = db.execute("SELECT attempted,url FROM actions WHERE key=?", (key,)).fetchone()
    if existing or (row and row[1]):
        return existing or row[1]
    if row and time.time() - row[0] < RETRY_DELAY:
        raise RuntimeError(
            "GitHub outcome pending. Reconcile the thread on the next poll."
        )
    with db:
        db.execute(
            "INSERT OR REPLACE INTO actions VALUES (?,?,NULL)", (key, time.time())
        )
    receipt = send(
        f"{REPO}/issues/{issue['number']}/comments", f"{body.strip()}\n\n{key}"
    )
    with db:
        db.execute("UPDATE actions SET url=? WHERE key=?", (receipt["html_url"], key))
    return receipt["html_url"]


def reconcile(db: sqlite3.Connection, number: int, args: argparse.Namespace) -> Record:
    """Return open work for the investigator, posting one receipt per response episode."""
    path = f"{REPO}/issues/{number}"
    issue = api(path)
    if issue["state"] != "open" or "pull_request" in issue:
        return {"issue": number, "state": "inactive"}
    if not is_bug(issue):
        return {"issue": number, "state": "classify", "title": issue["title"]}
    cycle = episode(pages(path + "/events?per_page=100"))
    comments = pages(path + "/comments?per_page=100")
    deadline = (datetime.now(UTC) + timedelta(minutes=30)).strftime(
        "%H:%M UTC on %Y-%m-%d"
    )
    body = f"Heimdall is investigating this report (MIMIR-{number}/{cycle}). I’ll post findings or a progress update on this issue by {deadline}."
    ack = respond(db, issue, cycle, "ack", body, comments, publish)
    result = {
        "issue": number,
        "episode": cycle,
        "ack": ack,
        "state": "investigate",
        "updated_at": issue["updated_at"],
        "url": issue["html_url"],
    }
    if args.action:
        if args.episode != cycle:
            raise ValueError("Issue reopened since investigation. Refresh its episode.")
        result["update"] = respond(
            db, issue, cycle, args.action, args.body_file.read_text(), comments, publish
        )
    return result


def arguments() -> argparse.Namespace:
    """Validate the optional issue-specific investigation update."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--issue", type=int)
    parser.add_argument("--episode")
    parser.add_argument("--action")
    parser.add_argument("--body-file", type=Path)
    args = parser.parse_args()
    if any((args.episode, args.action, args.body_file)) and not (
        args.issue
        and args.episode
        and args.action
        and re.fullmatch(r"[a-z][a-z0-9-]{0,79}", args.action)
        and args.action != "ack"
        and args.body_file
        and args.body_file.read_text().strip()
    ):
        parser.error(
            "An update requires an issue, episode, stable action name and nonempty body file"
        )
    return args


def main() -> None:
    """Reconcile every open issue so late classifications and missed polls are recoverable."""
    args = arguments()
    validate_responder(cloud=bool(os.environ.get("CODEBUILD_BUILD_ID")))
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (
        (STATE / "github.lock").open("a") as lock,
        closing(sqlite3.connect(STATE / "github.sqlite3")) as db,
    ):
        fcntl.flock(lock, fcntl.LOCK_EX)
        numbers = (
            [args.issue]
            if args.issue
            else [
                i["number"]
                for i in pages(REPO + "/issues?state=open&per_page=100")
                if "pull_request" not in i
            ]
        )
        failures = []
        for number in numbers:
            try:
                print(json.dumps(reconcile(db, number, args)), flush=True)
            except (
                ValueError,
                RuntimeError,
                OSError,
                subprocess.SubprocessError,
            ) as error:
                failures.append((number, str(error)))
        if failures:
            raise RuntimeError(f"Intake incomplete: {failures}")


if __name__ == "__main__":
    main()
