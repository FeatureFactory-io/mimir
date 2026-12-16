"""Install or refresh the local macOS Heimdall event receiver, workers and probe timer."""

import os
import plistlib
import subprocess
import sys
import time
from pathlib import Path


def identity_environment(directory: Path) -> dict[str, str]:
    """Use only the workload profile across supervised processes and their children."""
    config = directory / "config"
    if not config.is_file():
        raise FileNotFoundError(f"Provision the Heimdall workload profile at {config}")
    return {
        "AWS_CONFIG_FILE": str(config),
        "AWS_SHARED_CREDENTIALS_FILE": "/dev/null",
        "AWS_PROFILE": "heimdall",
        "AWS_DEFAULT_PROFILE": "heimdall",
        "AWS_EC2_METADATA_DISABLED": "true",
        "AWS_ACCESS_KEY_ID": "",
        "AWS_SECRET_ACCESS_KEY": "",
        "AWS_SESSION_TOKEN": "",
        "AWS_WEB_IDENTITY_TOKEN_FILE": "",
        "AWS_ROLE_ARN": "",
    }


def use_workload_identity() -> None:
    """Bind manual watcher commands and scheduled runs to the same Keychain credential source."""
    os.environ.update(
        identity_environment(Path.home() / ".local/share/mimir-heimdall-identity")
    )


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
                **identity_environment(
                    Path.home() / ".local/share/mimir-heimdall-identity"
                ),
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
            config["StartCalendarInterval"] = [
                {"Minute": minute} for minute in range(0, 60, 5)
            ]
        elif mode == "tick":
            config["StartInterval"] = 300
        else:
            config["KeepAlive"] = True
        data = plistlib.dumps(config)
        if (
            path.exists()
            and path.read_bytes() == data
            and subprocess.run(
                ["launchctl", "print", domain + "/" + label],
                check=False,
                capture_output=True,
            ).returncode
            == 0
        ):
            continue
        subprocess.run(
            ["launchctl", "bootout", domain + "/" + label],
            check=False,
            capture_output=True,
        )
        path.write_bytes(data)
        for attempt in range(10):
            installed = subprocess.run(
                ["launchctl", "bootstrap", domain, str(path)],
                check=False,
                capture_output=True,
            )
            if installed.returncode == 0:
                break
            if installed.returncode != 5 or attempt == 9:
                installed.check_returncode()
            time.sleep(0.5)  # launchd can still be unregistering the previous job.


if __name__ == "__main__":
    main()
