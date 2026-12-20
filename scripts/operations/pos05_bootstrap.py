"""Prepare a bounded POS-05 trial from an independently collected healthy worker receipt."""
from datetime import datetime, timedelta
from hashlib import sha256
import re
from uuid import UUID

from .offline_drill import MAX_TRIAL

BUILD = "arn:aws:codebuild:us-east-1:411113550285:build/mimir-heimdall-worker:"
FRESHNESS = timedelta(minutes=5)
MIN_DISCONNECT_WINDOW = timedelta(minutes=3)
MIN_RECOVERY_WINDOW = timedelta(hours=1)


def build_arm(baseline: dict[str, str], trial: str, token: str, now: datetime) -> dict:
    """Bind two original workload expirations and the private endpoint capability.

    :param baseline: Successful normal-worker receipt verified against CodeBuild and CloudWatch.
    :param trial: Unique version-four UUID.
    :param token: Cryptographically random one-trial token.
    :param now: Aware timestamp at provisioning.
    :return: Public-to-operators authorization without the pulse capability.
    :raises ValueError: If the source, interval, capability or target is invalid.
    """
    if str(UUID(trial)) != trial or UUID(trial).version != 4 or not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError("Invalid trial identity or witness capability")
    stream = str(UUID(baseline["stream"]))
    if (baseline["build"] != BUILD + stream or not re.fullmatch("[0-9a-f]{40}", baseline["revision"])
            or not re.fullmatch(r"qual-ci-[0-9]+", baseline["version"]) or str(UUID(baseline["event"])) != baseline["event"]):
        raise ValueError("Expected the original private CI deployment and worker event")
    end, aws, github = (datetime.fromisoformat(baseline[k]) for k in ("end", "aws_expires", "github_expires"))
    if any(stamp.tzinfo is None for stamp in (now, end, aws, github)):
        raise ValueError("An original evidence timestamp has no timezone")
    deadline = now + MAX_TRIAL
    if not now-FRESHNESS <= end <= now or min(aws, github) <= now+MIN_DISCONNECT_WINDOW:
        raise ValueError("Collect a fresh preflight before disconnecting")
    if max(aws, github) > deadline-MIN_RECOVERY_WINDOW:
        raise ValueError("Trial would expire before the recovery window ends")
    return dict(active=True, mode="laptop-offline", trial=trial, armed=now.isoformat(), deadline=deadline.isoformat(),
                pulse_sha256=sha256(token.encode("ascii")).hexdigest(), baseline=dict(baseline),
                aws_expires=baseline["aws_expires"], github_expires=baseline["github_expires"])
