"""Install or refresh the local macOS Heimdall event receiver, workers and probe timer."""

import os
import plistlib
import subprocess
import sys
from pathlib import Path


def main() -> None:
    """Install agents scoped to the logged-in user's launchd domain."""
    root = Path(__file__).resolve().parents[2]
    state = Path.home() / ".local/state/mimir-heimdall-events"
    state.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory = Path.home() / "Library/LaunchAgents"
    directory.mkdir(parents=True, exist_ok=True)
    domain = f"gui/{os.getuid()}"
    for mode in ("listen", "urgent", "work", "tick", "metrics"):
        label = "io.featurefactory.mimir.heimdall." + mode
        path = directory / (label + ".plist")
        config = {
            "Label": label,
            "WorkingDirectory": str(root),
            "ProgramArguments": [
                sys.executable,
                "-m",
                "scripts.operations.events",
                mode,
            ],
            "EnvironmentVariables": {
                "PATH": "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin",
                "PYTHONUNBUFFERED": "1",
            },
            "RunAtLoad": True,
            "ThrottleInterval": 10,
            "StandardErrorPath": str(state / (mode + ".log")),
        }
        if mode == "metrics":
            config["ProgramArguments"] = [
                sys.executable,
                "-m",
                "scripts.operations.pos.collect",
            ]
            config["StartCalendarInterval"] = [{"Minute": minute} for minute in range(0, 60, 5)]
        elif mode == "tick":
            config["StartInterval"] = 300
        else:
            config["KeepAlive"] = True
        data = plistlib.dumps(config)
        if (
            path.exists()
            and path.read_bytes() == data
            and subprocess.run(
                ["launchctl", "print", domain + "/" + label], capture_output=True
            ).returncode
            == 0
        ):
            continue
        subprocess.run(
            ["launchctl", "bootout", domain + "/" + label], capture_output=True
        )
        path.write_bytes(data)
        subprocess.run(["launchctl", "bootstrap", domain, str(path)], check=True)


if __name__ == "__main__":
    main()
