"""Render and execute Mimir's fixed, parameterless private web recovery document."""

from __future__ import annotations

import json
import subprocess
import sys
import time
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

EXPECTED_IMAGE = "411113550285.dkr.ecr.us-east-1.amazonaws.com/mimir@sha256:4063407a69cbd5e7af91e763e840294832972ebcb8ad6ff1b24ebfd33c01c9d6"
EXPECTED_REVISION = "5669da699547f4ab50fd91c5f6c8fb523c5ff42a"
EXPECTED_DATABASE = "mimir_stage_5010211be5c98b2afe09"
DATABASE_HOST = "huginn-db.cmd1ovmhpsfb.us-east-1.rds.amazonaws.com"
TLS_OPTIONS = {"sslmode": ["verify-full"], "sslrootcert": ["/etc/pki/mimir-rds/ca.pem"]}
WEB_SELECTOR = "label=com.docker.compose.service=web"
HEALTH_WAIT_SECONDS = 120


def recovery_decision(env: Mapping[str, str], state: str, image: str, expected_image: str,
                      revision: str, database: str) -> str:
    """Admit a stopped or running web service on the bound private release.

    :param env: Container configuration, kept in memory and never logged.
    :param state: Docker state, such as exited.
    :param image: Configured image reference from Docker.
    :param expected_image: Accepted CI image by digest.
    :param revision: Accepted source revision.
    :param database: Approved sanitized logical database.
    :return: start for an exited service or verify for a running service.
    :raises ValueError: On any mismatched identity or unsupported state.
    """
    required = {"MIMIR_RELEASE_MODE": "staging", "MIMIR_DEPLOYMENT_ENV": "mimir-stage-qual",
                "MIMIR_EXPECT_ROLE": "mimir_stage", "MIMIR_EXPECT_DB": database,
                "MIMIR_GIT_REVISION": revision}
    if image != expected_image or any(env.get(key) != value for key, value in required.items()):
        raise ValueError("Web release or configured staging identity differs")
    url = urlsplit(env.get("DATABASE_URL", ""))
    if (url.scheme not in {"postgres", "postgresql"} or url.username != "mimir_stage"
        or url.hostname != DATABASE_HOST or url.port != 5432 or url.path != "/" + database
        or url.fragment or parse_qs(url.query, keep_blank_values=True) != TLS_OPTIONS):
        raise ValueError("Web database binding differs")
    if state not in {"running", "exited"}:
        raise ValueError("Unsupported web state")
    return "start" if state == "exited" else "verify"


def _verify_journey(container: str) -> None:
    """Wait for the actual HTTP service and run the authenticated stage journey."""
    deadline = time.monotonic() + HEALTH_WAIT_SECONDS
    probe = 'import urllib.request;urllib.request.urlopen("http://localhost:8000/health/",timeout=2).read()'
    while time.monotonic() < deadline:
        result = subprocess.run(["docker", "exec", container, "python", "-c", probe],
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=10)
        if result.returncode == 0:
            subprocess.run(["docker", "exec", container, "python", "-m", "scripts.cutover.stage_smoke"],
                           check=True, timeout=60)
            return
        time.sleep(2)
    raise RuntimeError("Private staging health did not recover within its deadline")


def recover() -> None:
    """Recover the fixed private staging service and verify sign-in and dashboard.

    :return: None after the authenticated journey succeeds.
    :raises ValueError: If host inventory or release binding differs.
    :raises RuntimeError: If the web service fails its readiness deadline.

    Example invocation on the qualified host: python3 stage_web_recovery.py recover.
    """
    containers = subprocess.check_output(["docker", "ps", "-aq", "--filter", WEB_SELECTOR], text=True).split()
    if len(containers) != 1:
        raise ValueError("Expected exactly one staging web container")
    container, = containers
    info, = json.loads(subprocess.check_output(["docker", "inspect", container]))
    config = info["Config"]
    env = dict(pair.split("=", 1) for pair in config["Env"])
    decision = recovery_decision(env, info["State"]["Status"], config["Image"],
                                 EXPECTED_IMAGE, EXPECTED_REVISION, EXPECTED_DATABASE)
    print(f"Stage action={decision} revision={EXPECTED_REVISION} database={EXPECTED_DATABASE}", flush=True)
    if decision == "start":
        subprocess.run(["docker", "start", container], check=True, timeout=30)
    _verify_journey(container)


def document_stack() -> dict:
    """Embed the reviewed implementation in a parameterless SSM command document.

    :return: CloudFormation template for the fixed recovery action.
    :raises OSError: If the checked-in source cannot be read.

    Example: python3 stage_web_recovery.py template > recovery.json.
    """
    source = Path(__file__).read_text()
    command = "set -eu\nexec 9>/run/lock/mimir-qualification-recovery.lock\nflock -w 5 9\n"
    command += "python3 - recover <<'MIMIR_RECOVERY_PY'\n" + source + "\nMIMIR_RECOVERY_PY"
    step = {"action": "aws:runShellScript", "name": "recoverWeb",
            "inputs": {"timeoutSeconds": "240", "runCommand": [command]}}
    document = {"Name": "MimirRecoverQualificationWeb", "DocumentType": "Command",
                "UpdateMethod": "NewVersion", "Content": {"schemaVersion": "2.2", "mainSteps": [step]}}
    return {"AWSTemplateFormatVersion": "2010-09-09", "Resources": {
        "Recovery": {"Type": "AWS::SSM::Document", "Properties": document}}}


if __name__ == "__main__":
    if sys.argv[1:] == ["template"]:
        print(json.dumps(document_stack()))
    elif sys.argv[1:] == ["recover"]:
        recover()
    else:
        raise SystemExit("Expected template or recover")
