"""Support the remaining legacy probe during migration to the cloud Heimdall services."""

import os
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
    """Direct historical bootstrap callers to the cloud runbook without changing launchd."""
    print("Heimdall uses cloud services. See docs/operations/heimdall-events.md for deployment and qualification.")


if __name__ == "__main__":
    main()
