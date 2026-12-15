"""Run the database-aware release controller on an authorized private deployment runner."""

import argparse
import json
import os
from pathlib import Path

from .aws import Hosting
from .controller import Release
from .database import Databases


def parse_args() -> argparse.Namespace:
    """Parse the guarded operator actions and exact immutable release label."""
    app = argparse.ArgumentParser(description=__doc__)
    app.add_argument(
        "action",
        choices=(
            "stage",
            "promote",
            "abort",
            "finish",
            "reconcile",
            "status",
            "roles",
            "idle-start",
            "idle-stop",
        ),
    )
    app.add_argument("--label")
    return app.parse_args()


def main() -> None:
    """Execute one action while holding the release control connection."""
    args = parse_args()
    host = Hosting()
    if args.action == "roles":
        print(" ".join(s["EnvironmentName"] for s in host.slots()))
        return
    db = Databases(
        *(
            os.environ["CUTOVER_" + v + "_URL"]
            for v in ("CONTROL", "WRITER", "STAGE", "READER")
        )
    )
    try:
        release = Release(db, host)
        if args.action.startswith("idle-"):
            release.journal.exclusive("")
            live, idle = host.slots()
            if args.action == "idle-start":
                from .database import database_name

                release.wake_idle(
                    live, idle, database_name(host.settings(live)["DATABASE_URL"])
                )
            else:
                host.power(live, idle, "stop")
            return
        label = args.label or os.environ["VERSION_LABEL"]
        if args.action == "stage":
            release.stage(
                label,
                os.environ["GIT_REVISION"],
                os.environ["CUTOVER_IMAGE"],
                Path(os.environ["DEPLOY_BUNDLE_PATH"]),
            )
        elif args.action == "promote":
            release.promote(
                label,
                int(os.environ["CUTOVER_BUDGET_SECONDS"]),
                int(os.environ["CUTOVER_REOPEN_RESERVE_SECONDS"]),
            )
        elif args.action == "status":
            print(json.dumps(release.journal.load(label), indent=2))
        else:
            getattr(release, args.action)(label)
    finally:
        db.conn.close()


if __name__ == "__main__":
    main()
